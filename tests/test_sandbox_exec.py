import tempfile
import unittest
from pathlib import Path

from labsandbox.sandbox_exec import run_in_copy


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

    def test_empty_argv_rejected(self):
        with self.assertRaises(ValueError):
            run_in_copy(self.project, [])


if __name__ == "__main__":
    unittest.main()
