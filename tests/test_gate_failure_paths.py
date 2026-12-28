"""Independent fixtures for failures that must prevent local or release readiness."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import gqg
import gqg_docs
import gqg_github
import gqg_profiles


class TestGateFailurePaths(unittest.TestCase):
    def test_external_bilingual_skill_keeps_its_own_version_and_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"version": "1.0.0", "docs": {"languages": ["en", "ar"], "facts": {"version": "4.8.0"}}}
            (root / ".gqg.json").write_text(json.dumps(config), encoding="utf-8")
            (root / "README.md").write_text("# Target\n**Version:** \x604.8.0\x60\n", encoding="utf-8")
            (root / "README.ar.md").write_text("# \u062a\u062d\u0642\u0642\n", encoding="utf-8")
            (root / "AGENTS.md").write_text("# \u062a\u062d\u0642\u0642\n", encoding="utf-8")
            skill = root / "SKILL.md"
            skill.write_text(
                '---\nname: target-skill\ndescription: Bilingual target\nmetadata:\n  version: "4.8.0"\n---\n'
                "# \u062a\u062d\u0642\u0642\n", encoding="utf-8",
            )
            (root / "engine.py").write_text("value = 1\n", encoding="utf-8")
            self.assertTrue(gqg.validate_skill(skill.parent, strict=True, gqg_policy=False)["valid"])
            report = gqg.evaluate_gates(root, ROOT, mode="GQG Preflight", run_tests=True)
            gates = {gate["id"]: gate["status"] for gate in report["gates"]}
            self.assertEqual((gates["G03"], gates["G06"], gates["G08"]), ("PASS", "PASS", "PASS"))
            skill.write_text(skill.read_text(encoding="utf-8").replace("4.8.0", "4.7.0"), encoding="utf-8")
            report = gqg.evaluate_gates(root, ROOT, mode="GQG Preflight", run_tests=True)
            gates = {gate["id"]: gate["status"] for gate in report["gates"]}
            self.assertEqual((gates["G03"], gates["G06"], gates["G08"], gates["G09"]), ("FAIL", "PASS", "FAIL", "FAIL"))

    def test_core_validation_reports_independent_version_and_language_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "VERSION").write_text("1.1.0", encoding="utf-8")
            (root / "SKILL.md").write_text("---\ncompatibility: Local\nmetadata: invalid\n---\nGuide\n", encoding="utf-8")
            (root / "AGENTS.md").write_text("Missing version header", encoding="utf-8")
            (root / "README.md").write_text("Readme \u062a", encoding="utf-8")
            for relative in ("compatibility/registry.json", "integrations/mcp/gqg_mcp_manifest.json"):
                target = root / relative
                target.parent.mkdir(parents=True)
                target.write_text('{"version":"1.0.1"}', encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs/index.html").write_text('<span data-en="V1.0.1">Old</span>', encoding="utf-8")
            result = gqg.validate_skill(root, strict=True)
            self.assertFalse(result["valid"])
            for expected in ("name", "description", "AGENTS.md", "registry.json", "gqg_mcp_manifest", "badge", "Language policy"):
                self.assertTrue(any(expected in issue for issue in result["errors"]), (expected, result))
            self.assertTrue(any("metadata" in issue for issue in result["warnings"]))
            self.assertTrue(any("README" in issue for issue in result["warnings"]))
            self.assertFalse(gqg.validate_skill(root)["valid"])

    def test_distribution_rejects_distinct_archive_and_manifest_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "VERSION").write_text("1.1.0\n", encoding="utf-8")
            (root / "SKILL.md").write_text("Skill\n", encoding="utf-8")
            self.assertFalse(gqg.build_dist(root, verify=True)["ok"])
            built = gqg.build_dist(root)
            manifest = root / "dist/manifest.json"
            initial = json.loads(manifest.read_text(encoding="utf-8"))
            manifest.write_text("malformed", encoding="utf-8")
            self.assertTrue(any("Invalid manifest" in issue for issue in gqg.build_dist(root, verify=True)["errors"]))
            initial["files"][0]["path"] = "unlisted.txt"
            manifest.write_text(json.dumps(initial), encoding="utf-8")
            archive = Path(built["archive"])
            with zipfile.ZipFile(archive, "a") as contents:
                contents.writestr("/unlisted.txt", "Extra fixture file")
            errors = gqg.build_dist(root, verify=True)["errors"]
            for expected in ("Unexpected manifest", "Unsafe archive path", "stale/extra files"):
                self.assertTrue(any(expected in issue for issue in errors), errors)
            with zipfile.ZipFile(archive, "w") as contents:
                contents.writestr("github-quality-governance/VERSION", "1.1.0\n")
            self.assertTrue(any("Archive missing" in issue for issue in gqg.build_dist(root, verify=True)["errors"]))

            gqg.build_dist(root)
            initial = json.loads(manifest.read_text(encoding="utf-8"))
            initial["files"][0].pop("size")
            manifest.write_text(json.dumps(initial), encoding="utf-8")
            with (root / "dist/SHA256SUMS").open("a", encoding="utf-8") as checksums:
                checksums.write("\n")
            with zipfile.ZipFile(archive, "w") as contents:
                contents.writestr("github-quality-governance/VERSION", "1.1.0\n")
                contents.writestr("github-quality-governance/SKILL.md", "Different skill content\n")
                with self.assertWarns(UserWarning):
                    contents.writestr("github-quality-governance/SKILL.md", "Duplicate skill content\n")
            errors = gqg.build_dist(root, verify=True)["errors"]
            for expected in ("missing path/sha256/size", "Duplicate archive entry", "Parity content mismatch"):
                self.assertTrue(any(expected in issue for issue in errors), errors)

    def test_staged_preflight_reports_git_errors_and_uses_index_after_rename(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(gqg.run_preflight(root, ROOT, staged_only=True)["ok"])

            def git(*args):
                subprocess.run(["git", *args], cwd=root, capture_output=True, check=True)

            git("init", "-b", "main")
            git("config", "user.email", "fixture@example.invalid")
            git("config", "user.name", "Fixture")
            self.assertTrue(gqg.check_staged_doc_completeness(root)["ok"])
            (root / "README.md").write_text("# Fixture\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs/index.html").write_text('<html lang="en"><a href="guide.html">Guide</a></html>', encoding="utf-8")
            (root / "docs/guide.html").write_text('<html lang="en"><title>Guide</title></html>', encoding="utf-8")
            git("add", ".")
            git("commit", "-m", "fixture baseline")
            git("mv", "docs/guide.html", "docs/guide-new.html")
            (root / "docs/index.html").write_text('<html lang="en"><a href="guide-new.html">Guide</a></html>', encoding="utf-8")
            self.assertTrue(gqg_docs.verify_docs(root)["ok"])
            result = gqg.run_preflight(root, ROOT, staged_only=True)
            self.assertFalse(result["docs_verification"]["ok"])
            git("add", "docs/index.html")
            self.assertTrue(gqg.run_preflight(root, ROOT, staged_only=True)["ok"])
            with mock.patch.object(gqg, "run_cmd", side_effect=[(0, "README.md\0", ""), (1, "", "index locked")]):
                self.assertIn("index locked", gqg.check_staged_doc_completeness(root)["reason"])

    def test_release_verification_stops_when_live_evidence_is_unavailable(self):
        checksums = {"package.zip": "a" * 64}
        asset = {"name": "package.zip", "digest": "sha256:" + checksums["package.zip"]}
        for release, expected in [({"draft": True, "assets": [asset]}, "draft"),
                                  ({"assets": [asset, asset]}, "duplicate")]:
            self.assertTrue(any(expected in issue for issue in gqg_github.evaluate_g12_post_release(release, checksums)["errors"]))
        with mock.patch.object(gqg_github, "fetch_github_json", return_value={"ok": False, "error_kind": "offline"}):
            self.assertEqual(gqg_github.verify_release_downloads("org/repo", "v1.1.0", checksums)["status"], "BLOCKED")
        observed = {"ok": True, "data": {"tag_name": "v1.1.0", "assets": [asset]}}
        with mock.patch.object(gqg_github, "fetch_github_json", return_value=observed):
            self.assertEqual(gqg_github.verify_release_downloads("org/repo", "v2.0.0", checksums)["status"], "FAIL")
            with mock.patch.object(gqg_github.shutil, "which", return_value=None):
                self.assertEqual(gqg_github.verify_release_downloads("org/repo", "v1.1.0", checksums)["status"], "BLOCKED")
            with mock.patch.object(gqg_github.shutil, "which", return_value="gh"), mock.patch.object(
                    gqg_github.subprocess, "run", side_effect=subprocess.TimeoutExpired("gh", 120)):
                self.assertEqual(gqg_github.verify_release_downloads("org/repo", "v1.1.0", checksums)["status"], "BLOCKED")

    def test_nonpassing_gate_results_prevent_preflight_readiness(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Gate validation\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs/index.html").write_text('<html lang="en"><title>Guide</title></html>', encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests/test_example.py").write_text(
                "import unittest\nclass TestExample(unittest.TestCase):\n    def test_success(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            for affected, replacement, expected in [
                ("audit_dependencies", {"status": "FAIL", "note": "declared dependency finding"}, "FAIL"),
                ("evaluate_build_gate", ("BLOCKED", "missing compiler", []), "BLOCKED"),
            ]:
                with self.subTest(expected=expected), mock.patch.object(gqg_profiles, affected, return_value=replacement):
                    report = gqg.evaluate_gates(root, ROOT, mode="GQG Preflight", run_tests=True)
                    gates = {row["id"]: row["status"] for row in report["gates"]}
                    self.assertEqual(gates["G09"], expected)
            (root / "docs/orphan.html").write_text('<html lang="en"><title>Orphan</title></html>', encoding="utf-8")
            report = gqg.evaluate_gates(root, ROOT, mode="GQG Preflight", run_tests=True)
            self.assertEqual(next(row["status"] for row in report["gates"] if row["id"] == "G09"), "WARNING")
            (root / "docs/orphan.html").unlink()
            with mock.patch.object(gqg, "audit_github_workflows", return_value={"present": True, "status": "WARNING"}):
                report = gqg.evaluate_gates(root, ROOT, mode="GQG Preflight", run_tests=True)
            gates = {row["id"]: row["status"] for row in report["gates"]}
            self.assertEqual((gates["G05"], gates["G09"]), ("WARNING", "WARNING"))

    def test_self_audit_checks_real_distribution_and_reports_failed_cli_smoke(self):
        report = gqg.evaluate_gates(ROOT, ROOT, mode="GQG Audit", run_tests=False)
        statuses = {row["id"]: row["status"] for row in report["gates"]}
        self.assertEqual(statuses["G05"], "PASS")
        self.assertEqual(statuses["G06"], "PASS")
        self.assertEqual(statuses["G07"], "PASS")
        with mock.patch.object(gqg_profiles, "_run_tool", return_value=(1, "", "fixture CLI failure")):
            status, reason, _ = gqg_profiles.evaluate_build_gate(ROOT, ["python"], True, True, "PASS", [])
            self.assertEqual(status, "FAIL")
            self.assertIn("CLI smoke check", reason)

    def test_missing_generator_blocks_documentation_without_mutating_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "hugo.toml").write_text('title = "Site"\n', encoding="utf-8")
            with mock.patch.object(gqg_docs.shutil, "which", return_value=None):
                result = gqg_docs.sync_docs(root)
            self.assertIn("Site generator is unavailable: hugo", result["error"])
            self.assertFalse(result["changed"])
            self.assertFalse((root / "README.md").exists())
