import json
import os
import shutil
import tempfile
import unittest
from unittest import mock
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import gqg  # noqa: E402
import gqg_profiles  # noqa: E402


def _add_minimal_docs(root: Path) -> None:
    (root / "README.md").write_text("# Profile Demo\n", encoding="utf-8")
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs" / "index.html").write_text(
        '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Demo</title></head><body>OK</body></html>\n',
        encoding="utf-8",
    )


class TestAll35Profiles(unittest.TestCase):
    def test_native_build_dispatch_reports_success_failure_and_unavailable_tool(self) -> None:
        cases = [
            ("CMakeLists.txt", "c", "cmake", "project(example)\n"),
            ("Makefile", "cpp", "make", "all:\n\t@echo build\n"),
            ("tsconfig.json", "typescript", "tsc", "{}"),
            ("composer.json", "php", "composer", "{}"),
            ("Gemfile", "ruby", "bundle", "source 'https://rubygems.org'\n"),
            ("DESCRIPTION", "r", "R", "Package: example\n"),
            ("Project.toml", "julia", "julia", "name = 'Example'\n"),
            ("Cargo.toml", "rust", "cargo", "[package]\nname = 'example'\n"),
            ("Example.csproj", "dotnet", "dotnet", "<Project/>"),
            ("pom.xml", "java", "mvn", "<project/>"),
            ("build.gradle.kts", "kotlin", "gradle", ""),
            ("Example.java", "java", "javac", "public class Example {}\n"),
            ("Package.swift", "swift", "swift", "// swift-tools-version: 6.0\n"),
            ("pubspec.yaml", "dart", "dart", "name: example\n"),
            ("pubspec.yaml", "flutter", "flutter", "dependencies:\n  flutter:\n    sdk: flutter\n"),
            ("hugo.toml", "documentation", "hugo", "title = 'Example'\n"),
            ("_config.yml", "documentation", "jekyll", "title: Example\n"),
        ]
        for manifest, profile, tool, contents in cases:
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / manifest).write_text(contents, encoding="utf-8")
                with mock.patch.object(gqg_profiles.shutil, "which", return_value=None):
                    unavailable = gqg_profiles.evaluate_build_gate(root, [profile], False, True, "PASS", [])
                self.assertEqual(unavailable[0], "BLOCKED")
                for exit_code, status in [(0, "PASS"), (1, "FAIL")]:
                    with mock.patch.object(gqg_profiles.shutil, "which", return_value=tool):
                        with mock.patch.object(gqg_profiles, "_run_tool", return_value=(exit_code, "", "native exit")) as runner:
                            report = gqg_profiles.evaluate_build_gate(root, [profile], False, True, "PASS", [])
                        self.assertEqual(runner.call_args.args[0][0], tool)
                    self.assertEqual(report[0], status)
                    self.assertEqual(report[2][0]["exit_code"], exit_code)

    def test_nested_and_colocated_build_targets_cannot_mask_a_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "product" / "analysis" / "worker"
            module.mkdir(parents=True)
            (root / "Cargo.toml").touch()
            (root / "go.mod").touch()
            (module / "tsconfig.json").write_text("{}", encoding="utf-8")
            (module / "package.json").write_text('{"scripts":{"build":"tsc"}}', encoding="utf-8")
            def build(command, cwd, **_kwargs):
                if cwd == module:
                    return 1, "", "fixture build error"
                return 0, "", ""

            with mock.patch.object(gqg_profiles.shutil, "which", side_effect=lambda cmd: cmd):
                with mock.patch.object(gqg_profiles, "_run_tool", side_effect=build):
                    status, _, evidence = gqg_profiles.evaluate_build_gate(root, ["rust", "go", "typescript"], False, True, "PASS", [])
            self.assertEqual(status, "FAIL")
            self.assertEqual({row["family"] for row in evidence}, {"rust", "go", "node"})
            self.assertEqual([row["module"] for row in evidence if row["exit_code"]], ["product/analysis/worker"])

    def test_all_35_profile_ids_have_tool_probes_and_detection_fixtures(self) -> None:
        profiles_cfg = gqg.read_json(REPO_ROOT / "profiles" / "profiles.json")
        all_ids = [p["id"] for p in profiles_cfg["profiles"]]
        self.assertGreaterEqual(len(all_ids), 35)
        for pid in all_ids:
            self.assertIn(pid, gqg_profiles.PROFILE_TOOL_PROBES, f"Missing probe entry for {pid}")
        probes = gqg_profiles.probe_profile_tools(all_ids)
        self.assertEqual(set(probes.keys()), set(all_ids))

    def test_real_nodejs_pass_and_fail(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not available")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _add_minimal_docs(root)
            (root / "package.json").write_text('{"name":"node-demo","version":"1.0.0"}\n', encoding="utf-8")
            (root / "app.test.mjs").write_text(
                "import test from 'node:test';\n"
                "import assert from 'node:assert/strict';\n"
                "test('adds', () => assert.equal(1 + 1, 2));\n",
                encoding="utf-8",
            )
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            g04 = next(g for g in rep["gates"] if g["id"] == "G04")
            g06 = next(g for g in rep["gates"] if g["id"] == "G06")
            self.assertEqual(g04["status"], "PASS")
            self.assertEqual(g06["status"], "PASS")

            # Failing JS test must fail G04
            (root / "app.test.mjs").write_text(
                "import test from 'node:test';\n"
                "import assert from 'node:assert/strict';\n"
                "test('fails', () => assert.equal(1, 2));\n",
                encoding="utf-8",
            )
            rep_fail = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertEqual(next(g for g in rep_fail["gates"] if g["id"] == "G04")["status"], "FAIL")

    def test_real_rust_cargo_build_and_test_pass_and_fail(self) -> None:
        if not shutil.which("cargo"):
            self.skipTest("cargo not available")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _add_minimal_docs(root)
            (root / "Cargo.toml").write_text('[package]\nname = "gqg_rust_demo"\nversion = "0.1.0"\nedition = "2021"\n', encoding="utf-8")
            (root / "src").mkdir()
            (root / "src" / "lib.rs").write_text(
                "pub fn add(a: i32, b: i32) -> i32 { a + b }\n"
                "#[cfg(test)]\nmod tests {\n    use super::*;\n    #[test]\n    fn it_works() { assert_eq!(add(2, 2), 4); }\n}\n",
                encoding="utf-8",
            )
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertIn("rust", rep["detected_profiles"])
            self.assertEqual(next(g for g in rep["gates"] if g["id"] == "G04")["status"], "PASS")
            self.assertEqual(next(g for g in rep["gates"] if g["id"] == "G06")["status"], "PASS")

            # Failing Rust test -> G04 FAIL
            (root / "src" / "lib.rs").write_text(
                "#[cfg(test)]\nmod tests {\n    #[test]\n    fn broken() { assert_eq!(1, 2); }\n}\n",
                encoding="utf-8",
            )
            rep_fail = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertEqual(next(g for g in rep_fail["gates"] if g["id"] == "G04")["status"], "FAIL")

    def test_real_java_javac_pass_and_fail(self) -> None:
        if not shutil.which("javac"):
            self.skipTest("javac not available")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _add_minimal_docs(root)
            (root / "build").mkdir()
            (root / "Hello.java").write_text("public class Hello { public static int one() { return 1; } }\n", encoding="utf-8")
            (root / "Helper.java").write_text("public class Helper {}\n", encoding="utf-8")
            st, _, _ = gqg_profiles.evaluate_build_gate(root, ["java"], is_self=False, run_builds=True, g03_status="PASS", ignore_dirs=["build"])
            self.assertEqual(st, "PASS")

            (root / "Hello.java").write_text("public class Hello { broken syntax }\n", encoding="utf-8")
            st_fail, _, _ = gqg_profiles.evaluate_build_gate(root, ["java"], is_self=False, run_builds=True, g03_status="PASS", ignore_dirs=["build"])
            self.assertEqual(st_fail, "FAIL")

    def test_real_dotnet_build_pass_and_missing_test_blocked(self) -> None:
        if not shutil.which("dotnet"):
            self.skipTest("dotnet not available")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _add_minimal_docs(root)
            (root / "Demo.csproj").write_text(
                '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup></Project>\n',
                encoding="utf-8",
            )
            (root / "Class1.cs").write_text("public class Class1 {}\n", encoding="utf-8")
            (root / "Class2.cs").write_text("public class Class2 {}\n", encoding="utf-8")
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertIn("csharp", rep["detected_profiles"])
            g06 = next(g for g in rep["gates"] if g["id"] == "G06")
            g04 = next(g for g in rep["gates"] if g["id"] == "G04")
            self.assertIn(g06["status"], {"PASS", "FAIL"})  # PASS when net8.0 SDK installed, FAIL if different SDK
            self.assertEqual(g04["status"], "BLOCKED")

    def test_browser_extension_ai_model_gis_and_pure_documentation_domains(self) -> None:
        # 1. Browser extension valid vs invalid
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _add_minimal_docs(root)
            (root / "manifest.json").write_text('{"manifest_version": 3, "name": "Ext", "version": "1.0"}\n', encoding="utf-8")
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertIn("browser-extension", rep["detected_profiles"])
            self.assertEqual(next(g for g in rep["gates"] if g["id"] == "G04")["status"], "PASS")

            (root / "manifest.json").write_text('{"manifest_version": 99}\n', encoding="utf-8")
            rep_bad = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertEqual(next(g for g in rep_bad["gates"] if g["id"] == "G04")["status"], "FAIL")

        # 2. GIS GeoJSON valid vs invalid
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _add_minimal_docs(root)
            (root / "layer.geojson").write_text('{"type": "FeatureCollection", "features": []}\n', encoding="utf-8")
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertIn("gis", rep["detected_profiles"])
            self.assertEqual(next(g for g in rep["gates"] if g["id"] == "G04")["status"], "PASS")

            (root / "layer.geojson").write_text('{"type": "BadType"}\n', encoding="utf-8")
            rep_bad = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertEqual(next(g for g in rep_bad["gates"] if g["id"] == "G04")["status"], "FAIL")

        # 3. AI Model
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _add_minimal_docs(root)
            (root / "Modelfile").write_text("FROM llama3\n", encoding="utf-8")
            (root / "config.json").write_text('{"arch": "llama"}\n', encoding="utf-8")
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertIn("ai-model", rep["detected_profiles"])
            self.assertEqual(next(g for g in rep["gates"] if g["id"] == "G04")["status"], "PASS")

        # 4. Pure documentation -> G04 NOT APPLICABLE
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _add_minimal_docs(root)
            (root / "a.md").write_text("# A\n", encoding="utf-8")
            (root / "b.md").write_text("# B\n", encoding="utf-8")
            (root / "c.md").write_text("# C\n", encoding="utf-8")
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            self.assertIn("documentation", rep["detected_profiles"])
            self.assertEqual(next(g for g in rep["gates"] if g["id"] == "G04")["status"], "NOT APPLICABLE")

    def test_missing_toolchain_profiles_report_blocked_never_pass(self) -> None:
        markers = [
            ("go", {"go.mod": "module example.com/a\n"}, "go"),
            ("swift", {"Package.swift": "// swift-tools-version:5.9\n"}, "swift"),
            ("dart", {"pubspec.yaml": "name: demo\n"}, "dart"),
            ("flutter", {"pubspec.yaml": "name: demo\nflutter:\n  sdk: flutter\n"}, "flutter"),
            ("php", {"composer.json": '{"name":"demo/php"}\n'}, "php"),
            ("ruby", {"Gemfile": "source 'https://rubygems.org'\n"}, "ruby"),
            ("r", {"DESCRIPTION": "Package: demo\n"}, "Rscript"),
            ("julia", {"Project.toml": 'name = "Demo"\n'}, "julia"),
            ("infrastructure", {"main.tf": "terraform {}\n"}, "terraform"),
            ("c", {"CMakeLists.txt": "cmake_minimum_required(VERSION 3.20)\n"}, "cmake"),
        ]
        for expected_prof, files, tool_bin in markers:
            if shutil.which(tool_bin):
                continue
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _add_minimal_docs(root)
                for fn, content in files.items():
                    (root / fn).write_text(content, encoding="utf-8")
                rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
                self.assertIn(expected_prof, rep["detected_profiles"])
                g04 = next(g for g in rep["gates"] if g["id"] == "G04")
                g06 = next(g for g in rep["gates"] if g["id"] == "G06")
                self.assertIn("BLOCKED", {g04["status"], g06["status"]}, f"{expected_prof} should block when {tool_bin} missing")

    def test_multilingual_monorepo_runs_multiple_stack_runners(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not available")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _add_minimal_docs(root)
            (root / "packages" / "py_svc" / "tests").mkdir(parents=True)
            (root / "packages" / "py_svc" / "pyproject.toml").write_text('[project]\nname="py_svc"\n', encoding="utf-8")
            (root / "packages" / "py_svc" / "tests" / "test_py.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_p(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            (root / "packages" / "js_svc").mkdir(parents=True)
            (root / "packages" / "js_svc" / "package.json").write_text('{"name":"js_svc"}\n', encoding="utf-8")
            (root / "packages" / "js_svc" / "svc.test.mjs").write_text(
                "import test from 'node:test'; import assert from 'node:assert/strict'; test('ok', () => assert.equal(1, 1));\n",
                encoding="utf-8",
            )
            rep = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            g04 = next(g for g in rep["gates"] if g["id"] == "G04")
            self.assertEqual(g04["status"], "PASS")
            runners = {m["runner"] for m in rep["module_results"]}
            self.assertEqual(runners, {"unittest", "node"})

    def test_remaining_detection_profiles_coverage(self) -> None:
        """Verify detection rules for remaining profiles (cpp, kotlin, desktop, mobile, scientific, data-pipeline, database, multi-platform-plugin)."""
        fixtures = [
            ("cpp", {"conanfile.txt": "[requires]\n", "a.cpp": "int main(){}", "b.hpp": ""}),
            ("kotlin", {"build.gradle.kts": "plugins {}\n", "A.kt": "fun a(){}", "B.kt": "fun b(){}"}),
            ("desktop", {"tauri.conf.json": "{}\n"}),
            ("mobile", {"AndroidManifest.xml": "<manifest/>\n"}),
            ("scientific-software", {"CITATION.cff": "cff-version: 1.2.0\n"}),
            ("data-pipeline", {"dbt_project.yml": "name: demo\n"}),
            ("database", {"alembic.ini": "[alembic]\n"}),
            ("multi-platform-plugin", {"plugin.json": '{"name":"demo-plugin","version":"1.0.0"}\n'}),
        ]
        for prof_id, files in fixtures:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for rel, content in files.items():
                    p = root / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(content, encoding="utf-8")
                disc = gqg.discover_project(root, REPO_ROOT)
                self.assertIn(prof_id, disc["detected_profiles"], f"Failed detecting {prof_id}")

    def test_native_cc_meson_standalone_infra_r_julia_and_database_sql(self) -> None:
        # 1. Database SQL syntax + idempotency in isolated sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _add_minimal_docs(root)
            (root / "alembic.ini").write_text("[alembic]\n", encoding="utf-8")
            (root / "001_init.sql").write_text("CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT);\n", encoding="utf-8")
            (root / "002_seed.sql").write_text("INSERT OR IGNORE INTO items (id, name) VALUES (1, 'ok');\n", encoding="utf-8")
            res_ok = gqg_profiles.evaluate_test_gate(root, ["database"], False, [])
            self.assertEqual(res_ok["status"], "PASS")
            self.assertEqual(res_ok["passed"], 2)

            # Non-idempotent or broken SQL must FAIL G04
            (root / "003_bad.sql").write_text("CREATE TABLE dup (id INT);\n", encoding="utf-8")
            res_fail = gqg_profiles.evaluate_test_gate(root, ["database"], False, [])
            self.assertEqual(res_fail["status"], "FAIL")

        # 2. Meson, standalone C/C++, and Infra (terraform, helm, hadolint, docker compose) PASS / FAIL / BLOCKED
        build_cases = [
            ("meson.build", "c", "meson", "project('demo', 'c')\n"),
            ("main.cpp", "cpp", "g++", "int main() { return 0; }\n"),
            ("main.tf", "infrastructure", "terraform", "terraform {}\n"),
            ("Chart.yaml", "infrastructure", "helm", "apiVersion: v2\nname: demo\n"),
            ("Dockerfile", "infrastructure", "hadolint", "FROM alpine:3.20\n"),
            ("compose.yaml", "infrastructure", "docker", "services: {}\n"),
        ]
        for fname, prof, tool, body in build_cases:
            with self.subTest(case=fname), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / fname).write_text(body, encoding="utf-8")
                with mock.patch.object(gqg_profiles.shutil, "which", return_value=None):
                    st_b, _, _ = gqg_profiles.evaluate_build_gate(root, [prof], False, True, "PASS", [])
                self.assertEqual(st_b, "BLOCKED")
                for rc, exp in [(0, "PASS"), (1, "FAIL")]:
                    with mock.patch.object(gqg_profiles.shutil, "which", side_effect=lambda x, t=tool: t if x == t else None):
                        with mock.patch.object(gqg_profiles, "_run_tool", return_value=(rc, "", "err")):
                            st, _, _ = gqg_profiles.evaluate_build_gate(root, [prof], False, True, "PASS", [])
                    self.assertEqual(st, exp)

        # 3. R, Julia, and Meson test runners + parsers
        test_cases = [
            ("DESCRIPTION", "r", "Rscript", "[ FAIL 0 | WARN 0 | SKIP 0 | PASS 3 ]", 3, 0),
            ("Project.toml", "julia", "julia", "Test Summary: | Pass\nDemo          |    4", 4, 0),
            ("meson.build", "c", "meson", "Ok:                 2\nExpected Fail:      0\nFail:               0\nUnexpected Pass:    0\nSkipped:            0", 2, 0),
        ]
        for fname, prof, tool, out_txt, exp_p, exp_f in test_cases:
            with self.subTest(test_runner=prof), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / fname).write_text("demo\n", encoding="utf-8")
                with mock.patch.object(gqg_profiles.shutil, "which", return_value=None):
                    blocked = gqg_profiles.evaluate_test_gate(root, [prof], False, [])
                self.assertEqual(blocked["status"], "BLOCKED")
                with mock.patch.object(gqg_profiles.shutil, "which", side_effect=lambda x, t=tool: t if x == t else None):
                    with mock.patch.object(gqg_profiles, "_run_tool", return_value=(0, out_txt, "")):
                        passed = gqg_profiles.evaluate_test_gate(root, [prof], False, [])
                self.assertEqual(passed["status"], "PASS")
                self.assertEqual(passed["passed"], exp_p)
                self.assertEqual(passed["failed"], exp_f)


if __name__ == "__main__":
    unittest.main()
