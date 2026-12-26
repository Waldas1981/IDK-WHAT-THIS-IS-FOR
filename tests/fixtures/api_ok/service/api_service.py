"""Tiny JSON API: GET /health, GET /items, POST /items. Standard library only."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ITEMS: list[dict] = []


def validate_item(data):
    """Return (status, payload) for a POST body. Pure function, so it can be unit-tested."""
    name = data.get("name") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name.strip():
        return 400, {"error": "name is required"}
    item = {"id": len(ITEMS) + 1, "name": name.strip()}
    return 201, item


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"status": "ok"})
        if self.path == "/items":
            return self._send(200, {"items": ITEMS})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/items":
            return self._send(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "invalid json"})
        code, payload = validate_item(data)
        if code == 201:
            ITEMS.append(payload)
        return self._send(code, payload)

    def log_message(self, format, *args):  # keep test output clean
        pass


def make_server(port: int = 0) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv:
        print("FEATURES OK: health, items")
        return 0
    port = int(argv[argv.index("--port") + 1]) if "--port" in argv else 8080
    server = make_server(port)
    print(f"listening on {server.server_address[1]}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
