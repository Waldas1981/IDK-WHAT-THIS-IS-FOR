import socket
import tempfile
import unittest
from pathlib import Path

from labsandbox.sandbox_exec import network_namespace_available, run_in_copy

CONNECT = (
    "import socket,sys\n"
    "try:\n"
    "    socket.create_connection(('127.0.0.1', int(sys.argv[1])), timeout=3); print('CONNECTED')\n"
    "except OSError as e: print('BLOCKED', type(e).__name__)\n"
)


class SandboxExecTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name) / "proj"
        self.project.mkdir()
        (self.project / "a.txt").write_text("original", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_successful_command_reports_output(self):
        r = run_in_copy(self.project, ["python3", "-c", "print('hello')"])
        self.assertEqual(r.status, "ok")
        self.assertEqual(r.exit_code, 0)
        self.assertEqual(r.stdout.strip(), "hello")

    def test_nonzero_exit_is_failed_not_ok(self):
        r = run_in_copy(self.project, ["python3", "-c", "import sys; sys.exit(4)"])
        self.assertEqual(r.status, "failed")
        self.assertEqual(r.exit_code, 4)

    def test_writes_stay_in_the_copy(self):
        r = run_in_copy(self.project, ["python3", "-c", "open('a.txt','w').write('changed'); open('new.txt','w').write('x')"])
        self.assertEqual(r.status, "ok")
        self.assertEqual((self.project / "a.txt").read_text(encoding="utf-8"), "original")
        self.assertFalse((self.project / "new.txt").exists())
        self.assertIn("a.txt", r.files_changed_in_copy)
        self.assertIn("new.txt", r.files_changed_in_copy)

    def test_timeout_kills_the_process(self):
        r = run_in_copy(self.project, ["python3", "-c", "while True: pass"], timeout_s=1.0)
        self.assertEqual(r.status, "timeout")
        self.assertIsNone(r.exit_code)
        self.assertLess(r.duration_s, 10)

    def test_missing_executable_is_error(self):
        r = run_in_copy(self.project, ["no-such-binary-xyz"])
        self.assertEqual(r.status, "error")

    def _listener(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        self.addCleanup(srv.close)
        return srv.getsockname()[1]

    def test_network_on_reaches_a_local_listener(self):
        port = self._listener()
        (self.project / "c.py").write_text(CONNECT, encoding="utf-8")
        r = run_in_copy(self.project, ["python3", "c.py", str(port)], network="on")
        self.assertEqual(r.status, "ok", r.stderr)
        self.assertIn("CONNECTED", r.stdout)

    def test_network_off_cannot_reach_a_local_listener(self):
        if not network_namespace_available():
            self.skipTest("unprivileged network namespaces unavailable on this host")
        port = self._listener()
        (self.project / "c.py").write_text(CONNECT, encoding="utf-8")
        r = run_in_copy(self.project, ["python3", "c.py", str(port)], network="off")
        self.assertEqual(r.status, "ok", r.stderr)
        self.assertIn("BLOCKED", r.stdout)
        self.assertNotIn("CONNECTED", r.stdout)

    def test_network_off_keeps_loopback_for_local_services(self):
        if not network_namespace_available():
            self.skipTest("unprivileged network namespaces unavailable on this host")
        script = (
            "import socket\n"
            "srv = socket.socket(); srv.bind(('127.0.0.1', 0)); srv.listen(1)\n"
            "port = srv.getsockname()[1]\n"
            "cli = socket.create_connection(('127.0.0.1', port), timeout=3)\n"
            "print('LOOPBACK OK')\n"
        )
        (self.project / "loop.py").write_text(script, encoding="utf-8")
        r = run_in_copy(self.project, ["python3", "loop.py"], network="off")
        self.assertEqual(r.status, "ok", r.stderr)
        self.assertIn("LOOPBACK OK", r.stdout)

    def test_network_off_fails_closed_when_unavailable(self):
        from unittest import mock
        import labsandbox.sandbox_exec as se
        with mock.patch.object(se, "network_namespace_available", return_value=False):
            r = run_in_copy(self.project, ["python3", "-c", "print('ran')"], network="off")
        self.assertEqual(r.status, "error")
        self.assertNotIn("ran", r.stdout)

    def test_invalid_network_mode_rejected(self):
        with self.assertRaises(ValueError):
            run_in_copy(self.project, ["true"], network="maybe")

    def test_empty_argv_rejected(self):
        with self.assertRaises(ValueError):
            run_in_copy(self.project, [])


if __name__ == "__main__":
    unittest.main()
