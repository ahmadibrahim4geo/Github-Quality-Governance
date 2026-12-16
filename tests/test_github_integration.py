import io
import hashlib
import json
import tempfile
import unittest
from unittest import mock
import urllib.error
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import gqg_github  # noqa: E402


class TestGitHubIntegration(unittest.TestCase):
    def test_q13_stale_commit_passing_run_does_not_pass_target_sha(self) -> None:
        runs = [
            {"id": 100, "name": "CI", "head_sha": "oldoldold111", "status": "completed", "conclusion": "success"},
        ]
        res = gqg_github.evaluate_g10_remote_ci("newtargetsha222", runs)
        self.assertEqual(res["status"], "PENDING VERIFICATION")
        self.assertEqual(res["stale_sha_runs_ignored"], 1)

        runs_with_target = runs + [
            {"id": 101, "name": "CI", "head_sha": "newtargetsha222", "status": "completed", "conclusion": "success"},
        ]
        res_ok = gqg_github.evaluate_g10_remote_ci("newtargetsha222", runs_with_target, required_workflows=["CI"])
        self.assertEqual(res_ok["status"], "PASS")
        current = {**runs_with_target[-1], "run_attempt": 2}
        for conclusion in ("skipped", "neutral", "failure"):
            res = gqg_github.evaluate_g10_remote_ci(
                "newtargetsha222", [{**current, "conclusion": conclusion}, *runs_with_target], ["CI"],
            )
            self.assertEqual(res["status"], "FAIL")
        current["status"] = "queued"
        result = gqg_github.evaluate_g10_remote_ci("newtargetsha222", [*runs_with_target, current], ["CI"])
        self.assertEqual(result["status"], "PENDING VERIFICATION")

    def test_q14_network_rate_limit_and_permission_errors_diagnosed_honestly(self) -> None:
        def _raise_403(*args, **kwargs):
            raise urllib.error.HTTPError("https://api.github.com/x", 403, "rate limit exceeded", {}, None)

        def _raise_offline(*args, **kwargs):
            raise OSError("Network unreachable")

        # Temporarily bypass gh CLI if present by testing REST opener paths via monkeypatch on shutil.which
        import shutil
        orig_which = shutil.which
        shutil.which = lambda _: None
        try:
            rl = gqg_github.fetch_github_json("repos/a/b/actions/runs", opener=_raise_403)
            self.assertFalse(rl["ok"])
            self.assertEqual(rl["error_kind"], "rate_limit_or_permission")

            off = gqg_github.fetch_github_json("repos/a/b/actions/runs", opener=_raise_offline)
            self.assertFalse(off["ok"])
            self.assertEqual(off["error_kind"], "network_offline_or_service")
        finally:
            shutil.which = orig_which

    def test_q15_g12_post_release_detects_missing_or_mismatched_asset(self) -> None:
        expected = {"pkg.zip": "a" * 64, "SHA256SUMS": "b" * 64}
        bad_release = {
            "html_url": "https://github.com/org/repo/releases/tag/v1.0.1",
            "assets": [{"name": "pkg.zip", "sha256": "c" * 64}],
        }
        res = gqg_github.evaluate_g12_post_release(bad_release, expected)
        self.assertEqual(res["status"], "FAIL")
        self.assertEqual(len(res["errors"]), 2)

        good_release = {
            "html_url": "https://github.com/org/repo/releases/tag/v1.0.1",
            "assets": [
                {"name": "pkg.zip", "digest": "sha256:" + "a" * 64},
                {"name": "SHA256SUMS", "digest": "sha256:" + "b" * 64},
            ],
        }
        res_ok = gqg_github.evaluate_g12_post_release(good_release, expected)
        self.assertEqual(res_ok["status"], "PASS")
        good_release["assets"][0].pop("digest")
        self.assertEqual(gqg_github.evaluate_g12_post_release(good_release, expected)["status"], "FAIL")
        self.assertEqual(gqg_github.evaluate_g12_post_release(good_release, {})["status"], "FAIL")

    def test_q16_dependabot_pr_base_branch_drift_detected(self) -> None:
        pr = {"base": {"sha": "base_old_111"}, "head": {"sha": "dep_head_222"}}
        drift = gqg_github.check_dependabot_pr_drift(pr, current_base_sha="base_new_333")
        self.assertFalse(drift["ready_to_merge"])
        self.assertIn("Base branch moved", drift["reason"])

        aligned = gqg_github.check_dependabot_pr_drift(pr, current_base_sha="base_old_111")
        self.assertTrue(aligned["ready_to_merge"])

    def test_q15_g12_downloads_and_hashes_actual_asset_bytes(self) -> None:
        expected = hashlib.sha256(b"verified package").hexdigest()
        assets = {"gqg.zip": expected}
        release = {"tag_name": "v1.1.0", "assets": [{"name": "gqg.zip", "digest": "sha256:" + expected}]}
        for content, status in [(b"verified package", "PASS"), (b"wrong bytes", "FAIL"), (None, "FAIL")]:
            def download(command, **_kwargs):
                if content is not None:
                    (Path(command[command.index("--dir") + 1]) / "gqg.zip").write_bytes(content)

            with self.subTest(status=status), mock.patch.object(gqg_github, "fetch_github_json", return_value={"ok": True, "data": release}):
                with mock.patch.object(gqg_github.shutil, "which", return_value="gh"), mock.patch.object(gqg_github.subprocess, "run", side_effect=download):
                    result = gqg_github.verify_release_downloads("org/repo", "v1.1.0", assets)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["downloaded_checksums_verified"], status == "PASS")

    def test_q20_regression_record_creation(self) -> None:
        rec = gqg_github.build_regression_record(
            failure_id="CI-42",
            commit_sha="deadbeef",
            log_excerpt="AssertionError: expected 200 got 500",
            repro_command="python -m unittest tests/test_api.py",
        )
        self.assertEqual(rec["status"], "OPEN_LOCAL_REGRESSION")
        self.assertEqual(rec["commit_sha"], "deadbeef")


if __name__ == "__main__":
    unittest.main()
