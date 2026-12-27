import contextlib
import io
import json
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import gqg  # noqa: E402
import gqg_docs  # noqa: E402
import gqg_profiles  # noqa: E402


class TestCoverageDeep(unittest.TestCase):
    def test_gqg_main_preflight_and_github_check_branches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-b", "main"], cwd=str(root), capture_output=True, check=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=str(root), check=True)
            subprocess.run(["git", "config", "user.name", "T"], cwd=str(root), check=True)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>D</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )
            (root / "tests").mkdir()
            (root / "tests" / "test_ok.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), capture_output=True, check=True)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_pre = gqg.main(["preflight", "--repo", str(root), "--commit", "HEAD"])
            self.assertEqual(rc_pre, 0)

            buf_bad = io.StringIO()
            with contextlib.redirect_stdout(buf_bad):
                rc_bad = gqg.main(["preflight", "--repo", str(root), "--commit", "nonexistent_ref"])
            self.assertEqual(rc_bad, 1)

            # Remote GitHub check mocked (PASS and BLOCKED)
            subprocess.run(["git", "remote", "add", "origin", "https://github.com/org/repo.git"], cwd=str(root), check=True)
            sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(root), capture_output=True, text=True, check=True).stdout.strip()
            with mock.patch("gqg_github.fetch_github_json", return_value={"ok": True, "data": {"workflow_runs": [{"head_sha": sha, "status": "completed", "conclusion": "success", "name": "CI"}]}}):
                buf_gh = io.StringIO()
                with contextlib.redirect_stdout(buf_gh):
                    rc_gh = gqg.main(["github-check", "--repo", str(root)])
                self.assertEqual(rc_gh, 0)

            with mock.patch("gqg_github.fetch_github_json", return_value={"ok": False, "error_kind": "network_offline"}):
                buf_gh2 = io.StringIO()
                with contextlib.redirect_stdout(buf_gh2):
                    rc_gh2 = gqg.main(["github-check", "--repo", str(root)])
                self.assertEqual(rc_gh2, 1)

            # Invalid JSON file triggers G03 FAIL
            (root / "broken.json").write_text("{bad json", encoding="utf-8")
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertEqual(next(g for g in rep["gates"] if g["id"] == "G03")["status"], "FAIL")

    def test_run_cmd_not_found_and_timeout_and_stdlib_workflow_checks(self) -> None:
        rc127, _, _ = gqg.run_cmd(["definitely_missing_binary_xyz_123"], REPO_ROOT)
        self.assertEqual(rc127, 127)
        with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("x", 1)):
            rc124, _, _ = gqg.run_cmd(["python"], REPO_ROOT, timeout=1)
            self.assertEqual(rc124, 124)

        orig_yaml = sys.modules.get("yaml")
        sys.modules["yaml"] = None  # type: ignore[assignment]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                wf = root / ".github" / "workflows"
                wf.mkdir(parents=True)
                (wf / "empty.yml").write_text("   \n", encoding="utf-8")
                (wf / "missing_fields.yml").write_text("name: X\njobs:\n  build:\n    steps:\n      - run: |\n          echo hi\n", encoding="utf-8")
                audit = gqg.audit_github_workflows(root)
                rules = {f["rule"] for f in audit["findings"]}
                self.assertIn("yaml-parse-error:empty-file", rules)
                self.assertIn("missing-on-trigger", rules)
                self.assertIn("missing-top-level-permissions", rules)
                self.assertIn("missing-concurrency", rules)
        finally:
            if orig_yaml is not None:
                sys.modules["yaml"] = orig_yaml
            else:
                sys.modules.pop("yaml", None)

    def test_profiles_mocked_runners_and_dependencies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "requirements.txt").write_text("flask==3.0.0\n", encoding="utf-8")
            tools = {"pip-audit": "pip-audit"}
            packages = {"dependencies": [{"name": "flask", "version": "3.0.0", "vulns": []}]}
            with mock.patch("shutil.which", side_effect=tools.get):
                with mock.patch("gqg_profiles._run_tool", return_value=(0, json.dumps(packages), "")):
                    self.assertEqual(gqg_profiles.audit_dependencies(root, ["requirements.txt"], False)["status"], "PASS")
                packages["dependencies"][0]["vulns"] = [{"id": "TEST-ADVISORY"}]
                with mock.patch("gqg_profiles._run_tool", return_value=(1, json.dumps(packages), "")):
                    self.assertEqual(gqg_profiles.audit_dependencies(root, ["requirements.txt"], False)["status"], "FAIL")
                with mock.patch("gqg_profiles._run_tool", return_value=(0, "", "")):
                    self.assertEqual(gqg_profiles.audit_dependencies(root, ["requirements.txt"], False)["status"], "BLOCKED")

            (root / "package.json").write_text('{"name":"n","dependencies":{"a":"1.0"},"scripts":{"build":"vite","test":"node --test"}}', encoding="utf-8")
            with mock.patch("shutil.which", return_value="npm"):
                self.assertEqual(gqg_profiles.audit_dependencies(root, ["package.json"], False)["status"], "BLOCKED")
                with mock.patch("gqg_profiles._run_tool", return_value=(0, "ok", "")):
                    st, _, _ = gqg_profiles.evaluate_build_gate(root, ["nodejs"], False, True, "PASS", [])
                    self.assertEqual(st, "PASS")
            with mock.patch("shutil.which", return_value=None):
                self.assertEqual(gqg_profiles.audit_dependencies(root, ["package.json"], False)["status"], "BLOCKED")
                st_b, _, _ = gqg_profiles.evaluate_build_gate(root, ["nodejs"], False, True, "PASS", [])
                self.assertEqual(st_b, "BLOCKED")

            # Mocked Maven, Gradle, Swift, Dart, Flutter, MkDocs, Hugo, Jekyll builds
            for fname, prof, tool in [
                ("pom.xml", ["java"], "mvn"),
                ("build.gradle", ["kotlin"], "gradle"),
                ("Package.swift", ["swift"], "swift"),
                ("pubspec.yaml", ["dart"], "dart"),
                ("pubspec.yaml", ["flutter"], "flutter"),
                ("mkdocs.yml", ["documentation"], "mkdocs"),
                ("hugo.toml", ["documentation"], "hugo"),
                ("_config.yml", ["documentation"], "jekyll"),
            ]:
                sub = root / f"sub_{tool}"
                sub.mkdir()
                (sub / fname).write_text("x: 1\n", encoding="utf-8")
                with mock.patch("shutil.which", side_effect=lambda x, t=tool: t if x == t else None):
                    with mock.patch("gqg_profiles._run_tool", return_value=(0, "", "")):
                        st_ok, _, _ = gqg_profiles.evaluate_build_gate(sub, prof, False, True, "PASS", [])
                        self.assertEqual(st_ok, "PASS")

            # Mocked G04 test gate runners (cargo, go, dotnet, npm)
            for mod_name, files, tool_name, fake_out in [
                ("m_cargo", {"Cargo.toml": "[package]\nname='x'\n"}, "cargo", "test result: ok. 2 passed; 0 failed; 0 ignored"),
                ("m_go", {"go.mod": "module m\n"}, "go", "--- PASS: TestOne\n--- PASS: TestTwo\nPASS\n"),
                ("m_dotnet", {"App.csproj": '<Project><ItemGroup><PackageReference Include="Microsoft.NET.Test.Sdk"/></ItemGroup></Project>'}, "dotnet", "Total tests: 2\nPassed: 2\nFailed: 0\nSkipped: 0\n"),
                ("m_npm", {"package.json": '{"name":"a","scripts":{"test":"jest"}}'}, "npm", "# tests 2\n# pass 2\n# fail 0\n# skipped 0\n"),
            ]:
                mdir = root / mod_name
                mdir.mkdir()
                for fn, fc in files.items():
                    (mdir / fn).write_text(fc, encoding="utf-8")
                with mock.patch("shutil.which", side_effect=lambda x, t=tool_name: t if x == t else None):
                    with mock.patch("gqg_profiles._run_tool", return_value=(0, fake_out, "")):
                        tg = gqg_profiles.evaluate_test_gate(mdir, ["generic"], False, [])
                        self.assertEqual(tg["status"], "PASS")
                        self.assertEqual(tg["passed"], 2)

            # GIS import qgis missing
            (root / "gis_qgis.py").write_text("import qgis\n", encoding="utf-8")
            self.assertIn("PyQGIS", gqg_profiles.check_gis_runtime_requirements(root, ["gis"], []) or "")

            # Mocked G04 test gate missing tools + skipped + timeout
            rc127, _, _ = gqg_profiles._run_tool(["missing_bin_xyz_789"], root)
            self.assertEqual(rc127, 127)
            with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("x", 1)):
                rc124, _, _ = gqg_profiles._run_tool(["python"], root, timeout=1)
                self.assertEqual(rc124, 124)

            # Dockerfile missing hadolint/docker -> BLOCKED
            df_dir = root / "infra_df"
            df_dir.mkdir()
            (df_dir / "Dockerfile").write_text("FROM alpine:3.20\n", encoding="utf-8")
            with mock.patch("shutil.which", return_value=None):
                st_df, _, _ = gqg_profiles.evaluate_build_gate(df_dir, ["infrastructure"], False, True, "PASS", [])
                self.assertEqual(st_df, "BLOCKED")

            # Plugin manifest valid & invalid
            pl_dir = root / "plug"
            pl_dir.mkdir()
            (pl_dir / "plugin.json").write_text('{"name":"p"}\n', encoding="utf-8")
            self.assertEqual(gqg_profiles.evaluate_test_gate(pl_dir, ["multi-platform-plugin"], False, [])["status"], "PASS")
            (pl_dir / "plugin.json").write_text("{bad", encoding="utf-8")
            self.assertEqual(gqg_profiles.evaluate_test_gate(pl_dir, ["multi-platform-plugin"], False, [])["status"], "FAIL")

            # Missing cargo/go/dotnet test gate blockers
            for dname, fdict in [("no_cargo", {"Cargo.toml": "[package]\nname='x'\n"}), ("no_go", {"go.mod": "module m\n"}), ("no_dn", {"A.csproj": "<Project/>"})]:
                nd = root / dname
                nd.mkdir()
                for fn, fc in fdict.items():
                    (nd / fn).write_text(fc, encoding="utf-8")
                with mock.patch("shutil.which", return_value=None):
                    self.assertEqual(gqg_profiles.evaluate_test_gate(nd, ["generic"], False, [])["status"], "BLOCKED")

            # Node/Cargo/Go/Dotnet failure parsing branches
            self.assertEqual(gqg_profiles.parse_test_output("test result: FAILED. 1 passed; 0 failed; 0 ignored", 1, "cargo")["failed"], 1)
            self.assertEqual(gqg_profiles.parse_test_output("# tests 2\n# pass 1\n# fail 0\n# skipped 0\n", 1, "node")["failed"], 1)
            self.assertEqual(gqg_profiles.parse_test_output("--- PASS: A\nFAIL\n", 1, "go")["failed"], 1)
            self.assertEqual(gqg_profiles.parse_test_output("Total tests: 1\nPassed: 1\nFailed: 0\nSkipped: 0\n", 1, "dotnet")["failed"], 1)

            # Partial skipped unittest -> WARNING
            warning_project = root / "warnings"
            (warning_project / "tests").mkdir(parents=True)
            (warning_project / "tests" / "test_warn.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n"
                "    def test_a(self): self.assertTrue(True)\n"
                "    @unittest.skip('later')\n    def test_b(self): pass\n",
                encoding="utf-8",
            )
            res_w = gqg_profiles.evaluate_test_gate(warning_project, ["python"], False, [])
            self.assertEqual(res_w["status"], "WARNING")

    def test_docs_deep_edge_cases_and_atomic_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.rst").write_text("Demo\n====\n", encoding="utf-8")
            (root / "LICENSE").write_text("Custom License\n", encoding="utf-8")
            (root / "Cargo.toml").write_text('[package]\nname="r-tool"\nversion="1.0.0"\n', encoding="utf-8")
            (root / ".gqg.json").write_text(
                json.dumps({
                    "docs": {
                        "languages": ["en", "ar"],
                        "primary_language": "en",
                        "archive_globs": ["docs/old/**"],
                        "facts": {"required_terms": ["r-tool"]},
                    }
                }),
                encoding="utf-8",
            )
            (root / "docs" / "old").mkdir(parents=True)
            (root / "docs" / "ar").mkdir(parents=True)
            (root / "docs" / "old" / "legacy.html").write_text("<html></html>", encoding="utf-8")
            # App entrypoint marked explicitly as docs should NOT be treated as app
            (root / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr" data-gqg-role="docs"><head><title>D</title></head><body>'
                '<div id="app"></div></body></html>\n',
                encoding="utf-8",
            )
            self.assertFalse(gqg_docs.is_app_entrypoint(root / "index.html"))

            # Bilingual attribute version drift + RTL pre missing dir="ltr" + base href + anchor name + data-src
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="ar" dir="rtl"><head><base href="./"><title>Docs</title></head>'
                '<body><span data-ar="V0.9.0" data-en="V1.0.0">V1.0.0</span>'
                '<span data-gqg-fact="project.version">0.8.0</span>'
                '<a name="sec1"></a><a href="#sec1">Ok</a>'
                '<pre><code>r-tool</code></pre>'
                '<img data-src="missing.png" alt="x">'
                '<a href="ar/index.html">AR</a></body></html>\n',
                encoding="utf-8",
            )
            (root / "docs" / "ar" / "index.html").write_text(
                '<!DOCTYPE html><html lang="ar" dir="ltr"><head><title>AR</title></head>'
                '<body><span data-gqg-fact="project.version">0.5.0</span></body></html>\n',
                encoding="utf-8",
            )
            ver = gqg_docs.verify_docs(root)
            self.assertFalse(ver["ok"])
            kinds = {sd["kind"] for sd in ver["graph"]["semantic_drifts"]}
            self.assertIn("bilingual_attribute_version_drift", kinds)
            self.assertIn("wrong_text_direction", kinds)
            self.assertIn("fact_mismatch", kinds)
            self.assertTrue(any(w["issue"] == "rtl_code_block_missing_ltr" for w in ver["graph"]["a11y_warnings"]))

            # Broken resources and wrong directions reject the entire candidate before any write.
            invalid_index = (root / "docs" / "index.html").read_bytes()
            rejected = gqg_docs.sync_docs(root)
            self.assertFalse(rejected["changed"])
            self.assertIn("Candidate documentation failed verification", rejected["error"])
            self.assertEqual((root / "docs" / "index.html").read_bytes(), invalid_index)
            self.assertFalse((root / ".gqg" / "docs-registry.json").exists())

            (root / "docs" / "missing.png").write_bytes(b"test fixture")
            (root / "README.rst").write_text("r-tool\n======\n", encoding="utf-8")
            arabic = root / "docs" / "ar" / "index.html"
            arabic.write_text(arabic.read_text(encoding="utf-8").replace('dir="ltr"', 'dir="rtl"'), encoding="utf-8")
            sync_res = gqg_docs.sync_docs(root)
            self.assertTrue(sync_res["changed"], sync_res.get("verification", {}).get("errors"))
            self.assertIn("1.0.0", (root / "docs" / "index.html").read_text(encoding="utf-8"))

            # Atomic rollback on live write error (allow stage writes + backup restore, fail 2nd live write)
            (root / "VERSION").write_text("2.0.0\n", encoding="utf-8")
            orig_idx = (root / "docs" / "index.html").read_text(encoding="utf-8")
            orig_write = gqg_docs._replace_file
            live_calls = {"count": 0}

            def _fail_live_write(p: Path, text: bytes) -> None:
                if "gqg-docs-stage-" in str(p):
                    return orig_write(p, text)
                live_calls["count"] += 1
                if live_calls["count"] == 2:
                    raise OSError("disk full")
                return orig_write(p, text)

            with mock.patch("gqg_docs._replace_file", side_effect=_fail_live_write):
                rb_res = gqg_docs.sync_docs(root)
                self.assertFalse(rb_res["changed"])
                self.assertIn("Atomic write rolled back", rb_res["error"])
                self.assertEqual((root / "docs" / "index.html").read_text(encoding="utf-8"), orig_idx)

    def test_quality_check_main_pass_and_fail(self) -> None:
        qc_ns = runpy.run_path(str(REPO_ROOT / "scripts" / "quality-check.py"))
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess(["x"], 0)):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(qc_ns["main"](), 0)
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess(["x"], 1)):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(qc_ns["main"](), 1)

    def test_critical_decision_branches_self_verifier_and_dist(self) -> None:
        import gqg_self_verifier

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Missing VERSION -> rejected
            self.assertFalse(gqg_self_verifier.run_independent_self_check(root)["ok"])

            # Corrupt gates.json and profiles.json -> rejected
            shutil.copytree(REPO_ROOT, root / "clone", ignore=shutil.ignore_patterns(".git", "__pycache__", "dist", ".venv"))
            clone = root / "clone"
            (clone / "quality-gates" / "gates.json").write_text('{"gates":[],"statuses":[]}', encoding="utf-8")
            (clone / "profiles" / "profiles.json").write_text('{"profiles":[]}', encoding="utf-8")
            res_bad = gqg_self_verifier.run_independent_self_check(clone)
            self.assertFalse(res_bad["ok"])
            self.assertGreaterEqual(len(res_bad["errors"]), 2)

            # build_dist unexpected and duplicate manifest path + g09 WARNING branch
            shutil.rmtree(clone)
            shutil.copytree(REPO_ROOT, clone, ignore=shutil.ignore_patterns(".git", "__pycache__", "dist", ".venv"))
            gqg.build_dist(clone, verify=False)
            man_p = clone / "dist" / "manifest.json"
            man = json.loads(man_p.read_text(encoding="utf-8"))
            man["files"][0]["path"] = "github-quality-governance/FAKE_EXTRA.txt"
            man_p.write_text(json.dumps(man), encoding="utf-8")
            self.assertFalse(gqg.build_dist(clone, verify=True)["ok"])

            man["files"][0]["path"] = man["files"][1]["path"]
            man_p.write_text(json.dumps(man), encoding="utf-8")
            self.assertFalse(gqg.build_dist(clone, verify=True)["ok"])

            # G09 WARNING branch when G04 has WARNING (partial skipped test)
            wrepo = root / "warn_repo"
            wrepo.mkdir()
            (wrepo / "README.md").write_text("# Warn\n", encoding="utf-8")
            (wrepo / "docs").mkdir()
            (wrepo / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>W</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )
            (wrepo / "tests").mkdir()
            (wrepo / "tests" / "test_w.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n"
                "    def test_a(self): self.assertTrue(True)\n"
                "    @unittest.skip('later')\n    def test_b(self): pass\n",
                encoding="utf-8",
            )
            rep_w = gqg.evaluate_gates(wrepo, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertEqual(next(g for g in rep_w["gates"] if g["id"] == "G09")["status"], "WARNING")
            self.assertEqual(rep_w["readiness_status"], "PARTIALLY VERIFIED")


if __name__ == "__main__":
    unittest.main()
