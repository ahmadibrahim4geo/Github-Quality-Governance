import tempfile
import unittest
import zipfile
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "installers"))
import gqg  # noqa: E402
import install  # noqa: E402


class TestInstallerAndDist(unittest.TestCase):
    def test_build_dist_and_verify_parity(self) -> None:
        build_res = gqg.build_dist(REPO_ROOT, verify=False)
        self.assertTrue(build_res["ok"], f"Build failed: {build_res.get('errors')}")
        verify_res = gqg.build_dist(REPO_ROOT, verify=True)
        self.assertTrue(verify_res["ok"], f"Verify failed: {verify_res.get('errors')}")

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
            up = install.install_skill(platform="claude", scope="project", project_root=proj, force=True)
            self.assertTrue(up["verified"])
            self.assertEqual(up["version"], (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip())
            self.assertIsNotNone(up["backup_path"])

            # Rollback restores 0.9.0 backup
            rb = install.rollback_skill(platform="claude", scope="project", project_root=proj)
            self.assertTrue(rb["rolled_back"])
            self.assertEqual(rb["version"], "0.9.0")

            # Uninstall removes only skill folder and preserves user file
            rm = install.uninstall_skill(platform="claude", scope="project", project_root=proj)
            self.assertTrue(rm["removed"])
            self.assertFalse(dest.exists())
            self.assertEqual((proj / "existing_user_file.txt").read_text(encoding="utf-8"), "keep-me")

    def test_offline_zip_install_and_bad_sha_rejection(self) -> None:
        build_res = gqg.build_dist(REPO_ROOT, verify=False)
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


if __name__ == "__main__":
    unittest.main()
