#!/usr/bin/env python3
"""Tests for GQG v1.4.0 Structured PR Workflow engine, templates, and CLI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import gqg  # noqa: E402
import gqg_pr  # noqa: E402


def _git(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, env=env, check=True)


def _init_repo(
    root: Path,
    *,
    pr_config: dict | None = None,
    with_bare_remote: bool = False,
    with_workflow: bool = False,
    with_templates: bool = False,
) -> Path:
    repo = root / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(["git", "init", "-b", "main"], repo)
    _git(["git", "config", "user.email", "dev@example.com"], repo)
    _git(["git", "config", "user.name", "GQG Dev"], repo)
    (repo / "README.md").write_text("# Sample Project\n\nVerified sample repository.\n", encoding="utf-8")
    (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_app.py").write_text(
        "import unittest\nfrom app import add\n\nclass T(unittest.TestCase):\n"
        "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
        encoding="utf-8",
    )
    if pr_config is not None:
        (repo / ".gqg.json").write_text(json.dumps(pr_config, indent=2) + "\n", encoding="utf-8")
    if with_templates:
        result = gqg_pr.scaffold_github_templates(repo, ROOT)
        if not result["ok"]:
            raise AssertionError(result)
    if with_workflow:
        wf = repo / ".github" / "workflows"
        wf.mkdir(parents=True, exist_ok=True)
        (wf / "ci.yml").write_text(
            "name: CI\non: [push, pull_request]\npermissions:\n  contents: read\n"
            "concurrency:\n  group: ci-${{ github.ref }}\n  cancel-in-progress: true\n"
            "jobs:\n  test:\n    runs-on: ubuntu-latest\n    timeout-minutes: 10\n"
            "    steps:\n      - run: python -m unittest discover -s tests\n",
            encoding="utf-8",
        )
    _git(["git", "add", "."], repo)
    _git(["git", "commit", "-m", "chore: initial commit"], repo)

    if with_bare_remote:
        bare = root / "origin.git"
        _git(["git", "init", "--bare", str(bare)], root)
        _git(["git", "remote", "add", "origin", str(bare)], repo)
        _git(["git", "push", "-u", "origin", "main"], repo)
    return repo


class TestPrConfigAndAudit(unittest.TestCase):
    def test_config_defaults_backward_compatible_and_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            default_cfg = gqg_pr.load_pr_config(repo)
            self.assertFalse(default_cfg["configured"])
            self.assertEqual(default_cfg["strategy"], "auto")
            self.assertEqual(default_cfg["merge_strategy"], "merge")

            # Malformed JSON falls back cleanly
            (repo / ".gqg.json").write_text("{bad json", encoding="utf-8")
            self.assertEqual(gqg_pr.load_pr_config(repo)["strategy"], "auto")

            # Explicit pr_first overrides
            (repo / ".gqg.json").write_text(
                json.dumps({
                    "pr_workflow": {
                        "strategy": "pr_first",
                        "default_branch": "main",
                        "allowed_branch_prefixes": ["feat/", "fix/"],
                        "require_linked_issue": False,
                        "merge_strategy": "squash",
                        "delete_branch_after_merge": False,
                    }
                }),
                encoding="utf-8",
            )
            cfg = gqg_pr.load_pr_config(repo)
            self.assertTrue(cfg["configured"])
            self.assertEqual(cfg["strategy"], "pr_first")
            self.assertEqual(cfg["allowed_branch_prefixes"], ["feat/", "fix/"])
            self.assertFalse(cfg["require_linked_issue"])
            self.assertEqual(cfg["merge_strategy"], "squash")
            self.assertFalse(cfg["delete_branch_after_merge"])

    def test_audit_detects_missing_templates_main_branch_and_bad_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Non-git directory fails
            non_git = Path(tmp) / "plain"
            non_git.mkdir()
            self.assertFalse(gqg_pr.audit_pr_readiness(non_git)["ok"])

            # pr_first repo on main without templates fails
            repo = _init_repo(Path(tmp), pr_config={"pr_workflow": {"strategy": "pr_first"}})
            aud = gqg_pr.audit_pr_readiness(repo)
            self.assertEqual(aud["status"], "FAIL")
            self.assertFalse(aud["ok"])
            self.assertTrue(aud["on_default_branch"])
            self.assertEqual(
                set(aud["templates"]["missing"]),
                {
                    ".github/PULL_REQUEST_TEMPLATE.md",
                    ".github/ISSUE_TEMPLATE/bug-report.yml",
                    ".github/ISSUE_TEMPLATE/config.yml",
                },
            )
            self.assertTrue(any("pr_first" in e for e in aud["errors"]))

            # Bad branch prefix fails under pr_first
            _git(["git", "checkout", "-b", "bad-branch-name"], repo)
            aud_bad = gqg_pr.audit_pr_readiness(repo)
            self.assertFalse(aud_bad["ok"])
            self.assertFalse(aud_bad["branch_prefix_valid"])
            self.assertTrue(any("bad-branch-name" in e for e in aud_bad["errors"]))

            # Valid prefix + scaffolded templates -> PASS
            _git(["git", "checkout", "-b", "feat/valid-topic"], repo)
            gqg_pr.scaffold_github_templates(repo, ROOT)
            aud_ok = gqg_pr.audit_pr_readiness(repo)
            self.assertEqual(aud_ok["status"], "PASS", aud_ok)
            self.assertTrue(aud_ok["ok"])
            self.assertTrue(aud_ok["branch_prefix_valid"])

    def test_audit_auto_strategy_and_remote_protection_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp))
            aud = gqg_pr.audit_pr_readiness(repo)
            self.assertEqual(aud["status"], "WARNING")
            self.assertTrue(aud["ok"])

            # Bad prefix under auto warns instead of failing
            _git(["git", "checkout", "-b", "misc-work"], repo)
            aud_w = gqg_pr.audit_pr_readiness(repo)
            self.assertEqual(aud_w["status"], "WARNING")
            self.assertTrue(aud_w["ok"])

            # Remote protection checks (no remote, active ruleset, legacy protection, unprotected 404, error)
            self.assertEqual(
                gqg_pr.audit_pr_readiness(repo, check_remote=True)["branch_protection"]["status"],
                "NOT APPLICABLE",
            )
            _git(["git", "remote", "add", "origin", "https://github.com/owner/demo.git"], repo)
            with mock.patch(
                "gqg_pr.gqg_github.fetch_github_json",
                return_value={"ok": True, "data": [{"name": "Protect main", "enforcement": "active"}]},
            ):
                rs_res = gqg_pr.audit_pr_readiness(repo, check_remote=True)
                self.assertEqual(rs_res["branch_protection"]["source"], "rulesets")
                self.assertTrue(rs_res["branch_protection"]["protected"])
            with mock.patch(
                "gqg_pr.gqg_github.fetch_github_json",
                side_effect=[{"ok": True, "data": []}, {"ok": True, "data": {"required_status_checks": {}}}],
            ):
                bp_res = gqg_pr.audit_pr_readiness(repo, check_remote=True)
                self.assertEqual(bp_res["branch_protection"]["source"], "branch_protection")
            with mock.patch(
                "gqg_pr.gqg_github.fetch_github_json",
                side_effect=[{"ok": True, "data": []}, {"ok": False, "http_status": 404, "detail": "Not Found"}],
            ):
                unp = gqg_pr.audit_pr_readiness(repo, check_remote=True)
                self.assertEqual(unp["branch_protection"]["status"], "WARNING")
            with mock.patch(
                "gqg_pr.gqg_github.fetch_github_json",
                side_effect=[{"ok": False, "error_kind": "network"}, {"ok": False, "error_kind": "network"}],
            ):
                blk = gqg_pr.audit_pr_readiness(repo, check_remote=True)
                self.assertEqual(blk["branch_protection"]["status"], "BLOCKED")


class TestPrScaffoldAndTemplates(unittest.TestCase):
    def test_scaffold_creates_valid_yaml_respects_no_overwrite_and_bilingual_force(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(
                Path(tmp),
                pr_config={"docs": {"base_url": "https://example.org/docs"}},
            )
            _git(["git", "remote", "add", "origin", "https://github.com/acme/demo.git"], repo)

            res1 = gqg_pr.scaffold_github_templates(repo, ROOT)
            self.assertTrue(res1["ok"], res1)
            self.assertEqual(len(res1["created"]), 4)
            self.assertEqual(res1["skipped"], [])

            bug_yml = (repo / ".github" / "ISSUE_TEMPLATE" / "bug-report.yml").read_text(encoding="utf-8")
            cfg_yml = (repo / ".github" / "ISSUE_TEMPLATE" / "config.yml").read_text(encoding="utf-8")
            self.assertIn("https://example.org/docs", cfg_yml)
            self.assertIn("https://github.com/acme/demo/blob/main/SECURITY.md", cfg_yml)
            ok_bug, err_bug = gqg_pr._validate_yaml_content(bug_yml)
            ok_cfg, err_cfg = gqg_pr._validate_yaml_content(cfg_yml)
            self.assertTrue(ok_bug, err_bug)
            self.assertTrue(ok_cfg, err_cfg)

            # Custom edit is preserved without --force
            pr_tpl = repo / ".github" / "PULL_REQUEST_TEMPLATE.md"
            pr_tpl.write_text("# Custom PR Template\n", encoding="utf-8")
            res2 = gqg_pr.scaffold_github_templates(repo, ROOT, bilingual="ar", force=False)
            self.assertTrue(res2["ok"])
            self.assertIn(".github/PULL_REQUEST_TEMPLATE.md", res2["skipped"])
            self.assertEqual(pr_tpl.read_text(encoding="utf-8"), "# Custom PR Template\n")

            # --force with --bilingual ar overwrites with bilingual template
            res3 = gqg_pr.scaffold_github_templates(repo, ROOT, bilingual="ar", force=True)
            self.assertTrue(res3["ok"])
            self.assertIn(".github/PULL_REQUEST_TEMPLATE.md", res3["updated"])
            self.assertRegex(pr_tpl.read_text(encoding="utf-8"), r"[\u0600-\u06FF]")

            # Missing template directory fails cleanly
            bad_res = gqg_pr.scaffold_github_templates(repo, Path(tmp))
            self.assertFalse(bad_res["ok"])

    def test_validate_skill_allows_bilingual_github_template_but_blocks_regular_templates(self) -> None:
        # Canonical repo with templates/github/PULL_REQUEST_TEMPLATE.ar-en.md passes strict validation
        res = gqg.validate_skill(ROOT, strict=True)
        self.assertTrue(res["valid"], res["errors"])

        # Regular template file containing Arabic MUST still fail validate_skill
        import shutil

        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp) / "clone"
            shutil.copytree(ROOT, clone, ignore=shutil.ignore_patterns(".git", "__pycache__", "dist", ".venv"))
            (clone / "templates" / "bad-arabic.md").write_text("# \u0645\u062e\u0627\u0644\u0641\u0629\n", encoding="utf-8")
            bad_val = gqg.validate_skill(clone, strict=True)
            self.assertFalse(bad_val["valid"])
            self.assertTrue(any("bad-arabic.md" in e for e in bad_val["errors"]))


class TestPrStartVerifyCreateMerge(unittest.TestCase):
    def test_start_rejects_dirty_and_invalid_inputs_and_creates_branch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp), with_bare_remote=True)

            # Invalid branch type / slug
            self.assertFalse(gqg_pr.start_pr_branch(repo, branch_type="invalid", slug="ok")["ok"])
            self.assertFalse(gqg_pr.start_pr_branch(repo, branch_type="fix", slug="Bad Slug!")["ok"])

            # Dirty working tree rejected
            (repo / "dirty.txt").write_text("wip\n", encoding="utf-8")
            dirty_res = gqg_pr.start_pr_branch(repo, branch_type="fix", slug="sample-bug")
            self.assertFalse(dirty_res["ok"])
            self.assertTrue(any("dirty" in e.lower() for e in dirty_res["errors"]))
            (repo / "dirty.txt").unlink()

            # Remote issue creation defaults to DRY_RUN without --authorized --execute
            dry = gqg_pr.start_pr_branch(repo, branch_type="fix", slug="sample-bug", issue_title="Fix bug")
            self.assertEqual(dry["status"], "DRY_RUN")
            self.assertFalse(dry["executed"])

            # Authorized execute with mocked gh issue create
            real_run = gqg_pr._run_cmd

            def _side_effect(cmd, cwd, timeout=120):
                if cmd[0] == "gh":
                    return 0, "https://github.com/acme/demo/issues/42\n", ""
                return real_run(cmd, cwd, timeout=timeout)

            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", side_effect=_side_effect):
                started = gqg_pr.start_pr_branch(
                    repo,
                    branch_type="fix",
                    slug="sample-bug",
                    issue_title="Fix bug",
                    authorized=True,
                    execute=True,
                )
                self.assertTrue(started["ok"], started)
                self.assertEqual(started["branch"], "fix/sample-bug")
                self.assertEqual(started["issue_number"], 42)

            # Missing gh returns BLOCKED for remote issue creation
            _git(["git", "checkout", "main"], repo)
            with mock.patch("gqg_pr._which", return_value=None):
                no_gh = gqg_pr.start_pr_branch(
                    repo, branch_type="feat", slug="next", issue_title="New", authorized=True, execute=True
                )
                self.assertEqual(no_gh["status"], "BLOCKED")

    def test_verify_rejects_main_empty_secret_and_bad_docs_then_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp), pr_config={"pr_workflow": {"strategy": "pr_first"}}, with_templates=True)

            # On main -> FAIL
            v_main = gqg_pr.verify_pr_branch(repo, ROOT)
            self.assertFalse(v_main["ok"])
            self.assertTrue(any("default branch" in e for e in v_main["errors"]))

            # On fix/sample-bug with 0 new commits -> FAIL (Anti-Spam guard)
            _git(["git", "checkout", "-b", "fix/sample-bug"], repo)
            v_empty = gqg_pr.verify_pr_branch(repo, ROOT)
            self.assertFalse(v_empty["ok"])
            self.assertTrue(any("No new commits" in e for e in v_empty["errors"]))

            # Commit with leaked secret -> FAIL
            fake_key = "AKIA" + "1234567890ABCDEF"
            (repo / "secret.txt").write_text(f"KEY={fake_key}\n", encoding="utf-8")
            _git(["git", "add", "."], repo)
            _git(["git", "commit", "-m", "bad: accidental key"], repo)
            v_sec = gqg_pr.verify_pr_branch(repo, ROOT, run_preflight=False)
            self.assertFalse(v_sec["ok"])
            self.assertTrue(any("Security scan failed" in e for e in v_sec["errors"]))

            # Remove secret, add broken HTML link -> docs verify fails
            (repo / "secret.txt").unlink()
            (repo / "docs").mkdir()
            (repo / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en"><head><title>D</title></head><body><a href="missing.html">Bad</a></body></html>\n',
                encoding="utf-8",
            )
            _git(["git", "add", "-A"], repo)
            _git(["git", "commit", "-m", "docs: broken link"], repo)
            v_docs = gqg_pr.verify_pr_branch(repo, ROOT, run_preflight=False)
            self.assertFalse(v_docs["ok"])
            self.assertTrue(any("docs verify" in e for e in v_docs["errors"]))

            # Fix HTML link and add real code change -> PASS with full preflight
            (repo / "docs" / "index.html").write_text(
                '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Sample</title></head><body><h1>Sample</h1></body></html>\n',
                encoding="utf-8",
            )
            (repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return int(a + b)\n", encoding="utf-8")
            _git(["git", "add", "-A"], repo)
            _git(["git", "commit", "-m", "fix: ensure int return and valid docs"], repo)

            v_ok = gqg_pr.verify_pr_branch(repo, ROOT)
            self.assertTrue(v_ok["ok"], v_ok)
            self.assertEqual(v_ok["status"], "PASS")
            self.assertEqual(v_ok["preflight"]["status"], "PASS")
            self.assertTrue(v_ok["commits"])
            self.assertIn("Head Commit SHA", v_ok["suggested_body"])

    def test_create_pr_dry_run_guards_and_authorized_execute(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(
                Path(tmp),
                pr_config={"pr_workflow": {"strategy": "pr_first", "require_linked_issue": True}},
                with_bare_remote=True,
                with_templates=True,
            )
            gqg_pr.start_pr_branch(repo, branch_type="feat", slug="add-sub")
            (repo / "app.py").write_text(
                "def add(a: int, b: int) -> int:\n    return a + b\n\ndef sub(a: int, b: int) -> int:\n    return a - b\n",
                encoding="utf-8",
            )
            _git(["git", "add", "."], repo)
            _git(["git", "commit", "-m", "feat: add sub helper"], repo)

            # Empty title rejected
            self.assertFalse(gqg_pr.create_pr(repo, ROOT, title="  ")["ok"])

            # Missing linked issue rejected when require_linked_issue=True
            no_issue = gqg_pr.create_pr(repo, ROOT, title="feat: add sub helper")
            self.assertFalse(no_issue["ok"])
            self.assertTrue(any("Linked issue required" in e for e in no_issue["errors"]))

            # Without --authorized --execute -> DRY_RUN, zero network calls
            dry = gqg_pr.create_pr(repo, ROOT, title="feat: add sub helper", closes=17, draft=True)
            self.assertTrue(dry["ok"], dry)
            self.assertEqual(dry["status"], "DRY_RUN")
            self.assertFalse(dry["executed"])
            self.assertIn("Closes #17", dry["pr_body"])
            self.assertIn("--draft", dry["planned_commands"][1])

            # With --authorized --execute + mocked gh -> pushes to bare remote and creates PR
            real_run = gqg_pr._run_cmd

            def _mock_gh(cmd, cwd, timeout=120):
                if cmd[0] == "gh":
                    return 0, "https://github.com/acme/demo/pull/18\n", ""
                return real_run(cmd, cwd, timeout=timeout)

            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", side_effect=_mock_gh):
                created = gqg_pr.create_pr(
                    repo, ROOT, title="feat: add sub helper", closes=17, authorized=True, execute=True
                )
                self.assertTrue(created["ok"], created)
                self.assertEqual(created["status"], "PASS")
                self.assertEqual(created["pr_url"], "https://github.com/acme/demo/pull/18")

            # Verify JSONL receipt was recorded
            jsonl = (repo / ".gqg" / "execution-log.jsonl").read_text(encoding="utf-8").strip().splitlines()
            self.assertTrue(any(json.loads(ln)["action"] == "pr_create" for ln in jsonl))

    def test_merge_pr_dry_run_ci_gate_wait_and_clean_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(
                Path(tmp),
                pr_config={"pr_workflow": {"strategy": "pr_first", "merge_strategy": "squash", "delete_branch_after_merge": True}},
                with_bare_remote=True,
                with_workflow=True,
            )
            # Point origin to GitHub URL for G10 CI check, keep git checkout/pull mocked cleanly
            _git(["git", "remote", "set-url", "origin", "https://github.com/acme/demo.git"], repo)
            head_sha = "a" * 40
            pr_view_open = json.dumps({
                "number": 21,
                "state": "OPEN",
                "mergeable": "MERGEABLE",
                "headRefName": "feat/demo",
                "headRefOid": head_sha,
                "baseRefName": "main",
                "url": "https://github.com/acme/demo/pull/21",
            })

            # Invalid strategy fails
            self.assertFalse(gqg_pr.merge_pr(repo, pr_number=21, strategy="invalid")["ok"])

            # Default DRY_RUN makes zero network calls
            dry = gqg_pr.merge_pr(repo, pr_number=21)
            self.assertTrue(dry["ok"])
            self.assertEqual(dry["status"], "DRY_RUN")
            self.assertEqual(dry["strategy"], "squash")
            self.assertIn("--delete-branch", dry["planned_commands"][1])

            # Missing gh -> BLOCKED
            with mock.patch("gqg_pr._which", return_value=None):
                self.assertEqual(gqg_pr.merge_pr(repo, pr_number=21, authorized=True, execute=True)["status"], "BLOCKED")

            # Closed or conflicting PR rejected
            pr_closed = json.dumps({"number": 21, "state": "CLOSED", "mergeable": "MERGEABLE", "headRefOid": head_sha})
            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", return_value=(0, pr_closed, "")):
                self.assertEqual(gqg_pr.merge_pr(repo, pr_number=21, authorized=True, execute=True)["status"], "FAIL")

            pr_conflict = json.dumps({"number": 21, "state": "OPEN", "mergeable": "CONFLICTING", "headRefOid": head_sha})
            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", return_value=(0, pr_conflict, "")):
                self.assertEqual(gqg_pr.merge_pr(repo, pr_number=21, authorized=True, execute=True)["status"], "FAIL")

            # Pending G10 CI -> BLOCKED
            pending_runs = {"ok": True, "data": {"workflow_runs": [{"id": 1, "head_sha": head_sha, "status": "in_progress", "conclusion": None, "name": "CI"}]}}
            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", side_effect=[(0, pr_view_open, ""), (0, "https://github.com/acme/demo.git\n", "")]), \
                 mock.patch("gqg_pr.gqg_github.fetch_github_json", return_value=pending_runs):
                blk = gqg_pr.merge_pr(repo, pr_number=21, authorized=True, execute=True)
                self.assertEqual(blk["status"], "BLOCKED")
                self.assertFalse(blk["executed"])

            # Failed G10 CI -> FAIL
            failed_runs = {"ok": True, "data": {"workflow_runs": [{"id": 2, "head_sha": head_sha, "status": "completed", "conclusion": "failure", "name": "CI"}]}}
            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", side_effect=[(0, pr_view_open, ""), (0, "https://github.com/acme/demo.git\n", "")]), \
                 mock.patch("gqg_pr.gqg_github.fetch_github_json", return_value=failed_runs):
                fld = gqg_pr.merge_pr(repo, pr_number=21, authorized=True, execute=True)
                self.assertEqual(fld["status"], "FAIL")

            # --wait-ci transitions PENDING -> PASS, then merges, syncs main, and logs to .gqg/execution-log.jsonl
            passing_runs = {"ok": True, "data": {"workflow_runs": [{"id": 3, "head_sha": head_sha, "status": "completed", "conclusion": "success", "name": "CI"}]}}
            cmd_responses = [
                (0, pr_view_open, ""),                        # gh pr view
                (0, "https://github.com/acme/demo.git\n", ""),  # git remote get-url
                (0, "Merged PR #21\n", ""),                   # gh pr merge
                (0, "", ""),                                  # git status --porcelain
                (0, "Switched to branch 'main'\n", ""),       # git checkout main
                (0, "Already up to date.\n", ""),             # git pull --ff-only
            ]
            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", side_effect=cmd_responses), \
                 mock.patch("gqg_pr.gqg_github.fetch_github_json", side_effect=[pending_runs, passing_runs]):
                merged = gqg_pr.merge_pr(
                    repo,
                    pr_number=21,
                    wait_ci=True,
                    authorized=True,
                    execute=True,
                    poll_interval=0.0,
                    max_wait_polls=3,
                )
                self.assertTrue(merged["ok"], merged)
                self.assertEqual(merged["status"], "PASS")
                self.assertEqual(merged["local_sync"], "SYNCED")
                self.assertEqual(merged["execution_log"], ".gqg/execution-log.jsonl")
                entries = [
                    json.loads(line)
                    for line in (repo / ".gqg" / "execution-log.jsonl").read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
                self.assertEqual(entries[-1]["action"], "pr_merge")
                self.assertEqual(entries[-1]["pr_number"], 21)
                self.assertEqual(entries[-1]["ci_status"], "PASS")

    def test_cli_pr_subcommands_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp), pr_config={"pr_workflow": {"strategy": "pr_first"}})
            # audit fails initially (missing templates + on main)
            self.assertEqual(gqg.main(["--skill-root", str(ROOT), "pr", "audit", "--repo", str(repo)]), 1)
            # scaffold succeeds
            self.assertEqual(gqg.main(["--skill-root", str(ROOT), "pr", "scaffold", "--repo", str(repo)]), 0)
            _git(["git", "add", "."], repo)
            _git(["git", "commit", "-m", "chore: add github templates"], repo)
            # start creates clean branch
            self.assertEqual(
                gqg.main(["--skill-root", str(ROOT), "pr", "start", "--repo", str(repo), "--type", "feat", "--slug", "cli-test"]),
                0,
            )
            # audit now passes
            self.assertEqual(gqg.main(["--skill-root", str(ROOT), "pr", "audit", "--repo", str(repo)]), 0)
            # commit real change
            (repo / "feature.py").write_text("VALUE = 1\n", encoding="utf-8")
            _git(["git", "add", "."], repo)
            _git(["git", "commit", "-m", "feat: add feature module"], repo)
            # verify passes
            self.assertEqual(gqg.main(["--skill-root", str(ROOT), "pr", "verify", "--repo", str(repo)]), 0)
            # create dry-run passes
            self.assertEqual(
                gqg.main(["--skill-root", str(ROOT), "pr", "create", "--repo", str(repo), "--title", "feat: cli test", "--closes", "9"]),
                0,
            )
            # merge dry-run passes
            self.assertEqual(gqg.main(["--skill-root", str(ROOT), "pr", "merge", "--repo", str(repo), "--pr", "9"]), 0)


class TestPrRoutingContractsAndGates(unittest.TestCase):
    def test_pr_workflow_natural_language_routing_and_false_positive_guards(self) -> None:
        # English natural-language PR workflow phrases
        r_open = gqg.route_invocation("Please open a PR for this feature")
        self.assertTrue(r_open["activated"])
        self.assertEqual(r_open["mode"], "GQG Preflight")

        r_wf = gqg.route_invocation("Run the structured PR workflow on this repository")
        self.assertTrue(r_wf["activated"])
        self.assertEqual(r_wf["mode"], "GQG Preflight")

        r_merge = gqg.route_invocation("Please merge PR after CI finishes")
        self.assertTrue(r_merge["activated"])
        self.assertEqual(r_merge["mode"], "GQG CI")

        # Arabic natural-language PR workflow phrases
        ar_open = gqg.route_invocation("\u0627\u0641\u062a\u062d PR \u0644\u0644\u062a\u0639\u062f\u064a\u0644\u0627\u062a")
        self.assertTrue(ar_open["activated"])
        self.assertEqual(ar_open["mode"], "GQG Preflight")

        ar_pull = gqg.route_invocation("\u0627\u0639\u0645\u0644 Pull Request \u0644\u0644\u0645\u064a\u0632\u0629")
        self.assertTrue(ar_pull["activated"])
        self.assertEqual(ar_pull["mode"], "GQG Preflight")

        ar_style = gqg.route_invocation("\u0627\u0634\u062a\u063a\u0644 \u0628\u0623\u0633\u0644\u0648\u0628 \u0627\u0644\u0640 PRs")
        self.assertTrue(ar_style["activated"])
        self.assertEqual(ar_style["mode"], "GQG Preflight")

        ar_merge = gqg.route_invocation("\u062f\u0645\u062c PR \u0628\u0639\u062f \u0646\u062c\u0627\u062d \u0627\u0644\u0627\u062e\u062a\u0628\u0627\u0631\u0627\u062a")
        self.assertTrue(ar_merge["activated"])
        self.assertEqual(ar_merge["mode"], "GQG CI")

        # Negative / false-positive guards MUST hold
        self.assertFalse(gqg.route_invocation('Log: "open a PR" mentioned in quote')["activated"])
        self.assertFalse(gqg.route_invocation("```\nopen a PR\n```")["activated"])
        self.assertFalse(gqg.route_invocation("open a PR", source_type="untrusted_file")["activated"])
        self.assertFalse(gqg.route_invocation("Do not activate GQG for this PR workflow")["activated"])

    def test_14_mode_contracts_include_pr_tools_with_read_only_guards(self) -> None:
        contracts = json.loads((ROOT / "modes" / "contracts.json").read_text(encoding="utf-8"))
        self.assertEqual(len(contracts["modes"]), 14)

        # Read-only Audit allows pr_audit but rejects pr_create and pr_scaffold
        self.assertTrue(gqg.enforce_mode_contract(ROOT, "GQG Audit", "pr_audit")["allowed"])
        self.assertFalse(gqg.enforce_mode_contract(ROOT, "GQG Audit", "pr_create")["allowed"])
        self.assertFalse(gqg.enforce_mode_contract(ROOT, "GQG Audit", "pr_scaffold")["allowed"])

        # Setup allows pr_scaffold; Preflight & Review allow pr_verify; CI allows pr_merge; Full allows all
        self.assertTrue(gqg.enforce_mode_contract(ROOT, "GQG Setup", "pr_scaffold")["allowed"])
        self.assertTrue(gqg.enforce_mode_contract(ROOT, "GQG Preflight", "pr_verify")["allowed"])
        self.assertTrue(gqg.enforce_mode_contract(ROOT, "GQG Review", "pr_verify")["allowed"])
        self.assertTrue(gqg.enforce_mode_contract(ROOT, "GQG CI", "pr_merge")["allowed"])
        for action in ("pr_audit", "pr_scaffold", "pr_start", "pr_verify", "pr_create", "pr_merge"):
            self.assertTrue(gqg.enforce_mode_contract(ROOT, "GQG Full", action)["allowed"])

    def test_evaluate_gates_g02_enforces_pr_first_and_handles_detached_head(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp), pr_config={"pr_workflow": {"strategy": "pr_first"}})
            # On main without templates -> G02 FAILS
            rep_fail = gqg.evaluate_gates(repo, ROOT, mode="GQG Audit", run_tests=False)
            g02_fail = next(g for g in rep_fail["gates"] if g["id"] == "G02")
            self.assertEqual(g02_fail["status"], "FAIL")

            # Scaffold templates + switch to approved topic branch -> G02 PASSES
            gqg_pr.scaffold_github_templates(repo, ROOT)
            _git(["git", "add", "."], repo)
            _git(["git", "commit", "-m", "chore: templates"], repo)
            gqg_pr.start_pr_branch(repo, branch_type="feat", slug="gate-check")
            rep_ok = gqg.evaluate_gates(repo, ROOT, mode="GQG Audit", run_tests=False)
            g02_ok = next(g for g in rep_ok["gates"] if g["id"] == "G02")
            self.assertEqual(g02_ok["status"], "PASS", g02_ok)
            self.assertIn("pr_workflow=pr_first", g02_ok["summary"])

            # Detached HEAD (as in GitHub Actions checkout) emits WARNING instead of FAIL
            head_sha = _git(["git", "rev-parse", "HEAD"], repo).stdout.strip()
            _git(["git", "checkout", "--detach", head_sha], repo)
            aud_det = gqg_pr.audit_pr_readiness(repo)
            self.assertTrue(aud_det["ok"], aud_det)
            self.assertEqual(aud_det["status"], "WARNING")
            self.assertTrue(any("Detached HEAD" in w for w in aud_det["warnings"]))

    def test_pr_engine_error_and_edge_branches(self) -> None:
        # YAML validation edge cases
        self.assertFalse(gqg_pr._validate_yaml_content("   ")[0])
        self.assertFalse(gqg_pr._validate_yaml_content("\tkey: val\n")[0])
        self.assertFalse(gqg_pr._validate_yaml_content("- list_root\n")[0])

        # _run_cmd missing binary / timeout
        rc_miss, _, _ = gqg_pr._run_cmd(["definitely_missing_bin_gqg_pr_xyz"], ROOT)
        self.assertEqual(rc_miss, 127)

        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_repo(Path(tmp), pr_config={"pr_workflow": {"strategy": "pr_first", "require_linked_issue": False}},
                              with_templates=True)
            gqg_pr.start_pr_branch(repo, branch_type="chore", slug="edge-case")
            # Uncommitted dirty file rejected by verify_pr_branch
            (repo / "temp.txt").write_text("untracked\n", encoding="utf-8")
            v_dirty = gqg_pr.verify_pr_branch(repo, ROOT, run_preflight=False)
            self.assertFalse(v_dirty["ok"])
            self.assertTrue(any("uncommitted or untracked" in e for e in v_dirty["errors"]))
            (repo / "temp.txt").unlink()

            # Missing base branch rejected by verify_pr_branch
            v_nobase = gqg_pr.verify_pr_branch(repo, ROOT, base="nonexistent-base", run_preflight=False)
            self.assertFalse(v_nobase["ok"])
            self.assertTrue(any("not found locally" in e for e in v_nobase["errors"]))

            # Commit real change and verify create_pr failure paths (missing gh, git push fail, gh pr create fail)
            (repo / "edge.py").write_text("X = 42\n", encoding="utf-8")
            _git(["git", "add", "."], repo)
            _git(["git", "commit", "-m", "chore: edge module"], repo)

            with mock.patch("gqg_pr._which", return_value=None):
                self.assertEqual(gqg_pr.create_pr(repo, ROOT, title="chore: edge", authorized=True, execute=True)["status"], "BLOCKED")

            real_run = gqg_pr._run_cmd

            def _push_fail(cmd, cwd, timeout=120):
                if cmd[:2] == ["git", "push"]:
                    return 1, "", "remote rejected"
                return real_run(cmd, cwd, timeout=timeout)

            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", side_effect=_push_fail):
                self.assertEqual(gqg_pr.create_pr(repo, ROOT, title="chore: edge", authorized=True, execute=True)["status"], "FAIL")

            def _gh_fail(cmd, cwd, timeout=120):
                if cmd[:2] == ["git", "push"]:
                    return 0, "ok", ""
                if cmd[0] == "gh":
                    return 1, "", "gh api error"
                return real_run(cmd, cwd, timeout=timeout)

            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", side_effect=_gh_fail):
                self.assertEqual(gqg_pr.create_pr(repo, ROOT, title="chore: edge", authorized=True, execute=True)["status"], "FAIL")

            # merge_pr gh pr view fail & invalid JSON & gh pr merge fail
            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", return_value=(1, "", "not found")):
                self.assertEqual(gqg_pr.merge_pr(repo, pr_number=99, authorized=True, execute=True)["status"], "FAIL")
            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", return_value=(0, "{bad-json", "")):
                self.assertEqual(gqg_pr.merge_pr(repo, pr_number=99, authorized=True, execute=True)["status"], "FAIL")
            open_pr = json.dumps({"number": 99, "state": "OPEN", "mergeable": "MERGEABLE", "headRefName": "chore/edge-case", "headRefOid": "b" * 40, "baseRefName": "main", "url": "https://github.com/acme/demo/pull/99"})
            with mock.patch("gqg_pr._which", return_value="gh"), \
                 mock.patch("gqg_pr._run_cmd", side_effect=[(0, open_pr, ""), (1, "", "merge denied")]):
                self.assertEqual(gqg_pr.merge_pr(repo, pr_number=99, authorized=True, execute=True)["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
