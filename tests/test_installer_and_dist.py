import tempfile
import unittest
from unittest import mock
import zipfile
import shutil
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "installers"))
import gqg  # noqa: E402
import install  # noqa: E402


class TestInstallerAndDist(unittest.TestCase):
    def test_build_dist_and_verify_parity(self) -> None:
        verify_res = gqg.build_dist(REPO_ROOT, verify=True)
        self.assertTrue(verify_res["ok"], f"Verify failed: {verify_res.get('errors')}")
        self.assertTrue(verify_res["content_parity"])
        self.assertTrue(verify_res["archive_byte_parity"])
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            shutil.copytree(REPO_ROOT, source, ignore=shutil.ignore_patterns(".git", ".gqg", "dist", "__pycache__"))
            build_res = gqg.build_dist(source, verify=False)
            self.assertTrue(build_res["ok"], f"Build failed: {build_res.get('errors')}")
            self.assertTrue(build_res["content_parity"])
            self.assertTrue(build_res["archive_byte_parity"])
            # Cross-OS / cross-zlib content and manifest parity is exact across all Python/zlib runtimes
            self.assertEqual(build_res["manifest_sha256"], verify_res["manifest_sha256"])
            with zipfile.ZipFile(build_res["archive"], "r") as zf:
                self.assertTrue(all(info.create_system == 3 for info in zf.infolist()))
            for relative in ("installers/install.ps1", "scripts/quality-check.ps1", "docs/index.html", "docs/styles.css", "docs/assets/site.js"):
                path = source / relative
                path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            self.assertTrue(gqg.build_dist(source, verify=True)["ok"])
            rebuilt = gqg.build_dist(source, verify=False)
            # Rebuilding on the same runtime is strictly archive-byte identical even after CRLF/LF changes
            self.assertEqual(rebuilt["archive_sha256"], build_res["archive_sha256"])

    def test_project_install_upgrade_rollback_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "target_repo"
            proj.mkdir()
            (proj / "existing_user_file.txt").write_text("keep-me", encoding="utf-8")

            # Initial install
            res = install.install_skill(platform="claude", scope="project", project_root=proj)
            self.assertTrue(res["verified"])
            dest = Path(res["path"])
            self.assertTrue((dest / "SKILL.md").exists())

            # Refuses overwrite without force
            with self.assertRaises(FileExistsError):
                install.install_skill(platform="claude", scope="project", project_root=proj, force=False)

            # Mutate installed VERSION to simulate older version, then upgrade with force -> creates backup
            (dest / "VERSION").write_text("0.9.0\n", encoding="utf-8")
            (dest / "user-notes.txt").write_text("preserve during rollback", encoding="utf-8")
            up = install.install_skill(platform="claude", scope="project", project_root=proj, force=True)
            self.assertTrue(up["verified"])
            self.assertEqual(up["version"], (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip())
            self.assertIsNotNone(up["backup_path"])

            # Rollback restores 0.9.0 backup
            rb = install.rollback_skill(platform="claude", scope="project", project_root=proj)
            self.assertTrue(rb["rolled_back"])
            self.assertEqual(rb["version"], "0.9.0")
            self.assertEqual((dest / "user-notes.txt").read_text(encoding="utf-8"), "preserve during rollback")

            # Uninstall removes only skill folder and preserves user file
            rm = install.uninstall_skill(platform="claude", scope="project", project_root=proj)
            self.assertTrue(rm["removed"])
            self.assertFalse(dest.exists())
            self.assertEqual((proj / "existing_user_file.txt").read_text(encoding="utf-8"), "keep-me")

    def test_offline_zip_install_and_bad_sha_rejection(self) -> None:
        build_res = gqg.build_dist(REPO_ROOT, verify=True)
        self.assertTrue(build_res["ok"], build_res["errors"])
        zip_path = Path(build_res["archive"])
        good_sha = build_res["archive_sha256"]

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "offline_repo"
            proj.mkdir()
            res = install.install_skill(
                platform="agents",
                scope="project",
                project_root=proj,
                from_zip=zip_path,
                expected_sha256=good_sha,
            )
            self.assertTrue(res["verified"])

            with self.assertRaises(ValueError):
                install.install_skill(
                    platform="cursor",
                    scope="project",
                    project_root=proj,
                    from_zip=zip_path,
                    expected_sha256="0" * 64,
                )

    def test_zip_path_traversal_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_zip = Path(tmp) / "evil.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("../../outside.txt", "evil")
            proj = Path(tmp) / "repo"
            proj.mkdir()
            with self.assertRaises(ValueError):
                install.install_skill(platform="agents", scope="project", project_root=proj, from_zip=bad_zip)

    def test_p0_02_empty_manifest_and_empty_checksums_fail(self) -> None:
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp) / "gqg_copy"
            shutil.copytree(REPO_ROOT, clone, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            gqg.build_dist(clone, verify=False)
            (clone / "dist" / "manifest.json").write_text("{}\n", encoding="utf-8")
            (clone / "dist" / "SHA256SUMS").write_text("", encoding="utf-8")
            res = gqg.build_dist(clone, verify=True)
            self.assertFalse(res["ok"])
            self.assertGreaterEqual(len(res["errors"]), 2)

            (clone / "dist" / f"github-quality-governance-{gqg.get_gqg_version(clone)}.zip").write_bytes(b"not-a-zip")
            res_corrupt = gqg.build_dist(clone, verify=True)
            self.assertFalse(res_corrupt["ok"])

    def test_p0_04_failed_forced_upgrade_preserves_existing_install(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "target_repo"
            proj.mkdir()
            res = install.install_skill(platform="agents", scope="project", project_root=proj)
            self.assertTrue(res["verified"])
            dest = Path(res["path"])
            marker = dest / "SKILL.md"
            original_content = marker.read_text(encoding="utf-8")

            with self.assertRaises(FileNotFoundError):
                install.install_skill(
                    platform="agents",
                    scope="project",
                    project_root=proj,
                    from_zip=Path(tmp) / "missing.zip",
                    force=True,
                )
            self.assertTrue(dest.exists())
            self.assertEqual(marker.read_text(encoding="utf-8"), original_content)

            rename = Path.rename

            def fail_after_backup(path, target):
                if path.parent.name.startswith(".gqg-stage-"):
                    raise OSError("simulated swap failure")
                return rename(path, target)

            with mock.patch.object(Path, "rename", autospec=True, side_effect=fail_after_backup):
                with self.assertRaisesRegex(OSError, "simulated swap failure"):
                    install.install_skill(platform="agents", scope="project", project_root=proj, force=True)
            self.assertEqual(marker.read_text(encoding="utf-8"), original_content)

            # Q09: Corrupt ZIP archive during forced upgrade also preserves existing working install
            corrupt_zip = Path(tmp) / "corrupt.zip"
            corrupt_zip.write_bytes(b"PK-corrupted-bytes")
            with self.assertRaises(zipfile.BadZipFile):
                install.install_skill(
                    platform="agents",
                    scope="project",
                    project_root=proj,
                    from_zip=corrupt_zip,
                    force=True,
                )
            self.assertTrue(dest.exists())
            self.assertEqual(marker.read_text(encoding="utf-8"), original_content)


if __name__ == "__main__":
    unittest.main()
