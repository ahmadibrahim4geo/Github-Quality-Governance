import json
import tempfile
import unittest
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import gqg  # noqa: E402
import gqg_profiles  # noqa: E402


class TestProfilesAndSecurity(unittest.TestCase):
    def test_native_quality_runs_with_optional_gis_and_preserves_suite_failures(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts/quality-check.py").touch()
            (root / "adapter.py").write_text("import arcpy\n", encoding="utf-8")
            output = "# tests 2\n# pass 2\n# fail 0\n# skipped 0\n"
            with mock.patch.object(gqg_profiles, "_run_tool", return_value=(0, output, "Ran 2 tests\n\nOK (skipped=1)\n")) as run:
                result = gqg_profiles.evaluate_test_gate(root, ["python", "gis"], False, [], native_quality_entry=True)
                self.assertEqual((result["status"], result["passed"], result["skipped"]), ("WARNING", 3, 1))
                self.assertEqual(run.call_args.args[0], [sys.executable, "scripts/quality-check.py"])
            with mock.patch.object(gqg_profiles, "_run_tool", return_value=(1, output, "Ran 2 tests\n\nFAILED (failures=1)\n")):
                result = gqg_profiles.evaluate_test_gate(root, ["python", "gis"], False, [], native_quality_entry=True)
                self.assertEqual((result["status"], result["failed"]), ("FAIL", 1))

    def test_named_requirements_audit_reports_findings_and_incomplete_coverage(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "requirements-core-ci.txt").write_text("demo-package==2.0\n", encoding="utf-8")
            (root / "requirements-ci.txt").write_text("-r requirements-core-ci.txt\nunresolved>=1\n", encoding="utf-8")
            manifests = gqg_profiles.detect_dependency_manifests(root, False)
            self.assertEqual(manifests, ["requirements-ci.txt", "requirements-core-ci.txt"])
            package = {"package": {"name": "demo-package", "version": "2.0"}, "vulnerabilities": []}
            report = {"results": [{"packages": [package]}]}

            def run(cmd, cwd, **kwargs):
                snapshot = Path(cmd[cmd.index("--lockfile") + 1])
                self.assertEqual(snapshot.read_text(encoding="utf-8"), "demo-package==2.0\n")
                return int(bool(package["vulnerabilities"])), json.dumps(report), ""

            with mock.patch.object(gqg_profiles.shutil, "which", return_value="osv-scanner"), \
                 mock.patch.object(gqg_profiles, "_run_tool", side_effect=run):
                incomplete = gqg_profiles.audit_dependencies(root, manifests, False)
                self.assertEqual((incomplete["status"], incomplete["audited_pins"]), ("BLOCKED", 1))
                package["vulnerabilities"] = [{"id": "TEST-ADVISORY"}]
                unsafe = gqg_profiles.audit_dependencies(root, manifests, False)
                self.assertEqual((unsafe["status"], unsafe["advisory_ids"]), ("FAIL", ["TEST-ADVISORY"]))
                package["vulnerabilities"] = []
                (root / "requirements-ci.txt").write_text("-r requirements-core-ci.txt\n", encoding="utf-8")
                (root / "package-lock.json").write_text('{"lockfileVersion": 3}', encoding="utf-8")
                mixed_manifests = gqg_profiles.detect_dependency_manifests(root, False)
                mixed = gqg_profiles.audit_dependencies(root, mixed_manifests, False)
                self.assertEqual((mixed["status"], mixed["audited_pins"]), ("BLOCKED", 1))
                self.assertIn("package-lock.json", mixed["note"])
                package["vulnerabilities"] = [{"id": "TEST-ADVISORY"}]
                self.assertEqual(gqg_profiles.audit_dependencies(root, mixed_manifests, False)["status"], "FAIL")

    def test_missing_pytest_and_failing_ctest_remain_visible(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            commands = [("pytest", [sys.executable, "-m", "pytest"]), ("ctest", ["ctest"])]
            with mock.patch.object(gqg_profiles, "_native_test_commands", return_value=(commands, [])), \
                 mock.patch.object(gqg_profiles.shutil, "which", return_value="ctest"), \
                 mock.patch.object(gqg_profiles.importlib.util, "find_spec", return_value=None), \
                 mock.patch.object(gqg_profiles, "_run_cmake", return_value=(1, "1 tests failed out of 2", "")):
                result = gqg_profiles.evaluate_test_gate(root, ["python", "cpp"], False, [])
            self.assertEqual((result["status"], result["passed"], result["failed"], result["blocked"]), ("FAIL", 1, 1, 1))

    def test_native_runner_summaries_preserve_counts_and_zero_tests(self) -> None:
        cases = [
            ("maven", "Tests run: 4, Failures: 1, Errors: 1, Skipped: 1", (1, 2, 1)),
            ("gradle", "4 tests completed, 1 failed, 1 skipped", (2, 1, 1)),
            ("ctest", "***Skipped\n0 tests failed out of 2", (1, 0, 1)),
            ("phpunit", "Tests: 4, Assertions: 3, Skipped: 1", (3, 0, 1)),
            ("rspec", "4 examples, 1 failure, 1 pending", (2, 1, 1)),
            ("swift", "Executed 4 tests, with 1 failure", (3, 1, 0)),
            ("dart", "+3 ~1 -1: Some tests failed", (3, 1, 1)),
            ("flutter", "+4: All tests passed", (4, 0, 0)),
            ("dbt", "Done. PASS=2 WARN=0 ERROR=1 SKIP=1", (2, 1, 1)),
            ("cargo", "test result: ok. 1 passed; 0 failed; 0 ignored\ntest result: ok. 2 passed; 0 failed; 1 ignored", (3, 0, 1)),
            ("dotnet", "Failed: 1, Passed: 3, Skipped: 1, Total: 5", (3, 1, 1)),
            ("unittest", "Ran 2 tests\nOK (expected failures=1)", (1, 0, 1)),
        ]
        for runner, output, expected in cases:
            with self.subTest(runner=runner):
                result = gqg_profiles.parse_test_output(output, 0, runner=runner)
                self.assertEqual(tuple(result[key] for key in ("passed", "failed", "skipped")), expected)
                self.assertEqual(gqg_profiles.parse_test_output("", 0, runner=runner)["total"], 0)

    def test_q19_colocated_python_suite_cannot_mask_node_failure_or_empty_evidence(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tests").mkdir()
            (root / "tests" / "test_example.py").touch()
            (root / "package.json").write_text('{"scripts":{"test":"node --test"}}', encoding="utf-8")
            for node_result, expected in [((1, "# tests 1\n# fail 1", ""), "FAIL"), ((0, "", ""), "BLOCKED")]:
                with self.subTest(expected=expected), mock.patch("gqg_profiles.shutil.which", return_value="npm"):
                    def run(command, *_args, **_kwargs):
                        return node_result if command[0] == "npm" else (0, "Ran 1 test\nOK", "")

                    with mock.patch("gqg_profiles._run_tool", side_effect=run):
                        result = gqg_profiles.evaluate_test_gate(root, ["python", "nodejs"], False, [])
                self.assertEqual(result["status"], expected)
                self.assertEqual(result["passed"], 1)
                self.assertEqual({module["runner"] for module in result["modules"]}, {"unittest", "node"})

    def test_q02_mixed_pass_fail_skip_counts_never_collapsed_to_pass(self) -> None:
        sample = (
            "test_a ... ok\n"
            "test_b ... FAIL\n"
            "test_c ... skipped 'todo'\n"
            "test_d ... ERROR\n"
            "Ran 4 tests in 0.01s\n"
            "FAILED (failures=1, errors=1, skipped=1)\n"
        )
        parsed = gqg_profiles.parse_pytest_or_unittest_output(sample, rc=1)
        self.assertEqual(parsed["total"], 4)
        self.assertEqual(parsed["passed"], 1)
        self.assertEqual(parsed["failed"], 2)
        self.assertEqual(parsed["skipped"], 1)

    def test_q04_dependency_manifest_without_scanner_blocks_g05(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Deps\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>D</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )
            (root / "package-lock.json").write_text('{"name":"demo","lockfileVersion":3}\n', encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_ok.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertEqual(1, 1)\n",
                encoding="utf-8",
            )
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            g05 = next(g for g in rep["gates"] if g["id"] == "G05")
            self.assertEqual(g05["status"], "BLOCKED")
            self.assertEqual(rep["readiness_status"], "BLOCKED")

    def test_q06_unconfigured_workflow_template_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wf_dir = root / ".github" / "workflows"
            wf_dir.mkdir(parents=True)
            (wf_dir / "ci.yml").write_text(
                "name: CI\n"
                "on: [push]\n"
                "permissions:\n"
                "  contents: read\n"
                "concurrency:\n"
                "  group: ci\n"
                "jobs:\n"
                "  check:\n"
                "    runs-on: ubuntu-latest\n"
                "    timeout-minutes: 5\n"
                "    steps:\n"
                "      - run: echo REPLACE_WITH_COMMAND\n",
                encoding="utf-8",
            )
            audit = gqg.audit_github_workflows(root)
            self.assertEqual(audit["status"], "FAIL")
            self.assertTrue(any("unconfigured-workflow-template" in f["rule"] for f in audit["findings"]))

    def test_q07_go_rust_discovery_without_build_cannot_pass_g06(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Go Demo\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Go</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )
            (root / "go.mod").write_text("module example.com/demo\n", encoding="utf-8")
            # Audit mode (run_tests=False) -> discovery alone must NOT mark G06 PASS
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Audit", run_tests=False)
            g06 = next(g for g in rep["gates"] if g["id"] == "G06")
            self.assertNotEqual(g06["status"], "PASS")

    def test_q19_monorepo_failing_submodule_is_not_masked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Mono\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>M</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )
            (root / "packages" / "pkg-pass" / "tests").mkdir(parents=True)
            (root / "packages" / "pkg-pass" / "tests" / "test_a.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(1, 1)\n",
                encoding="utf-8",
            )
            (root / "packages" / "pkg-fail" / "tests").mkdir(parents=True)
            (root / "packages" / "pkg-fail" / "tests" / "test_b.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_b(self):\n        self.assertEqual(1, 2)\n",
                encoding="utf-8",
            )
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            g04 = next(g for g in rep["gates"] if g["id"] == "G04")
            self.assertEqual(g04["status"], "FAIL")
            self.assertEqual(rep["test_results"]["passed"], 1)
            self.assertEqual(rep["test_results"]["failed"], 1)
            self.assertEqual(len(rep["module_results"]), 2)

    def test_gis_missing_arcpy_reports_blocked_not_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# GIS\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>G</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )
            (root / "tool.py").write_text("import arcpy\n", encoding="utf-8")
            (root / "sample.geojson").write_text('{"type":"FeatureCollection"}\n', encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_ok.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            g04 = next(g for g in rep["gates"] if g["id"] == "G04")
            self.assertEqual(g04["status"], "BLOCKED")
            self.assertIn("arcpy", g04["summary"])


if __name__ == "__main__":
    unittest.main()
