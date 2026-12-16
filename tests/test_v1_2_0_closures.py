#!/usr/bin/env python3
"""Tests for GQG v1.2.0 V2.0 closure items and cross-host packaging manifests."""

from __future__ import annotations

import hashlib
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "installers"))

import gqg  # noqa: E402
import gqg_docs  # noqa: E402
import gqg_profiles  # noqa: E402
import gqg_self_verifier  # noqa: E402
import install  # noqa: E402


def _make_minimal_geotiff(with_geotags: bool = True) -> bytes:
    """Construct a valid little-endian TIFF with optional GeoTIFF ModelPixelScale tag (33550)."""
    entries = []
    # Tag 256 ImageWidth = 2, Tag 257 ImageLength = 2
    entries.append(struct.pack("<HHII", 256, 4, 1, 2))
    entries.append(struct.pack("<HHII", 257, 4, 1, 2))
    if with_geotags:
        entries.append(struct.pack("<HHII", 33550, 12, 3, 0))
    header = b"II" + struct.pack("<HI", 42, 8)
    ifd = struct.pack("<H", len(entries)) + b"".join(entries) + struct.pack("<I", 0)
    return header + ifd


class TestV120Closures(unittest.TestCase):
    def test_item1_redirects_loop_detection_sitemap_search_index_and_cache_busting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "docs").mkdir()
            (repo / ".gqg.json").write_text(
                json.dumps({"docs": {"sitemap": True, "search_index": True, "generate_redirects": True, "base_url": "https://example.org/docs"}}),
                encoding="utf-8",
            )
            (repo / "README.md").write_text("# Demo\nSee [docs](docs/index.html).\n", encoding="utf-8")
            (repo / "docs" / "app.css").write_text("body{color:#111}\n", encoding="utf-8")
            good_hash = hashlib.sha256((repo / "docs" / "app.css").read_bytes()).hexdigest()[:8]
            (repo / "docs" / "index.html").write_text(
                f'<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Home</title><link rel="stylesheet" href="app.css?v={good_hash}"></head>'
                '<body><h1>Home</h1><a href="new-guide.html">Guide</a></body></html>\n',
                encoding="utf-8",
            )
            (repo / "docs" / "new-guide.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>New Guide</title></head><body><h1>New Guide</h1><h2>Usage</h2></body></html>\n',
                encoding="utf-8",
            )
            # Plan with rename triggers redirect stub + sitemap.xml + search-index.json
            plan = gqg_docs.plan_docs_sync(repo, renames={"docs/old-guide.html": "docs/new-guide.html"})
            self.assertIn("docs/old-guide.html", plan["candidate_files"])
            self.assertIn('http-equiv="refresh"', plan["candidate_files"]["docs/old-guide.html"])
            self.assertIn("docs/sitemap.xml", plan["candidate_files"])
            self.assertIn("https://example.org/docs/new-guide.html", plan["candidate_files"]["docs/sitemap.xml"])
            self.assertIn("docs/search-index.json", plan["candidate_files"])
            search_data = json.loads(plan["candidate_files"]["docs/search-index.json"])
            self.assertTrue(any(p["path"] == "new-guide.html" and "Usage" in p["headings"] for p in search_data["pages"]))

            # Sync and verify clean pass
            sync_res = gqg_docs.sync_docs(repo)
            self.assertTrue(sync_res["verification"]["ok"], sync_res)
            self.assertTrue((repo / "docs" / "sitemap.xml").is_file())
            self.assertTrue((repo / "docs" / "search-index.json").is_file())

            # Stale cache-busting hash MUST fail verify_docs
            (repo / "docs" / "app.css").write_text("body{color:#222}\n", encoding="utf-8")
            stale_ver = gqg_docs.verify_docs(repo)
            self.assertFalse(stale_ver["ok"])
            self.assertTrue(any("Stale asset cache-busting token" in e for e in stale_ver["errors"]))

            # Redirect loop (A -> B -> A) and broken redirect target MUST fail verify_docs
            (repo / "docs" / "a.html").write_text(
                '<!DOCTYPE html><html lang="en"><head><meta http-equiv="refresh" content="0; url=b.html"><title>A</title></head><body></body></html>\n',
                encoding="utf-8",
            )
            (repo / "docs" / "b.html").write_text(
                '<!DOCTYPE html><html lang="en"><head><meta http-equiv="refresh" content="0; url=a.html"><title>B</title></head><body></body></html>\n',
                encoding="utf-8",
            )
            (repo / "docs" / "broken.html").write_text(
                '<!DOCTYPE html><html lang="en"><head><meta http-equiv="refresh" content="0; url=missing.html"><title>X</title></head><body></body></html>\n',
                encoding="utf-8",
            )
            loop_errs = gqg_docs.detect_redirect_loops(repo, ["docs/a.html", "docs/b.html", "docs/broken.html"])
            self.assertTrue(any("Redirect loop detected" in e for e in loop_errs))
            self.assertTrue(any("Broken redirect target" in e for e in loop_errs))

    def test_item2_license_sbom_and_provenance_audit(self) -> None:
        # Self-repo should have MIT + pinned attest-build-provenance in release.yml
        self_audit = gqg_profiles.audit_licenses_and_provenance(ROOT)
        self.assertEqual(self_audit["project_license"], "MIT")
        self.assertTrue(self_audit["provenance"]["attested_release_pipeline"])
        self.assertIn(".github/workflows/release.yml", self_audit["provenance"]["pinned_attestation_workflows"])

        # Temp repo with GPL dependency in package-lock.json and SBOM
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "LICENSE").write_text("Apache License Version 2.0\n", encoding="utf-8")
            (repo / "package-lock.json").write_text(
                json.dumps({"packages": {"": {"license": "Apache-2.0"}, "node_modules/gplpkg": {"license": "GPL-3.0"}, "node_modules/unk": {}}}),
                encoding="utf-8",
            )
            (repo / "sbom.json").write_text(
                json.dumps({"components": [{"name": "agpl-lib", "licenses": [{"license": {"id": "AGPL-3.0"}}]}]}),
                encoding="utf-8",
            )
            res = gqg_profiles.audit_licenses_and_provenance(repo)
            self.assertEqual(res["status"], "WARNING")
            self.assertEqual(res["project_license"], "Apache-2.0")
            self.assertTrue(any("GPL-3.0" in w for w in res["warnings"]))
            self.assertTrue(any("AGPL-3.0" in w for w in res["warnings"]))
            self.assertTrue(any("Unknown dependency license" in w for w in res["warnings"]))

    def test_item3_deep_gis_raster_scientific_and_desktop_mobile_validators(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # GIS: valid GeoJSON + ASCII Grid + GeoTIFF
            gis_ok = root / "gis_ok"
            gis_ok.mkdir()
            (gis_ok / "poly.geojson").write_text(
                json.dumps({"type": "Polygon", "coordinates": [[[30.0, 30.0], [31.0, 30.0], [31.0, 31.0], [30.0, 30.0]]]}),
                encoding="utf-8",
            )
            (gis_ok / "dem.asc").write_text("ncols 2\nnrows 2\nxllcorner 30\nyllcorner 30\ncellsize 1\nnodata_value -9999\n10 12\n14 -9999\n", encoding="utf-8")
            (gis_ok / "ortho.tif").write_bytes(_make_minimal_geotiff(with_geotags=True))
            r_ok = gqg_profiles._validate_domain_checks(gis_ok, ["gis"], [])
            self.assertEqual(r_ok[0], "PASS")

            # GIS: unclosed polygon ring fails
            gis_ring = root / "gis_ring"
            gis_ring.mkdir()
            (gis_ring / "bad.geojson").write_text(
                json.dumps({"type": "Polygon", "coordinates": [[[30.0, 30.0], [31.0, 30.0], [31.0, 31.0], [30.5, 30.5]]]}),
                encoding="utf-8",
            )
            self.assertEqual(gqg_profiles._validate_domain_checks(gis_ring, ["gis"], [])[0], "FAIL")

            # GIS: corrupt ASCII grid row count fails
            gis_asc = root / "gis_asc"
            gis_asc.mkdir()
            (gis_asc / "bad.asc").write_text("ncols 2\nnrows 2\ncellsize 1\n10 12\n", encoding="utf-8")
            self.assertEqual(gqg_profiles._validate_domain_checks(gis_asc, ["gis"], [])[0], "FAIL")

            # GIS: TIFF without GeoTIFF tags fails
            gis_tif = root / "gis_tif"
            gis_tif.mkdir()
            (gis_tif / "plain.tif").write_bytes(_make_minimal_geotiff(with_geotags=False))
            self.assertEqual(gqg_profiles._validate_domain_checks(gis_tif, ["gis"], [])[0], "FAIL")

            # Scientific: pass within tolerance, fail on unit mismatch & tolerance exceeded
            sci = root / "sci"
            sci.mkdir()
            (sci / "scientific-spec.json").write_text(
                json.dumps({"samples": [{"name": "vel", "expected": 9.81, "observed": 9.8101, "atol": 1e-3, "rtol": 1e-3, "expected_unit": "m/s2", "observed_unit": "m/s2"}]}),
                encoding="utf-8",
            )
            self.assertEqual(gqg_profiles._validate_domain_checks(sci, ["scientific-software"], [])[0], "PASS")
            (sci / "scientific-spec.json").write_text(
                json.dumps({"samples": [{"name": "vel", "expected": 9.81, "observed": 9.81, "expected_unit": "m/s2", "observed_unit": "ft/s2"}]}),
                encoding="utf-8",
            )
            self.assertEqual(gqg_profiles._validate_domain_checks(sci, ["scientific-software"], [])[0], "FAIL")

            # Desktop & Mobile manifests: valid and invalid
            dm = root / "dm"
            dm.mkdir()
            (dm / "Package.appxmanifest").write_text('<Package><Identity Name="Demo.App" Version="1.0.0.0"/></Package>\n', encoding="utf-8")
            (dm / "AndroidManifest.xml").write_text('<manifest package="org.demo.app"><application/></manifest>\n', encoding="utf-8")
            (dm / "tauri.conf.json").write_text(json.dumps({"identifier": "org.demo.tauri", "version": "1.0.0"}), encoding="utf-8")
            self.assertEqual(gqg_profiles._validate_domain_checks(dm, ["desktop", "mobile"], [])[0], "PASS")
            (dm / "AndroidManifest.xml").write_text("<manifest><broken", encoding="utf-8")
            self.assertEqual(gqg_profiles._validate_domain_checks(dm, ["mobile"], [])[0], "FAIL")

    def test_item4_formal_14_mode_contracts_and_enforcement(self) -> None:
        contracts = json.loads((ROOT / "modes" / "contracts.json").read_text(encoding="utf-8"))
        self.assertEqual(len(contracts["modes"]), 14)

        # Read-only mode MUST reject write
        denied = gqg.enforce_mode_contract(ROOT, "GQG Audit", "write")
        self.assertFalse(denied["allowed"])
        self.assertIn("allow_mutation=false", denied["reason"])

        # Mutating mode allows write and docs_sync
        ok_write = gqg.enforce_mode_contract(ROOT, "GQG Improve", "write")
        self.assertTrue(ok_write["allowed"])
        self.assertEqual(ok_write["contract"]["auto_docs_sync"], "sync_and_verify")

        # Unknown mode or disallowed action rejected
        self.assertFalse(gqg.enforce_mode_contract(ROOT, "GQG Unknown", "read")["allowed"])
        self.assertFalse(gqg.enforce_mode_contract(ROOT, "GQG Help", "docs_sync")["allowed"])

        # CLI subcommands smoke check
        self.assertEqual(gqg.main(["--skill-root", str(ROOT), "mode-check", "--mode", "GQG Audit", "--action", "read"]), 0)
        self.assertEqual(gqg.main(["--skill-root", str(ROOT), "mode-check", "--mode", "GQG Audit", "--action", "write"]), 1)
        self.assertEqual(gqg.main(["--skill-root", str(ROOT), "license-audit", "--repo", str(ROOT)]), 0)

    def test_item5_accuracy_benchmark_evidence_cache_and_execution_log(self) -> None:
        # 1. Accuracy benchmark on labeled positive+negative corpus
        bench = gqg_self_verifier.benchmark_evaluator_accuracy(ROOT)
        self.assertTrue(bench["passed"], bench)
        self.assertEqual(bench["false_positives"], 0)
        self.assertEqual(bench["false_negatives"], 0)
        self.assertEqual(bench["precision"], 1.0)
        self.assertEqual(bench["recall"], 1.0)
        self.assertGreaterEqual(bench["sample_size"], 9)

        # 2. Evidence cache hit when fingerprint matches & invalidation on drift
        import subprocess as _sp

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _sp.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
            _sp.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True, capture_output=True)
            _sp.run(["git", "config", "user.name", "T"], cwd=repo, check=True, capture_output=True)
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            _sp.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            _sp.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
            fp1 = gqg_self_verifier.compute_evidence_fingerprint(repo, ROOT)
            calls = {"n": 0}

            def _runner():
                calls["n"] += 1
                return {"ok": True, "call": calls["n"]}

            first = gqg_self_verifier.run_with_evidence_cache(repo, "gates", fp1, _runner)
            second = gqg_self_verifier.run_with_evidence_cache(repo, "gates", fp1, _runner)
            self.assertFalse(first["cache_hit"])
            self.assertTrue(second["cache_hit"])
            self.assertEqual(calls["n"], 1)

            # Mutate fingerprint -> cache invalidates and re-runs
            fp2 = {**fp1, "fingerprint": "different", "inputs": {**fp1["inputs"], "commit_sha": "deadbeef" * 5}}
            third = gqg_self_verifier.run_with_evidence_cache(repo, "gates", fp2, _runner)
            self.assertFalse(third["cache_hit"])
            self.assertEqual(calls["n"], 2)

            # 3. Persistent resumable execution log with secret redaction
            gqg_self_verifier.record_execution_step(
                repo, "P05", "PASS", "Verified token ghp_1234567890abcdefghij safely", files=["README.md"], duration_ms=42
            )
            log = gqg_self_verifier.read_execution_log(repo)
            self.assertEqual(log["last_step"], "P05")
            self.assertIn("[REDACTED]", log["entries"][-1]["summary"])
            self.assertNotIn("ghp_1234567890", log["entries"][-1]["summary"])

    def test_cross_host_packaging_manifests_and_installer_platforms(self) -> None:
        # Verify official multi-host manifests exist, parse cleanly, and carry required spec fields
        claude_plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(claude_plugin["name"], "github-quality-governance")
        claude_mkt = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(claude_mkt["plugins"][0]["name"], "github-quality-governance")
        cursor_plugin = json.loads((ROOT / ".cursor-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(cursor_plugin["rules"], "./adapters/cursor/gqg.mdc")
        gemini_ext = json.loads((ROOT / "gemini-extension.json").read_text(encoding="utf-8"))
        self.assertIn("github-quality-governance", gemini_ext["mcpServers"])
        root_mcp = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))
        self.assertIn("github-quality-governance", root_mcp["mcpServers"])
        opencode_cfg = json.loads((ROOT / "adapters" / "opencode" / "opencode.json").read_text(encoding="utf-8"))
        self.assertEqual(opencode_cfg["mcp"]["servers"]["github-quality-governance"]["type"], "local")
        kimi_cfg = json.loads((ROOT / "adapters" / "kimi" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(kimi_cfg["name"], "github-quality-governance")

        openai_yaml = (ROOT / "agents" / "openai.yaml").read_text(encoding="utf-8")
        self.assertIn("allow_implicit_invocation: true", openai_yaml)
        self.assertIn("$github-quality-governance", openai_yaml)
        self.assertTrue((ROOT / "assets" / "gqg-icon.svg").is_file())

        windsurf_md = (ROOT / "adapters" / "windsurf" / "gqg.md").read_text(encoding="utf-8")
        self.assertIn("trigger: model_decision", windsurf_md)
        copilot_inst = (ROOT / "adapters" / "github-copilot" / "gqg.instructions.md").read_text(encoding="utf-8")
        self.assertIn('applyTo: "**"', copilot_inst)

        # Verify new installer platform aliases resolve cleanly
        with tempfile.TemporaryDirectory() as tmp:
            for plat in ("qwen", "kimi", "devin", "deepseek"):
                dest = install.resolve_target_dir(plat, "project", project_root=Path(tmp))
                self.assertEqual(dest.name, "github-quality-governance")


if __name__ == "__main__":
    unittest.main()
