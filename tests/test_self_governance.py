import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import gqg  # noqa: E402
import gqg_self_verifier  # noqa: E402


def _git(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, env=env, check=True)


class TestSelfGovernance(unittest.TestCase):
    def test_q03_real_repo_passes_independent_self_check(self) -> None:
        res = gqg_self_verifier.run_independent_self_check(REPO_ROOT)
        self.assertTrue(res["ok"], f"Self-check failed: {res['errors']}")
        self.assertEqual(len(res["canaries"]), 3)
        self.assertTrue(all(c["passed"] for c in res["canaries"]))

    def test_q03_tampered_always_pass_candidate_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tampered = Path(tmp) / "tampered_gqg"
            shutil.copytree(REPO_ROOT, tampered, ignore=shutil.ignore_patterns(".git", "__pycache__", "dist"))
            # Replace scripts/gqg.py with a permissive stub that always exits 0
            (tampered / "scripts" / "gqg.py").write_text(
                "import json, sys\n"
                "print(json.dumps({'readiness_status': 'READY FOR PUSH', 'ok': True}))\n"
                "sys.exit(0)\n",
                encoding="utf-8",
            )
            res = gqg_self_verifier.verify_candidate_rejects_broken_fixtures(tampered)
            self.assertFalse(res["ok"])
            self.assertGreaterEqual(len(res["errors"]), 3)

    def test_q10_evidence_invalidated_on_commit_or_dependency_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _git(["git", "init", "-b", "main"], root)
            _git(["git", "config", "user.email", "t@example.com"], root)
            _git(["git", "config", "user.name", "T"], root)
            (root / "requirements.txt").write_text("requests==2.32.0\n", encoding="utf-8")
            _git(["git", "add", "."], root)
            _git(["git", "commit", "-m", "init"], root)

            fp1 = gqg_self_verifier.compute_evidence_fingerprint(root, REPO_ROOT)
            self.assertTrue(gqg_self_verifier.validate_cached_evidence(fp1, fp1)["valid"])

            # Modify dependency manifest -> invalidates prior evidence
            (root / "requirements.txt").write_text("requests==2.32.3\n", encoding="utf-8")
            fp2 = gqg_self_verifier.compute_evidence_fingerprint(root, REPO_ROOT)
            val_dep = gqg_self_verifier.validate_cached_evidence(fp1, fp2)
            self.assertFalse(val_dep["valid"])
            self.assertTrue(any("dirty_digest" in r or "dependency_manifests" in r for r in val_dep["reasons"]))

            # Commit -> commit_sha changes, still invalidated vs fp1
            _git(["git", "add", "."], root)
            _git(["git", "commit", "-m", "bump req"], root)
            fp3 = gqg_self_verifier.compute_evidence_fingerprint(root, REPO_ROOT)
            val_commit = gqg_self_verifier.validate_cached_evidence(fp1, fp3)
            self.assertFalse(val_commit["valid"])
            self.assertIn("Changed input: commit_sha", val_commit["reasons"])

            # Content changes must invalidate cached evidence even with identical Git status paths.
            py_file = root / "fixture.py"
            py_file.write_text("x = 1\n", encoding="utf-8")
            first_dirty = gqg_self_verifier.compute_evidence_fingerprint(root, REPO_ROOT)
            py_file.write_text("x = 2\n", encoding="utf-8")
            second_dirty = gqg_self_verifier.compute_evidence_fingerprint(root, REPO_ROOT)
            self.assertFalse(gqg_self_verifier.validate_cached_evidence(first_dirty, second_dirty)["valid"])
            _git(["git", "add", "fixture.py"], root)
            first_staged = gqg_self_verifier.compute_evidence_fingerprint(root, REPO_ROOT)
            py_file.write_text("x = 3\n", encoding="utf-8")
            _git(["git", "add", "fixture.py"], root)
            second_staged = gqg_self_verifier.compute_evidence_fingerprint(root, REPO_ROOT)
            self.assertFalse(gqg_self_verifier.validate_cached_evidence(first_staged, second_staged)["valid"])

    def test_q10_missing_or_unexplained_evidence_fingerprints_fail_closed(self) -> None:
        self.assertFalse(gqg_self_verifier.validate_cached_evidence({}, {})["valid"])
        result = gqg_self_verifier.validate_cached_evidence({"fingerprint": "a"}, {"fingerprint": "b"})
        self.assertEqual(result, {"valid": False, "reasons": ["Fingerprint mismatch"]})

    def test_q03_missing_candidate_cannot_approve_itself(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            outcome = gqg_self_verifier.verify_candidate_rejects_broken_fixtures(Path(tmp))
            self.assertFalse(outcome["ok"])
            self.assertIn("Candidate missing", outcome["errors"][0])

    def test_q11_q12_offline_bare_repo_multi_ref_preflight(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bare = Path(tmp) / "remote.git"
            work = Path(tmp) / "work"
            _git(["git", "init", "--bare", str(bare)], Path(tmp))
            _git(["git", "clone", str(bare), str(work)], Path(tmp))
            _git(["git", "checkout", "-b", "main"], work)
            _git(["git", "config", "user.email", "t@example.com"], work)
            _git(["git", "config", "user.name", "T"], work)

            (work / "README.md").write_text("# Bare Push Test\n", encoding="utf-8")
            (work / "docs").mkdir()
            (work / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>App</title></head><body>OK</body></html>\n',
                encoding="utf-8",
            )
            (work / "tests").mkdir()
            (work / "tests" / "test_ok.py").write_text(
                "import subprocess\nimport unittest\nclass T(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        subject = subprocess.check_output(['git', 'log', '-1', '--format=%s'], text=True).strip()\n"
                "        self.assertEqual(subject, 'good commit')\n",
                encoding="utf-8",
            )
            _git(["git", "add", "."], work)
            _git(["git", "commit", "-m", "good commit"], work)

            # Good commit passes preflight and pushes to bare repo offline
            pre_good = gqg.run_preflight(work, REPO_ROOT, commits=["main"])
            self.assertTrue(pre_good["ok"], f"Good preflight failed: {pre_good}")
            _git(["git", "push", "-u", "origin", "main"], work)

            # Create bad branch with unverified/failing test -> multi-ref preflight rejects culprit
            _git(["git", "checkout", "-b", "bad-branch"], work)
            (work / "tests" / "test_ok.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertEqual(1, 2)\n",
                encoding="utf-8",
            )
            _git(["git", "add", "."], work)
            _git(["git", "commit", "-m", "bad commit"], work)

            pre_multi = gqg.run_preflight(work, REPO_ROOT, commits=["main", "bad-branch"])
            self.assertFalse(pre_multi["ok"])
            by_ref = {c["ref"]: c for c in pre_multi["commits"]}
            self.assertTrue(by_ref["main"]["ok"])
            self.assertFalse(by_ref["bad-branch"]["ok"])


if __name__ == "__main__":
    unittest.main()
