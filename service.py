"""A tiny synthetic HTTP service for the optional offline Compose rehearsal."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def serve(name, port, bind):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            found = self.path in ("/", "/health")
            data = json.dumps({"service": name, "status": "ready" if found else "not found"}).encode()
            self.send_response(200 if found else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    # Inside a container Compose forwards only the explicitly mapped host port.
    with ThreadingHTTPServer((bind, port), Handler) as server:
        print(f"listening on {bind}:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("port", type=int)
    parser.add_argument("--bind", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1")
    args = parser.parse_args()
    serve(args.name, args.port, args.bind)
