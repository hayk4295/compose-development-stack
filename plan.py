"""Validate a narrowly scoped Compose JSON fixture, without starting containers."""
import argparse
import heapq
import json
from pathlib import Path
import re
import sys

NAME = re.compile(r"[a-z][a-z0-9_-]{0,62}")
PORT = re.compile(r"(127\.0\.0\.1|\[::1\]):([0-9]{1,5}):([0-9]{1,5})(?:/(tcp|udp))?")
FIELDS = {"image", "pull_policy", "command", "volumes", "healthcheck", "ports", "depends_on"}


def object_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def strings(value):
    return isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value)


def plan(config):
    if not isinstance(config, dict) or set(config) != {"services"}:
        raise ValueError("expected a JSON object with only 'services'")
    services = config["services"]
    if not isinstance(services, dict) or not services or len(services) > 200:
        raise ValueError("services must contain 1 to 200 entries")
    deps, probes, bindings = {}, set(), {}
    for name, resource in sorted(services.items()):
        if not NAME.fullmatch(name):
            raise ValueError(f"unsupported service name: {name!r}")
        if not isinstance(resource, dict) or resource.keys() - FIELDS:
            raise ValueError(f"{name}: unsupported service field or non-object value")
        if resource.get("image") != "python:3.12-alpine" or resource.get("pull_policy") != "never":
            raise ValueError(f"{name}: this lab requires the preloaded Python image and pull_policy=never")
        command = resource.get("command")
        if command != ["python", "/lab/service.py", name, "8080", "--bind", "0.0.0.0"]:
            raise ValueError(f"{name}: expected the lab's service command on container port 8080")
        if resource.get("volumes") != ["./service.py:/lab/service.py:ro"]:
            raise ValueError(f"{name}: mount only the lab service file read-only")
        if "healthcheck" in resource:
            health = resource["healthcheck"]
            if not isinstance(health, dict) or set(health) != {"test", "interval", "timeout", "retries"}:
                raise ValueError(f"{name}: healthcheck must contain test, interval, timeout, retries")
            retries = health["retries"]
            if (not strings(health["test"]) or len(health["test"]) < 2 or health["test"][0] != "CMD"
                or not all(isinstance(health[k], str) and re.fullmatch(r"[1-9][0-9]?s", health[k]) for k in ("interval", "timeout"))
                or type(retries) is not int or not 1 <= retries <= 20):
                raise ValueError(f"{name}: invalid healthcheck metadata")
            if int(health["timeout"][:-1]) > int(health["interval"][:-1]):
                raise ValueError(f"{name}: healthcheck timeout exceeds its interval")
            probes.add(name)
        ports = resource.get("ports", [])
        if not strings(ports):
            raise ValueError(f"{name}: ports must be a list of short strings")
        for item in ports:
            binding = PORT.fullmatch(item)
            if not binding:
                raise ValueError(f"{name}: use an explicit loopback host address and host/container port")
            address, host, container, protocol = binding.groups()
            port = int(host)
            if not 1024 <= port <= 65535 or int(container) != 8080 or protocol not in (None, "tcp"):
                raise ValueError(f"{name}: expected an unprivileged host TCP port and container port 8080")
            key = address, port
            if key in bindings:
                raise ValueError(f"{name}: host port {address}:{port} is already assigned to {bindings[key]}")
            bindings[key] = name
        entry = resource.get("depends_on", {})
        if not isinstance(entry, dict):
            raise ValueError(f"{name}: use long-form depends_on with an explicit condition")
        deps[name] = {}
        for upstream, requirement in sorted(entry.items()):
            if upstream not in services:
                raise ValueError(f"{name}: unknown dependency {upstream}")
            if not isinstance(requirement, dict) or set(requirement) != {"condition"} or requirement["condition"] not in ("service_started", "service_healthy"):
                raise ValueError(f"{name}: unsupported dependency condition for {upstream}")
            deps[name][upstream] = requirement["condition"]
    remaining = {name: len(upstreams) for name, upstreams in deps.items()}
    children = {name: [] for name in services}
    for name, upstreams in deps.items():
        for upstream, condition in upstreams.items():
            if condition == "service_healthy" and upstream not in probes:
                raise ValueError(f"{name}: requires {upstream} healthy, but it has no healthcheck")
            children[upstream].append(name)
    queue = [name for name, degree in remaining.items() if not degree]
    heapq.heapify(queue)
    levels = {name: 0 for name in services}
    order = []
    while queue:
        name = heapq.heappop(queue)
        order.append(name)
        for child in children[name]:
            levels[child] = max(levels[child], levels[name] + 1)
            remaining[child] -= 1
            if not remaining[child]:
                heapq.heappush(queue, child)
    if len(order) != len(services):
        blocked = ", ".join(name for name, degree in remaining.items() if degree)
        raise ValueError(f"dependency cycle blocks startup: {blocked}")
    return {"startup_layers": [[name for name in sorted(services) if levels[name] == level]
                               for level in range(max(levels.values()) + 1)],
            "dependencies": deps,
            "published_loopback_tcp": [{"host": addr, "port": port, "service": bindings[addr, port]}
                                       for addr, port in sorted(bindings)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    try:
        with args.config.open(encoding="utf-8") as infile:
            data = infile.read(262145)
        if len(data) > 262144:
            raise ValueError("input must be no larger than 262144 characters")
        result = plan(json.loads(data, object_pairs_hook=object_pairs))
    except (ValueError, OSError, RecursionError) as err:
        print(f"Invalid stack: {err}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
