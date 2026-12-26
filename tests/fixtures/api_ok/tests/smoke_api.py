"""Starts the packaged service as a real process and exercises it over HTTP.

Default mode checks /health and /items (launch). --full also checks create and validation (integration).
"""
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request


def fail(message):
    print(f"SMOKE FAILED: {message}")
    sys.exit(1)


def check(condition, message):
    if not condition:
        fail(message)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def call(base, method, path, payload=None, timeout=5):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"null")


def main(argv):
    app = argv[argv.index("--app") + 1]
    full = "--full" in argv
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen([sys.executable, app, "--port", str(port)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.time() + 15
        while True:
            if proc.poll() is not None:
                fail(f"server exited early: {proc.stderr.read()[-300:]}")
            try:
                status, body = call(base, "GET", "/health", timeout=1)
                break
            except OSError:
                check(time.time() < deadline, "server did not answer /health within 15s")
                time.sleep(0.1)
        check(status == 200 and body == {"status": "ok"}, f"/health returned {status} {body}")
        status, body = call(base, "GET", "/items")
        check(status == 200 and body == {"items": []}, f"/items returned {status} {body}")
        if not full:
            print("FEATURES OK: health, items")
            return 0
        status, created = call(base, "POST", "/items", {"name": "  widget "})
        check(status == 201 and created["name"] == "widget", f"create returned {status} {created}")
        status, body = call(base, "GET", "/items")
        check(body["items"] == [created], f"created item not listed: {body}")
        status, body = call(base, "POST", "/items", {"name": "  "})
        check(status == 400, f"blank name should be rejected, got {status}")
        status, body = call(base, "GET", "/missing")
        check(status == 404, f"unknown path should be 404, got {status}")
        print("INTEGRATION OK: create, list, validation, not-found")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
