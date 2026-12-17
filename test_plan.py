import json
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parent
FIXTURE = ROOT / "compose.example.json"


class ComposePlanCLI(unittest.TestCase):
    def check(self, edit=None, raw=None):
        document = json.loads(FIXTURE.read_text(encoding="utf-8"))
        if edit:
            edit(document["services"])
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "compose.json"
            source.write_text(raw if raw is not None else json.dumps(document), encoding="utf-8")
            before = source.read_bytes()
            run = subprocess.run([sys.executable, "-B", str(ROOT / "plan.py"), str(source)],
                                 capture_output=True, timeout=5, text=True)
            self.assertEqual(source.read_bytes(), before)
            return run

    def assert_invalid(self, result, phrase):
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(phrase, result.stderr)
        self.assertFalse(result.stdout)

    def test_fixture_orders_layers_and_reports_single_local_binding(self):
        out = self.check()
        self.assertEqual(out.returncode, 0, out.stderr)
        report = json.loads(out.stdout)
        self.assertEqual(report["startup_layers"], [["store"], ["worker"], ["web"]])
        self.assertEqual(report["published_loopback_tcp"],
                         [{"host": "127.0.0.1", "port": 18082, "service": "web"}])

    def test_independent_services_share_layer(self):
        out = self.check(lambda s: s["web"].pop("depends_on"))
        self.assertEqual(json.loads(out.stdout)["startup_layers"], [["store", "web"], ["worker"]])

    def test_cycle_names_blocked_services(self):
        self.assert_invalid(self.check(lambda s: s["store"].update(
            depends_on={"web": {"condition": "service_started"}})), "store, web, worker")

    def test_unknown_dependency(self):
        self.assert_invalid(self.check(lambda s: s["web"]["depends_on"].update(
            ghost={"condition": "service_started"})), "unknown dependency ghost")

    def test_health_gate_needs_evidence(self):
        self.assert_invalid(self.check(lambda s: s["store"].pop("healthcheck")), "has no healthcheck")

    def test_started_is_not_implicit_health_gate(self):
        out = self.check(lambda s: s["worker"].pop("healthcheck"))
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_canonicalized_host_port_collision(self):
        self.assert_invalid(self.check(lambda s: s["worker"].update(
            ports=["127.0.0.1:18082:8080/tcp"])), "already assigned to web")

    def test_host_binding_must_be_loopback(self):
        self.assert_invalid(self.check(lambda s: s["web"].update(ports=["18082:8080"])),
                            "explicit loopback")

    def test_root_fields_and_image_pull_guard(self):
        self.assert_invalid(self.check(raw='{"services": {}, "networks": {}}'), "only 'services'")
        self.assert_invalid(self.check(lambda s: s["store"].update(pull_policy="always")),
                            "pull_policy=never")

    def test_reject_duplicate_json_keys(self):
        self.assert_invalid(self.check(raw='{"services": {}, "services": {}}'), "duplicate JSON key")

    def test_lab_http_service_from_real_entry_point(self):
        with subprocess.Popen([sys.executable, "-B", str(ROOT / "service.py"), "worker", "0"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
            try:
                ready, _, _ = select.select([proc.stdout], [], [], 5)
                self.assertTrue(ready, "test service did not start")
                line = proc.stdout.readline().strip()
                self.assertRegex(line, r"^listening on 127\.0\.0\.1:\d+$")
                address = "http://" + line.partition("on ")[2]
                client = build_opener(ProxyHandler({}))
                with client.open(address + "/health", timeout=3) as result:
                    self.assertEqual(result.status, 200)
                    self.assertEqual(json.load(result), {"service": "worker", "status": "ready"})
                with self.assertRaises(HTTPError) as err:
                    client.open(address + "/missing", timeout=3)
                self.assertEqual(err.exception.code, 404)
                err.exception.close()
            finally:
                proc.terminate()
                proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
