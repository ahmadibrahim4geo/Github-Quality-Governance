import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "installers"))
import gqg  # noqa: E402
import gqg_docs  # noqa: E402
import install  # noqa: E402


def _init_git_repo(root: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=str(root), capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(root), check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(root), check=True)


class TestDocsGovernance(unittest.TestCase):
    def test_new_bilingual_project_uses_authored_translation_and_tracks_updates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "VERSION").write_text("1.0.0\n", encoding="utf-8")
            config = {"docs": {"html_docs": "always", "languages": ["en", "ar"], "facts": {
                "description": "Map export", "translations": {"ar": {"description": "\u062a\u0635\u062f\u064a\u0631 \u062e\u0631\u064a\u0637\u0629"}},
            }}}
            (root / ".gqg.json").write_text(json.dumps(config), encoding="utf-8")
            first = gqg_docs.sync_docs(root)
            self.assertTrue(first["verification"]["ok"], first["verification"]["errors"])
            page = root / "docs/ar/index.html"
            before = page.read_text(encoding="utf-8")
            self.assertIn('lang="ar" dir="rtl"', before)
            self.assertIn(config["docs"]["facts"]["translations"]["ar"]["description"], before)
            self.assertIn('href="ar/index.html"', (root / "docs/index.html").read_text(encoding="utf-8"))
            config["docs"]["facts"]["translations"]["ar"]["description"] += " GeoPackage"
            (root / ".gqg.json").write_text(json.dumps(config), encoding="utf-8")
            self.assertFalse(gqg_docs.verify_docs(root)["ok"])
            second = gqg_docs.sync_docs(root)
            self.assertTrue(second["verification"]["ok"], second["verification"]["errors"])
            self.assertIn("GeoPackage", page.read_text(encoding="utf-8"))
            self.assertIn("GeoPackage", (root / "README.ar.md").read_text(encoding="utf-8"))
            registry = json.loads((root / ".gqg/docs-registry.json").read_text(encoding="utf-8"))
            self.assertEqual(len(registry["history"]), 2)
            self.assertFalse(gqg_docs.sync_docs(root)["changed"])

    def test_d01_new_project_creates_readme_and_landing_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "geo-cli"
            root.mkdir()
            (root / "pyproject.toml").write_text('[project]\nname = "geo-cli"\nversion = "0.2.0"\n', encoding="utf-8")
            (root / "main.py").write_text("print('ok')\n", encoding="utf-8")

            res = gqg_docs.sync_docs(root, skill_root=REPO_ROOT, profiles=["python"], html_docs_mode="always")
            self.assertTrue(res["changed"])
            self.assertTrue((root / "README.md").is_file())
            self.assertTrue((root / "docs" / "index.html").is_file())
            self.assertIn("geo-cli", (root / "README.md").read_text(encoding="utf-8"))
            self.assertNotIn("github-quality-governance", (root / "README.md").read_text(encoding="utf-8").lower())
            self.assertTrue(res["verification"]["ok"])

    def test_d02_stale_readme_and_missing_index_synced_from_same_facts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "VERSION").write_text("2.4.0\n", encoding="utf-8")
            (root / "README.md").write_text("# Demo Tool\n\n- **Version:** `1.0.0`\n", encoding="utf-8")
            res = gqg_docs.sync_docs(root, skill_root=REPO_ROOT, html_docs_mode="always")
            self.assertIn("2.4.0", (root / "README.md").read_text(encoding="utf-8"))
            self.assertIn("2.4.0", (root / "docs" / "index.html").read_text(encoding="utf-8"))
            self.assertTrue(res["verification"]["ok"])

    def test_d03_missing_readme_with_existing_docs_index_avoids_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "VERSION").write_text("1.2.0\n", encoding="utf-8")
            (root / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Tool</title></head>'
                '<body><h1>Tool</h1><span data-gqg-fact="project.version">1.0.0</span></body></html>\n',
                encoding="utf-8",
            )
            res = gqg_docs.sync_docs(root, skill_root=REPO_ROOT)
            self.assertTrue((root / "README.md").is_file())
            self.assertFalse((root / "docs" / "index.html").exists())
            self.assertIn("1.2.0", (root / "index.html").read_text(encoding="utf-8"))
            self.assertTrue(res["verification"]["ok"])

    def test_d04_root_map_app_index_is_protected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app_html = (
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Map App</title></head>'
                '<body><div id="map"></div><script>new maplibregl.Map({});</script></body></html>\n'
            )
            (root / "index.html").write_text(app_html, encoding="utf-8")
            res = gqg_docs.sync_docs(root, skill_root=REPO_ROOT, html_docs_mode="always")
            self.assertEqual((root / "index.html").read_text(encoding="utf-8"), app_html)
            self.assertTrue((root / "docs" / "index.html").is_file())
            self.assertIn("index.html", res["verification"]["protected_app_entrypoints"])
            self.assertTrue(res["verification"]["ok"])

    def test_d05_custom_landing_design_and_manual_prose_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "VERSION").write_text("3.1.0\n", encoding="utf-8")
            (root / "README.md").write_text(
                "# Custom\n\nManual attribution paragraph.\n\n"
                "<!-- GQG:AUTO:START -->\nold\n<!-- GQG:AUTO:END -->\n\nKeep footer.\n",
                encoding="utf-8",
            )
            (root / "docs").mkdir()
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Custom</title></head>'
                '<body><!-- CUSTOM DESIGN --><span data-gqg-fact="project.version">3.0.0</span></body></html>\n',
                encoding="utf-8",
            )
            res = gqg_docs.sync_docs(root, skill_root=REPO_ROOT)
            rm = (root / "README.md").read_text(encoding="utf-8")
            idx = (root / "docs" / "index.html").read_text(encoding="utf-8")
            self.assertIn("Manual attribution paragraph.", rm)
            self.assertIn("Keep footer.", rm)
            self.assertIn("3.1.0", rm)
            self.assertIn("<!-- CUSTOM DESIGN -->", idx)
            self.assertIn("3.1.0", idx)
            self.assertTrue(res["verification"]["ok"])

    def test_d06_d10_d13_four_level_graph_detects_deprecated_and_removed_feature(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# GIS App\n", encoding="utf-8")
            (root / ".gqg.json").write_text(
                json.dumps({"docs": {"facts": {"deprecated_terms": ["old-export-cmd"], "replacements": {"old-export-cmd": "new-export-gpkg"}}}}),
                encoding="utf-8",
            )
            (root / "docs" / "l2" / "l3" / "l4").mkdir(parents=True)
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>L1</title></head><body><a href="l2/p2.html">L2</a></body></html>\n',
                encoding="utf-8",
            )
            (root / "docs" / "l2" / "p2.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>L2</title></head><body><a href="l3/p3.html">L3</a></body></html>\n',
                encoding="utf-8",
            )
            (root / "docs" / "l2" / "l3" / "p3.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>L3</title></head><body><a href="l4/p4.html">L4</a></body></html>\n',
                encoding="utf-8",
            )
            (root / "docs" / "l2" / "l3" / "l4" / "p4.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>L4</title></head><body><code>old-export-cmd</code></body></html>\n',
                encoding="utf-8",
            )

            v_before = gqg_docs.verify_docs(root)
            self.assertFalse(v_before["ok"])
            self.assertEqual(v_before["pages_inspected"], 4)
            self.assertTrue(any("old-export-cmd" in e for e in v_before["errors"]))

            sync_res = gqg_docs.sync_docs(root)
            self.assertTrue(sync_res["verification"]["ok"])
            self.assertIn("new-export-gpkg", (root / "docs" / "l2" / "l3" / "l4" / "p4.html").read_text(encoding="utf-8"))

    def test_d07_d08_shared_page_and_cycle_termination(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Cycle\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Home</title></head>'
                '<body><a href="a.html">A</a><a href="b.html">B</a><a href="c.html">C</a></body></html>\n',
                encoding="utf-8",
            )
            for idx_name in ["a.html", "b.html", "c.html"]:
                (root / "docs" / idx_name).write_text(
                    '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Idx</title></head>'
                    '<body><a href="shared.html">Shared</a><a href="index.html">Back</a></body></html>\n',
                    encoding="utf-8",
                )
            (root / "docs" / "shared.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Shared</title></head>'
                '<body><a href="index.html">Home</a></body></html>\n',
                encoding="utf-8",
            )

            ver = gqg_docs.verify_docs(root)
            self.assertTrue(ver["ok"])
            self.assertEqual(ver["pages_inspected"], 5)
            rev = ver["graph"]["reverse_index"]["docs/shared.html"]
            self.assertEqual(rev, ["docs/a.html", "docs/b.html", "docs/c.html"])

    def test_d09_d12_moved_page_and_asset_repaired_and_broken_fragment_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_git_repo(root)
            (root / "README.md").write_text("# Move Demo\n", encoding="utf-8")
            (root / "docs" / "assets").mkdir(parents=True)
            (root / "docs" / "assets" / "old.css").write_text("body{}\n", encoding="utf-8")
            (root / "docs" / "assets" / "guide.js").write_text('const dl = "formats.html";\n', encoding="utf-8")
            (root / "docs" / "formats.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Fmt</title></head>'
                '<body><h2 id="geopackage">GeoPackage</h2></body></html>\n',
                encoding="utf-8",
            )
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Home</title>'
                '<link rel="stylesheet" href="assets/old.css"></head>'
                '<body><a href="formats.html#geopackage">GPKG</a><script src="assets/guide.js"></script></body></html>\n',
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), capture_output=True, check=True)

            # Move formats.html -> export/formats.html and old.css -> assets/site.css
            (root / "docs" / "export").mkdir()
            subprocess.run(["git", "mv", "docs/formats.html", "docs/export/formats.html"], cwd=str(root), check=True)
            subprocess.run(["git", "mv", "docs/assets/old.css", "docs/assets/site.css"], cwd=str(root), check=True)

            res = gqg_docs.sync_docs(root)
            self.assertTrue(res["verification"]["ok"], f"Errors: {res['verification']['errors']}")
            self.assertIn("export/formats.html#geopackage", (root / "docs" / "index.html").read_text(encoding="utf-8"))
            self.assertIn("assets/site.css", (root / "docs" / "index.html").read_text(encoding="utf-8"))
            self.assertIn("export/formats.html", (root / "docs" / "assets" / "guide.js").read_text(encoding="utf-8"))

            # Now test missing #fragment detection
            (root / "docs" / "index.html").write_text(
                (root / "docs" / "index.html").read_text(encoding="utf-8").replace("#geopackage", "#missing-anchor"),
                encoding="utf-8",
            )
            bad_frag = gqg_docs.verify_docs(root)
            self.assertFalse(bad_frag["ok"])
            self.assertEqual(bad_frag["broken_fragments_count"], 1)

    def test_d11_orphan_vs_intentional_standalone_pages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Orphan Test\n", encoding="utf-8")
            (root / "docs" / "archive").mkdir(parents=True)
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Home</title></head><body>Home</body></html>\n',
                encoding="utf-8",
            )
            (root / "docs" / "orphan.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Orphan</title></head><body>Orphan</body></html>\n',
                encoding="utf-8",
            )
            (root / "docs" / "standalone.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr" data-gqg-standalone="true"><head><title>Standalone</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )
            (root / "docs" / "archive" / "v0.9.html").write_text("<html></html>\n", encoding="utf-8")

            ver = gqg_docs.verify_docs(root)
            self.assertEqual(ver["orphan_pages_count"], 1)
            self.assertEqual(ver["graph"]["orphan_pages"][0]["file"], "docs/orphan.html")
            self.assertIn("docs/standalone.html", ver["graph"]["standalone_pages"])
            self.assertIn("docs/archive/v0.9.html", ver["graph"]["archive_pages"])
            # Must not delete orphan page automatically
            self.assertTrue((root / "docs" / "orphan.html").is_file())

    def test_d14_d15_gis_multilingual_stale_arabic_subpage_fails_g08(self) -> None:
        """Section 3.4 critical test: links valid, English updated, Arabic deep subpage stale -> G08 MUST FAIL."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_git_repo(root)
            (root / ".gqg.json").write_text(
                json.dumps({"docs": {"languages": ["en", "ar"], "primary_language": "en", "facts": {"formats": ["GeoPackage"]}}}),
                encoding="utf-8",
            )
            (root / "README.md").write_text("# GeoTool\nSupports GeoPackage.\n", encoding="utf-8")
            (root / "README.ar.md").write_text("# GeoTool\nGeoPackage\n", encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_geo.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_gpkg(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )

            for prefix, lang, d in [("docs", "en", "ltr"), ("docs/ar", "ar", "rtl")]:
                (root / prefix / "guides" / "export").mkdir(parents=True)
                (root / prefix / "guides" / "examples").mkdir(parents=True)
                (root / prefix / "index.html").write_text(
                    f'<!DOCTYPE html><html lang="{lang}" dir="{d}"><head><title>Geo</title></head>'
                    '<body><a href="guides/index.html">Guides</a></body></html>\n',
                    encoding="utf-8",
                )
                (root / prefix / "guides" / "index.html").write_text(
                    f'<!DOCTYPE html><html lang="{lang}" dir="{d}"><head><title>Guides</title></head>'
                    '<body><a href="export/formats.html#geopackage">Formats</a>'
                    '<a href="examples/save-layer.html">Save</a></body></html>\n',
                    encoding="utf-8",
                )
                (root / prefix / "guides" / "export" / "formats.html").write_text(
                    f'<!DOCTYPE html><html lang="{lang}" dir="{d}"><head><title>Formats</title></head>'
                    '<body><h2 id="geopackage">GeoPackage</h2></body></html>\n',
                    encoding="utf-8",
                )

            # English example uses updated command, Arabic example still uses stale command!
            (root / "docs" / "guides" / "examples" / "save-layer.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Save</title></head>'
                '<body><pre dir="ltr"><code>geo export --format gpkg</code></pre></body></html>\n',
                encoding="utf-8",
            )
            (root / "docs" / "ar" / "guides" / "examples" / "save-layer.html").write_text(
                '<!DOCTYPE html><html lang="ar" dir="rtl"><head><title>Save</title></head>'
                '<body><pre dir="ltr"><code>geo export --format shp</code></pre></body></html>\n',
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-m", "stale ar subpage"], cwd=str(root), capture_output=True, check=True)

            report = gqg.evaluate_gates(root, REPO_ROOT, mode="GQG Preflight", run_tests=True)
            g08 = next(g for g in report["gates"] if g["id"] == "G08")
            self.assertEqual(g08["status"], "FAIL")
            self.assertIn("docs/ar/guides/examples/save-layer.html", g08["summary"])

            # Fix Arabic subpage -> G08 passes; add 3rd language 'fr' missing subpage -> G08 detects missing translation
            (root / "docs" / "ar" / "guides" / "examples" / "save-layer.html").write_text(
                '<!DOCTYPE html><html lang="ar" dir="rtl"><head><title>Save</title></head>'
                '<body><pre dir="ltr"><code>geo export --format gpkg</code></pre></body></html>\n',
                encoding="utf-8",
            )
            ver_fixed = gqg_docs.verify_docs(root)
            self.assertTrue(ver_fixed["ok"], f"Errors: {ver_fixed['errors']}")

            (root / ".gqg.json").write_text(
                json.dumps({"docs": {"languages": ["en", "ar", "fr"], "primary_language": "en", "facts": {"formats": ["GeoPackage"]}}}),
                encoding="utf-8",
            )
            ver_fr = gqg_docs.verify_docs(root)
            self.assertFalse(ver_fr["ok"])
            self.assertTrue(any("fr" in e for e in ver_fr["errors"]))

    def test_d16_d17_d26_case_sensitivity_arabic_spaces_and_http_preview(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Paths\n", encoding="utf-8")
            (root / "docs" / "sub dir").mkdir(parents=True)
            (root / "docs" / "Guide.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Guide</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )
            (root / "docs" / "sub dir" / "\u062f\u0644\u064a\u0644.html").write_text(
                '<!DOCTYPE html><html lang="ar" dir="rtl"><head><title>AR</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )
            # Deliberately link wrong case "guide.html" while disk has "Guide.html"
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Home</title></head>'
                '<body><a href="guide.html">BadCase</a><a href="sub%20dir/%D8%AF%D9%84%D9%8A%D9%84.html">ArabicSpace</a></body></html>\n',
                encoding="utf-8",
            )
            ver = gqg_docs.verify_docs(root)
            self.assertFalse(ver["ok"])
            self.assertEqual(ver["case_mismatches_count"], 1)

            # Fix case and test real HTTP preview route verification (D17 + D26)
            (root / "docs" / "index.html").write_text(
                (root / "docs" / "index.html").read_text(encoding="utf-8").replace("guide.html", "Guide.html"),
                encoding="utf-8",
            )
            ver_ok = gqg_docs.verify_docs(root)
            self.assertTrue(ver_ok["ok"], f"Errors: {ver_ok['errors']}")
            prev = gqg_docs.preview_docs(root, verify_routes=True)
            self.assertTrue(prev["ok"])
            self.assertGreaterEqual(len(prev["checked_routes"]), 3)

    def test_d18_d19_d20_d21_d22_d23_d25_ssg_idempotency_conflict_and_staged_preflight(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_git_repo(root)
            (root / "VERSION").write_text("2.0.0-dev\n", encoding="utf-8")
            (root / ".gqg.json").write_text(
                json.dumps({"docs": {"html_docs": "always", "published_release": {"tag": "v1.5.0", "url": "https://example.com/releases/v1.5.0"}}}),
                encoding="utf-8",
            )
            # D25: read-only plan does NOT write files
            plan = gqg_docs.plan_docs_sync(root)
            self.assertFalse((root / "README.md").exists())
            self.assertIn("README.md", plan["candidate_files"])
            self.assertIn("docs/index.html", plan["candidate_files"])

            # D19: sync creates files pointing download button to published v1.5.0 while showing dev 2.0.0-dev
            s1 = gqg_docs.sync_docs(root)
            self.assertTrue(s1["changed"])
            idx_txt = (root / "docs" / "index.html").read_text(encoding="utf-8")
            self.assertIn("2.0.0-dev", idx_txt)
            self.assertIn("v1.5.0", idx_txt)

            # D20 / D22: second sync produces zero changes
            s2 = gqg_docs.sync_docs(root)
            self.assertFalse(s2["changed"])
            self.assertEqual(s2["written"], [])

            # D23: staged code without staged modified docs is rejected by preflight --staged
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), capture_output=True, check=True)

            (root / "app.py").write_text("x = 2\n", encoding="utf-8")
            (root / "README.md").write_text("# Updated Unstaged\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.py"], cwd=str(root), check=True)
            pre = gqg.run_preflight(root, REPO_ROOT, staged_only=True)
            self.assertFalse(pre["ok"])
            self.assertIn("README.md", pre["staged_check"]["missing_staged_docs"])

    def test_d18_and_d21_ssg_build_and_failed_stage_preserves_live_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# SSG\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>SSG</title></head>'
                '<body><span data-gqg-fact="project.version">1.0.0</span></body></html>\n',
                encoding="utf-8",
            )
            (root / "VERSION").write_text("1.1.0\n", encoding="utf-8")
            # Simulate failing build command -> D21 protects live docs/index.html from partial update
            (root / ".gqg.json").write_text(
                json.dumps({"docs": {"site_generator": "custom", "build_command": f'"{sys.executable}" -c "import sys; sys.exit(1)"'}}),
                encoding="utf-8",
            )
            fail_res = gqg_docs.sync_docs(root)
            self.assertFalse(fail_res["changed"])
            self.assertIn("Site build command failed", fail_res["error"])
            self.assertIn("1.0.0", (root / "docs" / "index.html").read_text(encoding="utf-8"))

            # Now configure passing SSG build command -> D18 builds cleanly and updates
            (root / ".gqg.json").write_text(
                json.dumps({"docs": {"site_generator": "custom", "build_command": f'"{sys.executable}" -c "print(1)"'}}),
                encoding="utf-8",
            )
            ok_res = gqg_docs.sync_docs(root)
            self.assertTrue(ok_res["changed"])
            self.assertIn("1.1.0", (root / "docs" / "index.html").read_text(encoding="utf-8"))
            self.assertTrue(Path(ok_res["registry_path"]).is_file())

    def test_d21_concurrent_manual_edit_aborts_without_overwriting_user_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "VERSION").write_text("1.2.0\n", encoding="utf-8")
            (root / "README.md").write_text("# App\n\n- **Version:** `1.0.0`\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>App</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )

            def _concurrent_user_edit(r: Path) -> None:
                (r / "README.md").write_text("# App\n\nUSER CONCURRENT EDIT\n", encoding="utf-8")

            res = gqg_docs.sync_docs(root, pre_write_hook=_concurrent_user_edit)
            self.assertFalse(res["changed"])
            self.assertEqual(res.get("conflict"), "README.md")
            self.assertIn("USER CONCURRENT EDIT", (root / "README.md").read_text(encoding="utf-8"))

    def test_d18_real_mkdocs_hugo_and_jekyll_ssg_integration(self) -> None:
        import shutil
        mk_bin = shutil.which("mkdocs") or (
            str(REPO_ROOT / ".venv" / "Scripts" / "mkdocs.exe")
            if (REPO_ROOT / ".venv" / "Scripts" / "mkdocs.exe").is_file()
            else None
        )
        if mk_bin:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "VERSION").write_text("3.0.0\n", encoding="utf-8")
                (root / "README.md").write_text("# MkDocs Demo\n", encoding="utf-8")
                (root / "mkdocs.yml").write_text("site_name: MkDocs Demo\nuse_directory_urls: false\n", encoding="utf-8")
                (root / "docs").mkdir()
                (root / "docs" / "index.md").write_text(
                    "# MkDocs Demo\n\n<!-- GQG:AUTO:START -->\nold\n<!-- GQG:AUTO:END -->\n",
                    encoding="utf-8",
                )
                (root / ".gqg.json").write_text(
                    json.dumps({"docs": {"site_generator": "mkdocs", "build_command": f'"{mk_bin}" build --strict'}}),
                    encoding="utf-8",
                )
                res = gqg_docs.sync_docs(root)
                self.assertTrue(res["changed"], f"Error: {res.get('error')}")
                self.assertTrue((root / "site" / "index.html").is_file())
                self.assertIn("3.0.0", (root / "docs" / "index.md").read_text(encoding="utf-8"))
                self.assertIn("3.0.0", (root / "site" / "index.html").read_text(encoding="utf-8"))
                self.assertTrue(res["verification"]["ok"], f"Errors: {res['verification']['errors']}")

        # Hugo & Jekyll discovery + SSG source/build routing
        for cfg_name, gen_name, src_dir, out_dir in [
            ("hugo.toml", "hugo", "content", "public"),
            ("_config.yml", "jekyll", ".", "_site"),
        ]:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / cfg_name).write_text("title = 'SSG'\n" if cfg_name.endswith(".toml") else "title: SSG\n", encoding="utf-8")
                (root / src_dir).mkdir(exist_ok=True)
                disc = gqg_docs.discover_docs(root)
                self.assertEqual(disc["site_generator"], gen_name)
                self.assertEqual(disc["docs_root"], out_dir)
                # Without hugo/jekyll binary on PATH, G06 must BLOCK (never pass)
                if not shutil.which(gen_name):
                    import gqg_profiles
                    st, _, _ = gqg_profiles.evaluate_build_gate(root, ["documentation"], is_self=False, run_builds=True, g03_status="PASS", ignore_dirs=[])
                    self.assertEqual(st, "BLOCKED")

    def test_d24_installed_dist_package_updates_external_project_docs(self) -> None:
        build_res = gqg.build_dist(REPO_ROOT, verify=True)
        self.assertTrue(build_res["ok"])
        zip_path = Path(build_res["archive"])

        with tempfile.TemporaryDirectory() as tmp:
            ext_repo = Path(tmp) / "external_gis_app"
            ext_repo.mkdir()
            (ext_repo / "pyproject.toml").write_text('[project]\nname = "external-gis"\nversion = "0.5.0"\n', encoding="utf-8")
            (ext_repo / "tests").mkdir()
            (ext_repo / "tests" / "test_app.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )

            inst = install.install_skill(
                platform="agents",
                scope="project",
                project_root=ext_repo,
                from_zip=zip_path,
                expected_sha256=build_res["archive_sha256"],
            )
            self.assertTrue(inst["verified"])
            installed_gqg = Path(inst["path"]) / "scripts" / "gqg.py"

            proc_sync = subprocess.run(
                [sys.executable, str(installed_gqg), "docs", "sync", "--repo", str(ext_repo), "--html-docs", "always"],
                cwd=str(ext_repo),
                capture_output=True,
                text=True,
                check=True,
            )
            sync_data = json.loads(proc_sync.stdout)
            self.assertTrue(sync_data["verification"]["ok"])
            self.assertTrue((ext_repo / "README.md").is_file())
            self.assertTrue((ext_repo / "docs" / "index.html").is_file())

            proc_gates = subprocess.run(
                [sys.executable, str(installed_gqg), "gates", "--repo", str(ext_repo), "--mode", "GQG Full", "--run-tests"],
                cwd=str(ext_repo),
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                proc_gates.returncode,
                0,
                f"gates exited {proc_gates.returncode}: stdout={proc_gates.stdout}\nstderr={proc_gates.stderr}",
            )
            gates_data = json.loads(proc_gates.stdout)
            g08 = next(g for g in gates_data["gates"] if g["id"] == "G08")
            self.assertEqual(g08["status"], "PASS")

    def test_owned_target_handles_unresolved_workspace_root_and_blocks_traversal(self) -> None:
        """Regression test for Windows 8.3 short paths & macOS /var -> /private/var staging roots."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Root\n", encoding="utf-8")
            # Unresolved path with redundant segments must resolve cleanly inside workspace
            unresolved = root / "." / "sub" / ".."
            target = gqg_docs._owned_target(unresolved, "README.md")
            self.assertEqual(target.resolve(), (root / "README.md").resolve())
            # Traversal outside workspace MUST still raise ValueError
            with self.assertRaises(ValueError):
                gqg_docs._owned_target(root, "../escape.md")
            with self.assertRaises(ValueError):
                gqg_docs._owned_target(root, str((root / "README.md").resolve()))

    def test_d09_d12_heading_fragment_rename_and_css_import_repair(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_git_repo(root)
            (root / "README.md").write_text("# Frag & Asset\n", encoding="utf-8")
            (root / "docs" / "css").mkdir(parents=True)
            (root / "docs" / "css" / "tokens.css").write_text(":root { --c: #fff; }\n", encoding="utf-8")
            (root / "docs" / "css" / "main.css").write_text("@import 'tokens.css';\n", encoding="utf-8")
            (root / "docs" / "guide.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>G</title><link rel="stylesheet" href="css/main.css"></head>'
                '<body><h2 id="export-gpkg">Export</h2></body></html>\n',
                encoding="utf-8",
            )
            (root / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>H</title><link rel="stylesheet" href="css/main.css"></head>'
                '<body><a href="guide.html#old-export">Export</a></body></html>\n',
                encoding="utf-8",
            )
            (root / ".gqg.json").write_text(
                json.dumps({"docs": {"facts": {"replacements": {"#old-export": "#export-gpkg"}}}}),
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=str(root), check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), capture_output=True, check=True)

            # Rename shared CSS token file imported by main.css
            subprocess.run(["git", "mv", "docs/css/tokens.css", "docs/css/theme-tokens.css"], cwd=str(root), check=True)

            # Before sync: broken fragment + missing CSS import
            v_before = gqg_docs.verify_docs(root)
            self.assertFalse(v_before["ok"])
            self.assertGreaterEqual(v_before["broken_fragments_count"], 1)
            self.assertGreaterEqual(v_before["missing_assets_count"], 1)

            # Sync repairs both the renamed CSS import and the updated #fragment reference
            s_res = gqg_docs.sync_docs(root)
            self.assertTrue(s_res["verification"]["ok"], f"Errors: {s_res['verification']['errors']}")
            self.assertIn("theme-tokens.css", (root / "docs" / "css" / "main.css").read_text(encoding="utf-8"))
            self.assertIn("#export-gpkg", (root / "docs" / "index.html").read_text(encoding="utf-8"))
            # Second sync is strictly idempotent
            s_res2 = gqg_docs.sync_docs(root)
            self.assertFalse(s_res2["changed"])


if __name__ == "__main__":
    unittest.main()
