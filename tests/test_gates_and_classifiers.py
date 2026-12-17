import subprocess
import tempfile
import unittest
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import gqg  # noqa: E402


class TestGatesAndClassifiers(unittest.TestCase):
    def test_failed_test_blocks_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tests_dir = root / "tests"
            tests_dir.mkdir()
            (tests_dir / "test_fail.py").write_text(
                "import unittest\n"
                "class T(unittest.TestCase):\n"
                "    def test_broken(self):\n"
                "        self.assertEqual(1, 2)\n",
                encoding="utf-8",
            )
            report = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            g04 = next(g for g in report["gates"] if g["id"] == "G04")
            g09 = next(g for g in report["gates"] if g["id"] == "G09")
            self.assertEqual(g04["status"], "FAIL")
            self.assertEqual(g09["status"], "FAIL")
            self.assertEqual(report["readiness_status"], "NOT READY")

    def test_missing_tests_reports_blocked_not_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            report = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            g04 = next(g for g in report["gates"] if g["id"] == "G04")
            self.assertEqual(g04["status"], "BLOCKED")
            self.assertNotEqual(report["readiness_status"], "READY FOR PUSH")

    def test_p0_01_invalid_syntax_and_all_skipped_tests_cannot_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=str(root), capture_output=True, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(root), check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=str(root), check=True)
            (root / "README.md").write_text("# Broken Demo\n", encoding="utf-8")
            (root / "broken.py").write_text("def broken(:\n    pass\n", encoding="utf-8")
            tests_dir = root / "tests"
            tests_dir.mkdir()
            (tests_dir / "test_skipped.py").write_text(
                "import unittest\n"
                "class T(unittest.TestCase):\n"
                "    @unittest.skip('skipped deliberately')\n"
                "    def test_skip(self):\n"
                "        self.assertTrue(False)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-m", "broken"], cwd=str(root), capture_output=True, check=True)

            report = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            g03 = next(g for g in report["gates"] if g["id"] == "G03")
            g04 = next(g for g in report["gates"] if g["id"] == "G04")
            g09 = next(g for g in report["gates"] if g["id"] == "G09")
            self.assertEqual(g03["status"], "FAIL")
            self.assertEqual(g04["status"], "BLOCKED")
            self.assertEqual(report["test_results"]["passed"], 0)
            self.assertEqual(report["test_results"]["skipped"], 1)
            self.assertEqual(g09["status"], "FAIL")
            self.assertEqual(report["readiness_status"], "NOT READY")

    def test_untracked_file_changes_working_tree_digest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=str(root), capture_output=True, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(root), check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=str(root), check=True)
            (root / "a.txt").write_text("one", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), capture_output=True, check=True)

            (root / "untracked.py").write_text("v = 1\n", encoding="utf-8")
            d1 = gqg.inspect_git_baseline(root)["working_tree_digest"]
            (root / "untracked.py").write_text("v = 2\n", encoding="utf-8")
            d2 = gqg.inspect_git_baseline(root)["working_tree_digest"]
            self.assertIsNotNone(d1)
            self.assertEqual(len(d1), 64)
            self.assertNotEqual(d1, d2)

    def test_passing_synthetic_repo_and_user_files_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=str(root), capture_output=True, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(root), check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=str(root), check=True)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Demo</title></head><body><h1>Demo</h1></body></html>\n',
                encoding="utf-8",
            )
            tests_dir = root / "tests"
            tests_dir.mkdir()
            (tests_dir / "test_ok.py").write_text(
                "import unittest\n"
                "class T(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        self.assertEqual(2 + 2, 4)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), capture_output=True, check=True)

            report = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertEqual(report["readiness_status"], "READY FOR PUSH")
            self.assertEqual((root / "README.md").read_text(encoding="utf-8"), "# Demo\n")

    def test_missing_landing_index_fails_g08(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=str(root), capture_output=True, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(root), check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=str(root), check=True)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            tests_dir = root / "tests"
            tests_dir.mkdir()
            (tests_dir / "test_ok.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertEqual(1, 1)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), capture_output=True, check=True)
            # Without HTML docs or html_docs=always, non-HTML repo cleanly skips HTML (G08 PASS)
            report_no_html = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            g08_no_html = next(g for g in report_no_html["gates"] if g["id"] == "G08")
            self.assertEqual(g08_no_html["status"], "PASS")
            # When HTML docs are explicitly required (html_docs=always), missing landing index MUST fail G08
            (root / ".gqg.json").write_text('{"docs": {"html_docs": "always"}}\n', encoding="utf-8")
            report = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            g08 = next(g for g in report["gates"] if g["id"] == "G08")
            self.assertEqual(g08["status"], "FAIL")
            self.assertEqual(report["readiness_status"], "NOT READY")

    def test_failure_classification_categories(self) -> None:
        samples = [
            ("ModuleNotFoundError: No module named 'foo'", "Dependency Failure"),
            ("AssertionError: 1 != 2", "Test Failure"),
            ("403 Forbidden: Resource not accessible by integration", "Permission Failure"),
            ("No space left on device", "Infrastructure Failure"),
            ("502 Bad Gateway from upstream API", "External Service Failure"),
            ("YAML parse error in workflow", "Configuration Failure"),
            ("SHA256 checksum mismatch in dist", "Packaging Failure"),
            ("Superseded by passing run on same branch", "Historical Resolved Failure"),
        ]
        for log, expected in samples:
            res = gqg.classify_failure(log)
            self.assertEqual(res["primary_category"], expected)

    def test_notification_classification_classes(self) -> None:
        self.assertEqual(gqg.classify_notification({"security_alert": True}), "Security Alert")
        self.assertEqual(gqg.classify_notification({"action_required": True}), "Action Required")
        self.assertEqual(gqg.classify_notification({"external_blocker": True}), "External Blocker")
        self.assertEqual(
            gqg.classify_notification({"latest_conclusion": "success", "previous_conclusion": "failure"}),
            "Successful Recovery",
        )
        self.assertEqual(
            gqg.classify_notification({"latest_conclusion": "failure", "consecutive_failures": 3}),
            "Repeated Failure",
        )
        self.assertEqual(
            gqg.classify_notification({"latest_conclusion": "failure", "previous_conclusion": "success"}),
            "New Regression",
        )

    def test_secret_redaction_in_urls(self) -> None:
        red = gqg.redact_secrets("https://user:supersecret123@github.com/org/repo.git")
        self.assertNotIn("supersecret123", red)
        self.assertIn("https://***:***@", red)


if __name__ == "__main__":
    unittest.main()
