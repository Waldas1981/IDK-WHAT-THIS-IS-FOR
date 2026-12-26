"""Platform adapters and the execution pipeline, run on real fixture projects."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from labsandbox.pipeline import check_tool, run_pipeline
from labsandbox.platforms import detect
from labsandbox.platforms.base import CommandSpec, PlatformAdapter, ProjectProfile, ToolRequirement

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class _Custom(PlatformAdapter):
    """Adapter built per test, so each failure mode is exercised precisely."""
    name = "custom"
    marker_files = ("pyproject.toml",)

    def __init__(self, commands, tools=None):
        self._commands = tuple(commands)
        self._tools = tools or (ToolRequirement("python3", ("python3", "--version"), "run", "3.9"),)

    def profile(self, project):
        return ProjectProfile("custom", "Python", "none", "none", "none", "none", "none")

    def tools(self):
        return self._tools

    def commands(self):
        return self._commands

    def not_applicable(self):
        return frozenset({"dependencies_configured", "integration_tests", "end_to_end_tests",
                          "regression_tests", "compatibility"})


class DetectionTests(unittest.TestCase):
    def test_each_fixture_maps_to_its_adapter(self):
        expected = {"py_ok": "python-application", "py_bad": "python-application", "node_ok": "node-javascript",
                    "c_ok": "c-native", "mc_fabric": "minecraft-java-mod", "api_ok": "api-service",
                    "db_ok": "sqlite-database"}
        for name, adapter_name in expected.items():
            self.assertEqual(detect(FIXTURES / name).name, adapter_name, name)

    def test_unknown_project_is_unsupported(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "notes.txt").write_text("nothing buildable", encoding="utf-8")
            self.assertIsNone(detect(Path(tmp)))


class ToolCheckTests(unittest.TestCase):
    def test_version_below_minimum_is_not_ok(self):
        check = check_tool(ToolRequirement("python3", ("python3", "--version"), "run", "99"))
        self.assertTrue(check.present)
        self.assertFalse(check.ok)
        self.assertIn("older than required", check.detail)

    def test_missing_tool_is_not_present(self):
        check = check_tool(ToolRequirement("nope", ("no-such-binary-xyz", "--version"), "run"))
        self.assertFalse(check.present)
        self.assertFalse(check.ok)


class PipelinePassTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _run(self, name):
        adapter = detect(FIXTURES / name)
        return run_pipeline(adapter, FIXTURES / name, Path(self.tmp.name) / "work"), Path(self.tmp.name) / "work"

    def test_python_app_builds_launches_and_passes_unit_tests(self):
        report, work = self._run("py_ok")
        self.assertTrue((work / "dist" / "app.pyz").is_file(), "artifact must exist in the work copy")
        for key in ("compilation", "artifact", "launched", "features_loaded", "unit_tests"):
            self.assertEqual(report.categories[key], "done", key)
        self.assertEqual(report.categories["acceptance"], "not_started")
        self.assertTrue(report.applicable_verified)
        self.assertFalse(report.fully_verified, "acceptance is user-defined, so never fully verified")

    def test_python_app_with_a_failing_test_is_not_verified(self):
        report, _ = self._run("py_bad")
        self.assertEqual(report.categories["compilation"], "done")
        self.assertEqual(report.categories["unit_tests"], "failed")
        self.assertFalse(report.applicable_verified)
        test_run = next(r for r in report.runs if r.stage == "test")
        self.assertIn("FAILED", test_run.stderr_tail)

    def test_node_package_passes_all_applicable_stages(self):
        report, _ = self._run("node_ok")
        self.assertTrue(report.applicable_verified)
        self.assertEqual(report.categories["dependencies_configured"], "done")
        self.assertEqual(report.categories["unit_tests"], "done")

    def test_api_service_is_launched_and_exercised_over_http(self):
        report, work = self._run("api_ok")
        self.assertTrue((work / "dist" / "api.pyz").is_file())
        for key in ("compilation", "artifact", "launched", "features_loaded", "integration_tests", "unit_tests"):
            self.assertEqual(report.categories[key], "done", key)
        self.assertTrue(report.applicable_verified)

    def test_planted_api_bug_is_caught_by_the_integration_stage(self):
        import shutil
        src = Path(self.tmp.name) / "api_bug"
        shutil.copytree(FIXTURES / "api_ok", src)
        target = src / "service" / "api_service.py"
        text = target.read_text(encoding="utf-8")
        broken = text.replace("if not isinstance(name, str) or not name.strip():", "if False:")
        self.assertNotEqual(text, broken, "planted bug must change the source")
        target.write_text(broken, encoding="utf-8")
        report = run_pipeline(detect(src), src, Path(self.tmp.name) / "work_bug")
        self.assertEqual(report.categories["launched"], "done")
        self.assertEqual(report.categories["integration_tests"], "failed")
        self.assertFalse(report.applicable_verified)

    def test_sqlite_database_builds_and_passes(self):
        report, work = self._run("db_ok")
        self.assertTrue((work / "build" / "app.db").is_file())
        self.assertEqual(report.categories["features_loaded"], "done")
        self.assertEqual(report.categories["unit_tests"], "done")
        self.assertEqual(report.categories["launched"], "not_applicable")
        self.assertTrue(report.applicable_verified)

    def test_c_program_builds_with_make_and_passes_tests(self):
        report, work = self._run("c_ok")
        self.assertTrue((work / "build" / "app").is_file())
        self.assertTrue(report.applicable_verified)


class PipelineHonestyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name) / "proj"
        self.project.mkdir()
        (self.project / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
        (self.project / "data.txt").write_text("x", encoding="utf-8")
        self.work = Path(self.tmp.name) / "work"

    def test_missing_tools_block_everything_and_claim_nothing(self):
        adapter = detect(FIXTURES / "mc_fabric")
        with mock.patch("labsandbox.pipeline.shutil.which", return_value=None):
            report = run_pipeline(adapter, FIXTURES / "mc_fabric", self.work)
        self.assertFalse(self.work.exists(), "no copy should be made when the environment is incomplete")
        self.assertTrue(all(not t.ok for t in report.tools))
        self.assertEqual(report.categories["compilation"], "blocked")
        self.assertEqual(report.categories["artifact"], "blocked")
        self.assertNotIn("done", {v for k, v in report.categories.items() if k != "source_written"})
        self.assertTrue(all(r.status == "skipped" for r in report.runs))
        self.assertFalse(report.applicable_verified)

    def test_artifact_command_without_new_file_is_failed(self):
        adapter = _Custom([CommandSpec("build", ("artifact",), ("python3", "-c", "pass"), "claims an artifact")])
        report = run_pipeline(adapter, self.project, self.work)
        self.assertEqual(report.categories["artifact"], "failed")
        self.assertIn("no new file", report.runs[0].note)

    def test_expected_output_must_appear(self):
        adapter = _Custom([CommandSpec("launch", ("launched", "features_loaded"),
                                       ("python3", "-c", "print('hello')"), "launch", expect="FEATURES OK")])
        report = run_pipeline(adapter, self.project, self.work)
        self.assertEqual(report.categories["launched"], "failed")
        self.assertEqual(report.categories["features_loaded"], "failed")
        self.assertIn("FEATURES OK", report.runs[0].note)

    def test_first_failure_skips_later_commands(self):
        adapter = _Custom([
            CommandSpec("build", ("compilation",), ("python3", "-c", "import sys; sys.exit(3)"), "broken build"),
            CommandSpec("test", ("unit_tests",), ("python3", "-c", "print('never')"), "tests"),
        ])
        report = run_pipeline(adapter, self.project, self.work)
        self.assertEqual(report.runs[0].status, "failed")
        self.assertEqual(report.runs[0].exit_code, 3)
        self.assertEqual(report.runs[1].status, "skipped")
        self.assertEqual(report.categories["compilation"], "failed")
        self.assertEqual(report.categories["unit_tests"], "skipped")

    def test_acceptance_is_never_set_automatically(self):
        adapter = _Custom([CommandSpec("test", ("unit_tests",), ("python3", "-c", "print('ok')"), "tests")])
        report = run_pipeline(adapter, self.project, self.work)
        self.assertEqual(report.categories["unit_tests"], "done")
        self.assertEqual(report.categories["acceptance"], "not_started")
        self.assertFalse(report.fully_verified)


if __name__ == "__main__":
    unittest.main()
