import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from labsandbox.cli import main


class CliTests(unittest.TestCase):
    def setUp(self):
        self.db = str(Path(tempfile.mkdtemp(prefix="labcli-")) / "cli.db")

    def run_cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["--db", self.db, *args])
        return code, buf.getvalue()

    def test_health_exit_zero(self):
        code, out = self.run_cli("health")
        self.assertEqual(code, 0)
        self.assertIn("Health: OK", out)

    def test_run_passes_and_records_baseline(self):
        code, out = self.run_cli("run")
        self.assertEqual(code, 0, out)
        self.assertIn("PASSED", out)

    def test_unmatched_scenario_selection_fails_loudly(self):
        code, out = self.run_cli("run", "--scenario", "does.not.exist")
        self.assertEqual(code, 2)
        self.assertIn("nothing was run", out)

    def test_features_lists_coverage(self):
        code, out = self.run_cli("features")
        self.assertEqual(code, 0)
        self.assertIn("Coverage", out)

    def test_bad_project_is_a_clean_error(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["--db", self.db, "--project", "no.such.project", "features"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
