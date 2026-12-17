#!/usr/bin/env python3
"""Tests for GQG v1.3.0 conditional HTML docs policy, smart plugin/EXE release auditing, and GQG Light v1.3.0."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import gqg  # noqa: E402
import gqg_docs  # noqa: E402
import gqg_release  # noqa: E402


class TestConditionalHtmlDocsPolicy(unittest.TestCase):
    def test_if_present_skips_html_for_non_html_project_and_passes_g08(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "cli-tool"
            repo.mkdir()
            (repo / "VERSION").write_text("1.0.0\n", encoding="utf-8")
            (repo / "app.py").write_text("print('hi')\n", encoding="utf-8")

            sync_res = gqg_docs.sync_docs(repo, skill_root=ROOT, profiles=["python"])
            self.assertTrue(sync_res["verification"]["ok"], sync_res)
            self.assertTrue((repo / "README.md").is_file())
            self.assertFalse((repo / "docs" / "index.html").exists())
            self.assertEqual(sync_res["verification"]["html_docs_policy"], "if_present")
            self.assertEqual(sync_res["verification"]["html_docs_status"], "NOT APPLICABLE")
            self.assertIsNone(sync_res["verification"]["landing_page"])
            self.assertNotIn("docs/index.html", (repo / "README.md").read_text(encoding="utf-8"))
            self.assertTrue(any(a["status"] == "SKIPPED" for a in sync_res["actions"]))

            # Repeat sync is idempotent and verify_docs passes
            self.assertFalse(gqg_docs.sync_docs(repo, skill_root=ROOT, profiles=["python"])["changed"])
            ver = gqg_docs.verify_docs(repo, skill_root=ROOT, profiles=["python"])
            self.assertTrue(ver["ok"])

            # Live app root index.html is still protected and does not force docs/index.html under if_present
            app_html = '<!DOCTYPE html><html lang="en"><body><div id="map"></div><script>new maplibregl.Map({});</script></body></html>\n'
            (repo / "index.html").write_text(app_html, encoding="utf-8")
            res_app = gqg_docs.sync_docs(repo, skill_root=ROOT, profiles=["python"])
            self.assertTrue(res_app["verification"]["ok"])
            self.assertEqual((repo / "index.html").read_text(encoding="utf-8"), app_html)
            self.assertIn("index.html", res_app["verification"]["protected_app_entrypoints"])
            self.assertFalse((repo / "docs" / "index.html").exists())

    def test_if_present_activates_for_bilingual_readme_without_forcing_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "VERSION").write_text("1.2.0\n", encoding="utf-8")
            (repo / ".gqg.json").write_text(
                json.dumps({"docs": {"languages": ["en", "ar"]}}),
                encoding="utf-8",
            )
            res = gqg_docs.sync_docs(repo)
            self.assertTrue(res["verification"]["ok"], res)
            self.assertTrue((repo / "README.md").is_file())
            self.assertTrue((repo / "README.ar.md").is_file())
            self.assertFalse((repo / "docs" / "index.html").exists())
            self.assertNotIn("docs/index.html", (repo / "README.ar.md").read_text(encoding="utf-8"))

    def test_always_and_disabled_policies_and_cli_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "VERSION").write_text("2.0.0\n", encoding="utf-8")

            # Explicit always creates docs/index.html
            rc = gqg.main(["--skill-root", str(ROOT), "docs", "sync", "--repo", str(repo), "--html-docs", "always"])
            self.assertEqual(rc, 0)
            self.assertTrue((repo / "docs" / "index.html").is_file())

            # Disabled skips HTML even when docs/index.html exists
            ver_dis = gqg_docs.verify_docs(repo, html_docs_mode="disabled")
            self.assertTrue(ver_dis["ok"])
            self.assertEqual(ver_dis["html_docs_policy"], "disabled")
            self.assertEqual(ver_dis["html_docs_status"], "NOT APPLICABLE")
            self.assertEqual(ver_dis["pages_inspected"], 0)

            # Invalid HTML with default if_present activates because docs/index.html exists
            (repo / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en"><head><title>X</title></head><body><a href="missing.html">Bad</a></body></html>\n',
                encoding="utf-8",
            )
            self.assertFalse(gqg_docs.verify_docs(repo)["ok"])
            self.assertTrue(gqg_docs.verify_docs(repo, html_docs_mode="disabled")["ok"])


class TestSmartReleaseEngine(unittest.TestCase):
    def test_not_applicable_when_no_releaseables_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "README.md").write_text("# Notes\n", encoding="utf-8")
            res = gqg_release.audit_releaseables(repo)
            self.assertEqual(res["status"], "NOT APPLICABLE")
            self.assertTrue(res["ok"])
            self.assertEqual(res["targets"], [])

    def test_executable_exe_msi_installers_freshness_and_binary_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "VERSION").write_text("2.1.0\n", encoding="utf-8")
            (repo / "CHANGELOG.md").write_text("# Changelog\n\n## [2.1.0] - 2026-12-18\n- Initial\n", encoding="utf-8")
            (repo / "MyApp.csproj").write_text(
                "<Project><PropertyGroup><OutputType>WinExe</OutputType><Version>2.1.0</Version></PropertyGroup></Project>\n",
                encoding="utf-8",
            )
            (repo / "installer.iss").write_text('#define MyAppVersion "2.1.0"\nAppVersion={#MyAppVersion}\n', encoding="utf-8")
            (repo / "setup.nsi").write_text('!define VERSION "2.1.0"\n', encoding="utf-8")
            (repo / "product.wxs").write_text('<Wix><Product Version="2.1.0.0" /></Wix>\n', encoding="utf-8")
            (repo / "tauri.conf.json").write_text(json.dumps({"version": "2.1.0"}), encoding="utf-8")
            (repo / "Program.cs").write_text("class Program { static void Main() {} }\n", encoding="utf-8")

            dist = repo / "dist"
            dist.mkdir()
            exe_path = dist / "MyApp-2.1.0.exe"
            msi_path = dist / "MyApp-2.1.0.msi"
            exe_path.write_bytes(b"MZ\x90\x00" + b"\x00" * 64)
            msi_path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64)

            # Set artifact mtimes slightly newer than source files
            future = time.time() + 10
            os.utime(exe_path, (future, future))
            os.utime(msi_path, (future, future))
            sums = gqg_release.write_checksums([exe_path, msi_path], dist / "SHA256SUMS")
            self.assertEqual(set(sums.keys()), {"MyApp-2.1.0.exe", "MyApp-2.1.0.msi"})

            ok_res = gqg_release.audit_releaseables(repo)
            self.assertEqual(ok_res["status"], "PASS", ok_res)
            self.assertEqual(ok_res["canonical_version"], "2.1.0")

            # G07 evaluates releaseables cleanly for non-self repo
            gates = gqg.evaluate_gates(repo, ROOT, mode="GQG Audit", run_tests=False)
            g07 = {g["id"]: g for g in gates["gates"]}["G07"]
            self.assertEqual(g07["status"], "PASS", g07)

            # Stale EXE (source modified after EXE build) MUST fail
            newer = future + 20
            os.utime(repo / "Program.cs", (newer, newer))
            stale_res = gqg_release.audit_releaseables(repo)
            self.assertEqual(stale_res["status"], "FAIL")
            self.assertTrue(stale_res["stale_artifacts"])
            self.assertTrue(any("Stale release artifact" in e for e in stale_res["errors"]))

            # Corrupt EXE header + empty MSI MUST fail
            exe_path.write_bytes(b"NOT_AN_EXE")
            msi_path.write_bytes(b"")
            os.utime(exe_path, (newer + 10, newer + 10))
            os.utime(msi_path, (newer + 10, newer + 10))
            gqg_release.write_checksums([exe_path, msi_path], dist / "SHA256SUMS")
            bad_bin = gqg_release.audit_releaseables(repo)
            self.assertEqual(bad_bin["status"], "FAIL")
            self.assertTrue(any("MZ" in e for e in bad_bin["errors"]))
            self.assertTrue(any("empty (0 bytes)" in e for e in bad_bin["errors"]))

            # Bad MSI header & bad ZIP header
            msi_path.write_bytes(b"BAD_MSI_HEADER")
            bad_zip = dist / "MyApp-2.1.0.zip"
            bad_zip.write_bytes(b"NOT_A_ZIP")
            os.utime(msi_path, (newer + 20, newer + 20))
            os.utime(bad_zip, (newer + 20, newer + 20))
            bad_hdr = gqg_release.audit_releaseables(repo)
            self.assertTrue(any("OLE/CFBF" in e for e in bad_hdr["errors"]))
            self.assertTrue(any("PK" in e for e in bad_hdr["errors"]))
            self.assertTrue(any("missing from dist/SHA256SUMS" in e for e in bad_hdr["errors"]))

    def test_plugins_discovery_version_mismatch_and_checksum_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "pyproject.toml").write_text('[project]\nname = "geo"\nversion = "3.0.0"\n', encoding="utf-8")
            (repo / "metadata.txt").write_text("[general]\nname=GeoPlugin\nversion=2.9.0\n", encoding="utf-8")
            (repo / "manifest.json").write_text(json.dumps({"manifest_version": 3, "version": "3.0.0"}), encoding="utf-8")
            (repo / "package.json").write_text(json.dumps({"name": "vsc", "version": "3.0.0", "engines": {"vscode": "^1.90.0"}}), encoding="utf-8")
            (repo / "wp-plugin.php").write_text("<?php\n/*\nPlugin Name: Demo\nVersion: 3.0.0\n*/\n", encoding="utf-8")
            (repo / ".claude-plugin").mkdir()
            (repo / ".claude-plugin" / "marketplace.json").write_text(
                json.dumps({"plugins": [{"name": "p", "version": "2.0.0"}]}),
                encoding="utf-8",
            )
            (repo / "CHANGELOG.md").write_text("# Changelog\n\n## [2.9.0]\n", encoding="utf-8")
            (repo / "SHA256SUMS").write_text("badline\n" + "0" * 64 + "  missing.zip\n", encoding="utf-8")

            res = gqg_release.audit_releaseables(repo, check_freshness=False)
            self.assertEqual(res["status"], "FAIL")
            kinds = {t["kind"] for t in res["targets"]}
            self.assertTrue({"qgis_plugin", "web_extension", "vscode_extension", "wordpress_plugin", "claude_marketplace"} <= kinds)
            self.assertTrue(any("metadata.txt" in e for e in res["errors"]))
            self.assertTrue(any("plugins[0]" in e for e in res["errors"]))
            self.assertTrue(any("CHANGELOG.md" in e for e in res["errors"]))
            self.assertTrue(any("Malformed checksum" in e for e in res["errors"]))
            self.assertTrue(any("missing artifact" in e for e in res["errors"]))

            # Checksum mismatch + empty checksum file
            (repo / "dist").mkdir()
            z = repo / "dist" / "geo-3.0.0.zip"
            z.write_bytes(b"PK\x03\x04demo")
            (repo / "dist" / "SHA256SUMS").write_text("a" * 64 + "  geo-3.0.0.zip\n", encoding="utf-8")
            (repo / "SHA256SUMS").write_text("\n", encoding="utf-8")
            res2 = gqg_release.audit_releaseables(repo, check_freshness=False)
            self.assertTrue(any("Checksum mismatch" in e for e in res2["errors"]))
            self.assertTrue(any("contains no valid SHA-256" in e for e in res2["errors"]))

    def test_publish_github_release_guards_create_update_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "VERSION").write_text("1.5.0\n", encoding="utf-8")
            (repo / "CHANGELOG.md").write_text("# Changelog\n\n## [1.5.0]\n- Release\n", encoding="utf-8")
            dist = repo / "dist"
            dist.mkdir()
            exe = dist / "Tool-1.5.0.exe"
            exe.write_bytes(b"MZ\x90\x00" + b"\x01" * 32)
            future = time.time() + 10
            os.utime(exe, (future, future))
            gqg_release.write_checksums([exe], dist / "SHA256SUMS")

            # Unauthorized -> BLOCKED
            unauth = gqg_release.publish_github_release(repo, "v1.5.0", authorized=False)
            self.assertEqual(unauth["status"], "BLOCKED")

            # Authorized dry-run -> DRY_RUN_READY
            dry = gqg_release.publish_github_release(repo, "v1.5.0", authorized=True, execute=False)
            self.assertEqual(dry["status"], "DRY_RUN_READY")
            self.assertIn("Tool-1.5.0.exe", dry["assets"])
            self.assertIn("SHA256SUMS", dry["assets"])

            # Missing explicit asset -> FAIL
            miss = gqg_release.publish_github_release(repo, "v1.5.0", assets=[Path("nope.exe")], authorized=True)
            self.assertEqual(miss["status"], "FAIL")

            # Missing gh -> BLOCKED
            with mock.patch("gqg_release.shutil.which", return_value=None):
                no_gh = gqg_release.publish_github_release(repo, "v1.5.0", authorized=True, execute=True)
                self.assertEqual(no_gh["status"], "BLOCKED")

            # Create new release + G12 verify PASS
            with mock.patch("gqg_release.shutil.which", return_value="gh"), \
                 mock.patch("gqg_release._run_cmd", side_effect=[(1, "", "not found"), (0, "created", "")]), \
                 mock.patch("gqg_release.gqg_github.verify_release_downloads", return_value={"status": "PASS", "errors": []}):
                cr = gqg_release.publish_github_release(repo, "v1.5.0", authorized=True, execute=True, repository="o/r")
                self.assertEqual(cr["status"], "PASS")
                self.assertEqual(cr["action"], "created")

            # Update existing release (edit + upload --clobber) + G12 verify FAIL
            with mock.patch("gqg_release.shutil.which", return_value="gh"), \
                 mock.patch("gqg_release._run_cmd", side_effect=[(0, "exists", ""), (0, "edited", ""), (0, "uploaded", "")]), \
                 mock.patch("gqg_release.gqg_github.verify_release_downloads", return_value={"status": "FAIL", "errors": ["bad sha"]}):
                upd = gqg_release.publish_github_release(repo, "v1.5.0", authorized=True, execute=True, repository="o/r")
                self.assertEqual(upd["status"], "FAIL")
                self.assertEqual(upd["action"], "updated")

            # Error branches on create / edit / upload
            with mock.patch("gqg_release.shutil.which", return_value="gh"), \
                 mock.patch("gqg_release._run_cmd", side_effect=[(1, "", "not found"), (1, "", "create boom")]):
                self.assertEqual(gqg_release.publish_github_release(repo, "v1.5.0", authorized=True, execute=True)["status"], "FAIL")
            with mock.patch("gqg_release.shutil.which", return_value="gh"), \
                 mock.patch("gqg_release._run_cmd", side_effect=[(0, "exists", ""), (1, "", "edit boom")]):
                self.assertEqual(gqg_release.publish_github_release(repo, "v1.5.0", authorized=True, execute=True)["status"], "FAIL")
            with mock.patch("gqg_release.shutil.which", return_value="gh"), \
                 mock.patch("gqg_release._run_cmd", side_effect=[(0, "exists", ""), (0, "edited", ""), (1, "", "upload boom")]):
                self.assertEqual(gqg_release.publish_github_release(repo, "v1.5.0", authorized=True, execute=True)["status"], "FAIL")

            # Audit failure blocks publish
            bad_pub = gqg_release.publish_github_release(repo, "v9.9.9", authorized=True)
            self.assertEqual(bad_pub["status"], "FAIL")

            # CLI smoke tests
            self.assertEqual(gqg.main(["--skill-root", str(ROOT), "release", "inspect", "--repo", str(repo)]), 0)
            self.assertEqual(gqg.main(["--skill-root", str(ROOT), "release", "publish", "--repo", str(repo), "--tag", "v1.5.0", "--authorized"]), 0)
            self.assertEqual(gqg.main(["--skill-root", str(ROOT), "release", "publish", "--repo", str(repo), "--tag", "v1.5.0"]), 1)

    def test_gqg_light_edition_synced_with_core_v1_3_0(self) -> None:
        core_ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        light_text = (ROOT / "editions" / "gqg-light" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(f'version: "{core_ver}"', light_text)
        self.assertIn(f"GQG Light) v{core_ver}", light_text)
        self.assertIn(".exe", light_text)
        self.assertIn("NOT APPLICABLE", light_text)
        self.assertNotRegex(light_text, r"[\u0600-\u06FF]")


if __name__ == "__main__":
    unittest.main()
