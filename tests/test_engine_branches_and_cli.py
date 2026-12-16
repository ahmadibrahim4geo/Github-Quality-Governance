import contextlib
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import gqg  # noqa: E402
import gqg_docs  # noqa: E402
import gqg_github  # noqa: E402
import gqg_profiles  # noqa: E402
import gqg_self_verifier  # noqa: E402


class TestEngineBranchesAndCli(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = gqg.main(argv)
        return rc, buf.getvalue()

    def test_cli_subcommands_end_to_end(self) -> None:
        rc, out = self._run_cli(["invoke", "GQG audit this repository"])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(out)["activated"])

        rc_no, _ = self._run_cli(["invoke", "hello world"])
        self.assertEqual(rc_no, 2)

        rc_d, out_d = self._run_cli(["discover", "--repo", str(REPO_ROOT)])
        self.assertEqual(rc_d, 0)
        self.assertIn("ai-skill", json.loads(out_d)["detected_profiles"])

        rc_a, _ = self._run_cli(["audit", "--repo", str(REPO_ROOT)])
        self.assertEqual(rc_a, 0)

        rc_cf, out_cf = self._run_cli(["classify-failure", "No space left on device"])
        self.assertEqual(rc_cf, 0)
        self.assertEqual(json.loads(out_cf)["primary_category"], "Infrastructure Failure")

        rc_cn, out_cn = self._run_cli(["classify-notification", '{"latest_conclusion":"success"}'])
        self.assertEqual(rc_cn, 0)
        self.assertEqual(json.loads(out_cn)["classification"], "Informational Notification")

        rc_v, _ = self._run_cli(["validate-skill", "--strict"])
        self.assertEqual(rc_v, 0)

        rc_s, _ = self._run_cli(["sync-adapters", "--check"])
        self.assertEqual(rc_s, 0)

        rc_bd, _ = self._run_cli(["build-dist", "--verify"])
        self.assertEqual(rc_bd, 0)

        rc_dp, out_dp = self._run_cli(["docs", "plan", "--repo", str(REPO_ROOT)])
        self.assertEqual(rc_dp, 0)
        self.assertIn("candidate_paths", json.loads(out_dp))

        rc_dv, _ = self._run_cli(["docs", "verify", "--repo", str(REPO_ROOT)])
        self.assertEqual(rc_dv, 0)

        rc_dpr, out_dpr = self._run_cli(["docs", "preview", "--repo", str(REPO_ROOT), "--verify-routes"])
        self.assertEqual(rc_dpr, 0)
        self.assertTrue(json.loads(out_dpr)["ok"])

        rc_sc, _ = self._run_cli(["self-check", "--repo", str(REPO_ROOT)])
        self.assertEqual(rc_sc, 0)

        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            out_file = troot / "report.json"
            (troot / "README.md").write_text("# CLI\n", encoding="utf-8")
            (troot / "docs").mkdir()
            (troot / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>C</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )
            rc_ds, _ = self._run_cli(["docs", "sync", "--repo", str(troot)])
            self.assertEqual(rc_ds, 0)
            rc_g, _ = self._run_cli(["gates", "--repo", str(troot), "--mode", "GQG Audit", "--out", str(out_file)])
            self.assertEqual(rc_g, 1)  # Audit mode leaves G04/G06 NOT RUN -> PARTIALLY VERIFIED
            self.assertTrue(out_file.is_file())

            # github-check on repo without GitHub remote -> NOT APPLICABLE (0)
            rc_gh, out_gh = self._run_cli(["github-check", "--repo", str(troot)])
            self.assertEqual(rc_gh, 0)
            self.assertEqual(json.loads(out_gh)["status"], "NOT APPLICABLE")

    def test_validate_skill_and_frontmatter_without_pyyaml_error_branches(self) -> None:
        orig_yaml = sys.modules.get("yaml")
        sys.modules["yaml"] = None  # type: ignore[assignment]
        try:
            fm, _, errs = gqg.parse_skill_frontmatter(REPO_ROOT / "SKILL.md")
            self.assertEqual(errs, [])
            assert fm is not None
            self.assertEqual(fm["name"], "github-quality-governance")

            with tempfile.TemporaryDirectory() as tmp:
                bad_root = Path(tmp)
                res_missing = gqg.validate_skill(bad_root, strict=True)
                self.assertFalse(res_missing["valid"])

                (bad_root / "SKILL.md").write_text("no frontmatter", encoding="utf-8")
                self.assertFalse(gqg.validate_skill(bad_root)["valid"])

                (bad_root / "SKILL.md").write_text("---\nname: BAD_NAME\n", encoding="utf-8")
                self.assertFalse(gqg.validate_skill(bad_root)["valid"])
        finally:
            if orig_yaml is not None:
                sys.modules["yaml"] = orig_yaml
            else:
                sys.modules.pop("yaml", None)

        # Drift checks inside cloned skill root
        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp) / "skill_clone"
            shutil.copytree(REPO_ROOT, clone, ignore=shutil.ignore_patterns(".git", "__pycache__", "dist", ".venv"))
            (clone / "SKILL.md").write_text(
                "---\nname: BadName\ndescription: " + ("x" * 1025) + "\ncompatibility: " + ("y" * 501) + "\nmetadata:\n  version: 0.0.1\n---\n"
                "GitHub Quality Governance (GQG) v0.0.1\n",
                encoding="utf-8",
            )
            (clone / "README.md").write_text("**Version:** `0.0.1`\n[Broken](does/not/exist.md)\n", encoding="utf-8")
            (clone / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
            (clone / "compatibility" / "registry.json").write_text("{bad json", encoding="utf-8")
            (clone / "integrations" / "mcp" / "gqg_mcp_manifest.json").write_text("{bad json", encoding="utf-8")
            (clone / "quality-gates" / "gates.json").write_text('{"gates": []}', encoding="utf-8")
            res = gqg.validate_skill(clone, strict=True)
            self.assertFalse(res["valid"])
            self.assertGreaterEqual(len(res["errors"]), 7)

    def test_build_dist_verify_rejects_all_corruption_variants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp) / "gqg_dist"
            shutil.copytree(REPO_ROOT, clone, ignore=shutil.ignore_patterns(".git", "__pycache__", "dist", ".venv"))
            # Missing dist -> fails
            self.assertFalse(gqg.build_dist(clone, verify=True)["ok"])
            built = gqg.build_dist(clone, verify=False)
            self.assertTrue(built["ok"])

            ver = gqg.get_gqg_version(clone)
            zname = f"github-quality-governance-{ver}.zip"
            sums = clone / "dist" / "SHA256SUMS"
            man = clone / "dist" / "manifest.json"
            zpath = clone / "dist" / zname

            # 1. Malformed + traversal + duplicate + mismatched SHA256SUMS
            sums.write_text(
                "not_a_hash bad.zip\n"
                + ("0" * 64) + " ../escape.zip\n"
                + ("0" * 64) + " missing.zip\n"
                + ("0" * 64) + f" {zname}\n"
                + ("0" * 64) + f" {zname}\n",
                encoding="utf-8",
            )
            res1 = gqg.build_dist(clone, verify=True)
            self.assertFalse(res1["ok"])
            self.assertGreaterEqual(len(res1["errors"]), 4)

            # 2. Invalid / mismatched manifest.json
            man.write_text('{"name":"wrong","version":"0.0.0","archive":"bad.zip","file_count":1,"files":[{"path":"x"}]}', encoding="utf-8")
            res2 = gqg.build_dist(clone, verify=True)
            self.assertFalse(res2["ok"])

            # 3. Duplicate / unexpected / modified manifest entries
            gqg.build_dist(clone, verify=False)
            mdata = json.loads(man.read_text(encoding="utf-8"))
            mdata["files"][0]["sha256"] = "f" * 64
            man.write_text(json.dumps(mdata), encoding="utf-8")
            self.assertFalse(gqg.build_dist(clone, verify=True)["ok"])

            # 4. Extra/missing/unsafe entries in ZIP
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("../../bad.txt", "x")
                zf.writestr("github-quality-governance/VERSION", "wrong\n")
            self.assertFalse(gqg.build_dist(clone, verify=True)["ok"])

    def test_docs_graph_css_assets_base_href_lang_a11y_and_arabic_readme_gen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "LICENSE").write_text("Apache License 2.0\n", encoding="utf-8")
            (root / "package.json").write_text(
                '{"name":"web-app","version":"1.2.3","scripts":{"start":"vite","test":"node --test"}}\n',
                encoding="utf-8",
            )
            (root / ".gqg.json").write_text(
                json.dumps({
                    "docs": {
                        "languages": ["en", "ar"],
                        "primary_language": "en",
                        "base_url": "/subpath/",
                        "facts": {"formats": ["GeoJSON"], "features": ["Fast Export"], "required_terms": ["web-app"]},
                    }
                }),
                encoding="utf-8",
            )
            # Root index is app; docs/index.html is also app -> fallback to docs/guide/index.html
            (root / "index.html").write_text('<div id="root"></div>\n', encoding="utf-8")
            (root / "docs" / "guide").mkdir(parents=True)
            (root / "docs" / "index.html").write_text('<div id="app"></div>\n', encoding="utf-8")
            (root / "docs" / "guide" / "styles.css").write_text(
                "@import 'Missing.css';\nbody { background: url(images/bg.png); }\n",
                encoding="utf-8",
            )
            (root / "docs" / "guide" / "index.html").write_text(
                '<!DOCTYPE html><html dir="ltr"><head><title>App Docs</title>'
                '<link rel="stylesheet" href="styles.css"></head>'
                '<body><a href="#missing-sec">Jump</a><img src="pic.png">'
                '<video poster="poster.jpg"></video><img srcset="hi.png 2x" alt="hi">'
                '<a href="/subpath/guide/index.html">Self</a></body></html>\n',
                encoding="utf-8",
            )

            # Verify detects missing README, missing CSS @import/url, missing img/poster/srcset, missing html lang, broken same-page fragment
            ver = gqg_docs.verify_docs(root)
            self.assertFalse(ver["ok"])
            self.assertEqual(ver["landing_page"], "docs/guide/index.html")
            self.assertGreaterEqual(ver["broken_fragments_count"], 1)
            self.assertGreaterEqual(ver["missing_assets_count"], 4)
            self.assertTrue(any(w["issue"] == "missing_img_alt" for w in ver["graph"]["a11y_warnings"]))

            rejected = gqg_docs.sync_docs(root)
            self.assertFalse(rejected["changed"])
            self.assertFalse((root / "README.md").exists())

            guide = root / "docs" / "guide"
            (guide / "images").mkdir()
            for rel in ("Missing.css", "images/bg.png", "pic.png", "poster.jpg", "hi.png"):
                (guide / rel).touch()
            page = guide / "index.html"
            page.write_text(page.read_text(encoding="utf-8").replace('<html dir=', '<html lang="en" dir=')
                            .replace('<body>', '<body id="missing-sec">').replace('src="pic.png"', 'alt="Example" src="pic.png"'), encoding="utf-8")
            arabic = root / "docs" / "ar"
            arabic.mkdir()
            (arabic / "index.html").write_text('<html lang="ar" dir="rtl"><title>AR</title></html>', encoding="utf-8")
            # Sync creates both README files once their candidate site verifies.
            sync_res = gqg_docs.sync_docs(root)
            self.assertTrue(sync_res["verification"]["ok"], sync_res["verification"]["errors"])
            self.assertTrue((root / "README.md").is_file())
            self.assertTrue((root / "README.ar.md").is_file())
            self.assertIn("GeoJSON", (root / "README.ar.md").read_text(encoding="utf-8"))
            self.assertIn("Fast Export", (root / "README.ar.md").read_text(encoding="utf-8"))

            # preview_docs without verify_routes returns bound port
            prev_idle = gqg_docs.preview_docs(root, verify_routes=False)
            self.assertTrue(prev_idle["ok"])
            self.assertIn("127.0.0.1", prev_idle["url"])

    def test_github_g10_g11_and_fetch_branches(self) -> None:
        self.assertEqual(gqg_github.parse_github_remote("https://user:tok@github.com/org/repo.git"), ("org", "repo"))
        self.assertEqual(gqg_github.parse_github_remote("git@github.com:org/repo.git"), ("org", "repo"))
        self.assertIsNone(gqg_github.parse_github_remote("https://gitlab.com/org/repo.git"))

        # G10 pending, fail, and missing required workflow
        p_res = gqg_github.evaluate_g10_remote_ci("abc", [{"head_sha": "abc", "status": "in_progress", "name": "CI"}])
        self.assertEqual(p_res["status"], "PENDING VERIFICATION")
        f_res = gqg_github.evaluate_g10_remote_ci("abc", [{"head_sha": "abc", "status": "completed", "conclusion": "failure", "name": "CI"}])
        self.assertEqual(f_res["status"], "FAIL")
        m_res = gqg_github.evaluate_g10_remote_ci(
            "abc",
            [{"head_sha": "abc", "status": "completed", "conclusion": "success", "name": "Lint"}],
            required_workflows=["CI"],
        )
        self.assertEqual(m_res["status"], "PENDING VERIFICATION")

        # G11 checks
        g11_bad = gqg_github.evaluate_g11_release(REPO_ROOT, "v0.0.0", "FAIL", "PENDING VERIFICATION", dist_ok=False, authorized=False)
        self.assertEqual(g11_bad["status"], "FAIL")
        ver = gqg.get_gqg_version(REPO_ROOT)
        g11_unauth = gqg_github.evaluate_g11_release(REPO_ROOT, f"v{ver}", "PASS", "PASS", dist_ok=True, authorized=False)
        self.assertEqual(g11_unauth["status"], "BLOCKED")
        g11_ok = gqg_github.evaluate_g11_release(REPO_ROOT, f"v{ver}", "PASS", "PASS", dist_ok=True, authorized=True)
        self.assertEqual(g11_ok["status"], "PASS")

        # fetch_github_json gh_cli + REST branches via mock
        with mock.patch("shutil.which", return_value="gh"), mock.patch(
            "subprocess.run",
            return_value=subprocess.CompletedProcess(["gh"], 0, stdout='{"workflow_runs":[]}', stderr=""),
        ):
            r_gh = gqg_github.fetch_github_json("repos/a/b/actions/runs")
            self.assertTrue(r_gh["ok"])
            self.assertEqual(r_gh["source"], "gh_cli")

        with mock.patch("shutil.which", return_value="gh"), mock.patch(
            "subprocess.run",
            return_value=subprocess.CompletedProcess(["gh"], 1, stdout="", stderr="401 not logged in"),
        ):
            r_401 = gqg_github.fetch_github_json("repos/a/b/actions/runs")
            self.assertFalse(r_401["ok"])
            self.assertEqual(r_401["error_kind"], "permission_or_auth")

        with mock.patch("shutil.which", return_value=None):
            def _raise_404(*a, **kw):
                raise urllib.error.HTTPError("https://api.github.com/x", 404, "Not Found", {}, None)

            r_404 = gqg_github.fetch_github_json("repos/a/b", opener=_raise_404)
            self.assertEqual(r_404["http_status"], 404)

    def test_profiles_parsers_dependencies_and_build_branches(self) -> None:
        go_parsed = gqg_profiles.parse_test_output("--- PASS: TestA\n--- FAIL: TestB\n--- SKIP: TestC\nFAIL\n", 1, runner="go")
        self.assertEqual(go_parsed, {"total": 3, "passed": 1, "failed": 1, "skipped": 1})

        dn_parsed = gqg_profiles.parse_test_output("Total tests: 5\n     Passed: 3\n     Failed: 1\n Skipped: 1\n", 1, runner="dotnet")
        self.assertEqual(dn_parsed, {"total": 5, "passed": 3, "failed": 1, "skipped": 1})

        py_parsed = gqg_profiles.parse_test_output("2 passed, 1 failed, 1 skipped in 0.1s", 1, runner="pytest")
        self.assertEqual(py_parsed, {"total": 4, "passed": 2, "failed": 1, "skipped": 1})

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "requirements.txt").write_text("requests==2.32.0\n", encoding="utf-8")
            (root / "Cargo.lock").write_text("[[package]]\nname='x'\n", encoding="utf-8")
            manifests = gqg_profiles.detect_dependency_manifests(root, is_self=False)
            self.assertEqual(manifests, ["Cargo.lock", "requirements.txt"])
            with mock.patch("shutil.which", return_value=None):
                dep_res = gqg_profiles.audit_dependencies(root, manifests, is_self=False)
                self.assertEqual(dep_res["status"], "BLOCKED")

            # Node --check valid and broken JS
            if shutil.which("node"):
                (root / "package.json").write_text('{"name":"js-check"}\n', encoding="utf-8")
                (root / "good.js").write_text("const x = 1;\n", encoding="utf-8")
                st_ok, _, _ = gqg_profiles.evaluate_build_gate(root, ["javascript"], False, True, "PASS", [])
                self.assertEqual(st_ok, "PASS")
                (root / "bad.js").write_text("const x = (;\n", encoding="utf-8")
                st_bad, _, _ = gqg_profiles.evaluate_build_gate(root, ["javascript"], False, True, "PASS", [])
                self.assertEqual(st_bad, "FAIL")

    def test_quality_check_runner_pass_and_fail_branches(self) -> None:
        qc_ns = runpy.run_path(str(REPO_ROOT / "scripts" / "quality-check.py"))
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess(["x"], 0)):
            self.assertTrue(qc_ns["run_step"]("ok step", ["echo", "hi"]))
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess(["x"], 1)):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse(qc_ns["run_step"]("fail step", ["false"]))


if __name__ == "__main__":
    unittest.main()
