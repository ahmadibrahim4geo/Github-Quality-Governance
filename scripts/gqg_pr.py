#!/usr/bin/env python3
"""
GitHub Quality Governance (GQG) - Structured Pull Request Workflow Engine.

Implements deterministic, evidence-bound Pull Request lifecycle automation:
- gqg pr audit: Read-only readiness audit (templates, branch policy, prefix, optional rulesets)
- gqg pr scaffold: Idempotent .github PR/Issue template scaffolding (EN + optional AR/EN)
- gqg pr start: Clean topic branch creation with optional authorized GitHub Issue creation
- gqg pr verify: Local gate & anti-spam verification with evidence-bound PR body generation
- gqg pr create: Dry-run by default; authorized push + evidence-bound PR creation
- gqg pr merge: Dry-run by default; G10 exact-SHA CI gate + clean merge + branch sync + JSONL log
"""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import gqg_docs
import gqg_github
import gqg_self_verifier


DEFAULT_BRANCH_PREFIXES = (
    "feat/",
    "fix/",
    "docs/",
    "test/",
    "chore/",
    "refactor/",
    "ci/",
)

ALLOWED_STRATEGIES = {"auto", "pr_first", "direct_main_authorized"}
ALLOWED_MERGE_STRATEGIES = {"merge", "squash", "rebase"}
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
CLOSING_KEYWORD_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#\d+\b",
    re.IGNORECASE,
)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _which(cmd: str) -> Optional[str]:
    return shutil.which(cmd)


def _run_cmd(cmd: List[str], cwd: Path, timeout: int = 120) -> Tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return 127, "", f"Command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"Command timed out after {timeout}s"


def load_pr_config(repo_path: Path) -> Dict[str, Any]:
    """Load optional pr_workflow config from .gqg.json with backward-compatible defaults."""
    defaults: Dict[str, Any] = {
        "configured": False,
        "strategy": "auto",
        "default_branch": "main",
        "allowed_branch_prefixes": list(DEFAULT_BRANCH_PREFIXES),
        "require_linked_issue": True,
        "require_local_preflight": True,
        "require_ci_green_before_merge": True,
        "merge_strategy": "merge",
        "delete_branch_after_merge": True,
        "auto_scaffold_templates": True,
        "allow_direct_main_push": False,
    }
    cfg_path = repo_path / ".gqg.json"
    if not cfg_path.is_file():
        return defaults
    try:
        raw = json.loads(_read_text(cfg_path))
    except json.JSONDecodeError:
        return defaults
    if not isinstance(raw, dict) or not isinstance(raw.get("pr_workflow"), dict):
        return defaults

    pr_cfg = raw["pr_workflow"]
    merged = dict(defaults)
    merged["configured"] = True
    strategy = str(pr_cfg.get("strategy", "pr_first"))
    merged["strategy"] = strategy if strategy in ALLOWED_STRATEGIES else "pr_first"
    if isinstance(pr_cfg.get("default_branch"), str) and pr_cfg["default_branch"].strip():
        merged["default_branch"] = pr_cfg["default_branch"].strip()
    if isinstance(pr_cfg.get("allowed_branch_prefixes"), list) and pr_cfg["allowed_branch_prefixes"]:
        merged["allowed_branch_prefixes"] = [str(p) for p in pr_cfg["allowed_branch_prefixes"]]
    for bool_key in (
        "require_linked_issue",
        "require_local_preflight",
        "require_ci_green_before_merge",
        "delete_branch_after_merge",
        "auto_scaffold_templates",
        "allow_direct_main_push",
    ):
        if isinstance(pr_cfg.get(bool_key), bool):
            merged[bool_key] = pr_cfg[bool_key]
    m_strat = str(pr_cfg.get("merge_strategy", merged["merge_strategy"]))
    if m_strat in ALLOWED_MERGE_STRATEGIES:
        merged["merge_strategy"] = m_strat
    return merged


def _is_valid_branch_prefix(branch: str, prefixes: List[str]) -> bool:
    return any(branch.startswith(p) and len(branch) > len(p) for p in prefixes)


def _validate_yaml_content(raw: str) -> Tuple[bool, Optional[str]]:
    """Validate YAML syntax using PyYAML when installed, with strict stdlib fallback."""
    if not raw.strip():
        return False, "Empty YAML content."
    if "\t" in raw:
        return False, "Tab indentation is not valid in YAML."
    try:
        import yaml  # type: ignore

        parsed = yaml.safe_load(raw)
        if not isinstance(parsed, dict):
            return False, "YAML root must be a mapping."
        return True, None
    except ImportError:
        if ":" not in raw:
            return False, "YAML content has no key-value mappings."
        return True, None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def _append_execution_receipt(repo_path: Path, receipt: Dict[str, Any]) -> Path:
    """Append a redacted JSONL receipt to .gqg/execution-log.jsonl and record execution step."""
    repo_path = repo_path.resolve()
    redacted_payload: Dict[str, Any] = {}
    for k, v in receipt.items():
        redacted_payload[k] = gqg_self_verifier.redact_sensitive(v) if isinstance(v, str) else v
    redacted_payload.setdefault(
        "timestamp_utc",
        dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    jsonl_path = repo_path / ".gqg" / "execution-log.jsonl"
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with open(jsonl_path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(redacted_payload, sort_keys=True) + "\n")

    gqg_self_verifier.record_execution_step(
        repo_path,
        step_id=str(redacted_payload.get("action", "pr_workflow")),
        status=str(redacted_payload.get("status", "PASS")),
        summary=str(redacted_payload.get("summary", "")),
        commit_sha=redacted_payload.get("head_sha"),
    )
    return jsonl_path


def _check_remote_protection(repo_path: Path, default_branch: str) -> Dict[str, Any]:
    """Query GitHub rulesets or branch protection (read-only) when requested."""
    rc_rem, rem_out, _ = _run_cmd(["git", "remote", "get-url", "origin"], repo_path)
    parsed = gqg_github.parse_github_remote(rem_out.strip() if rc_rem == 0 else None)
    if not parsed:
        return {"status": "NOT APPLICABLE", "protected": None, "detail": "No GitHub remote configured."}
    owner, rname = parsed
    rs = gqg_github.fetch_github_json(f"repos/{owner}/{rname}/rulesets")
    if rs.get("ok") and isinstance(rs.get("data"), list) and rs["data"]:
        active = [r for r in rs["data"] if r.get("enforcement") == "active"]
        if active:
            return {
                "status": "PASS",
                "protected": True,
                "source": "rulesets",
                "active_rulesets": [r.get("name") for r in active],
            }
    bp = gqg_github.fetch_github_json(f"repos/{owner}/{rname}/branches/{default_branch}/protection")
    if bp.get("ok"):
        return {"status": "PASS", "protected": True, "source": "branch_protection"}
    if bp.get("http_status") == 404 or "404" in str(bp.get("detail", "")):
        return {"status": "WARNING", "protected": False, "detail": f"Branch '{default_branch}' has no active protection or ruleset."}
    return {"status": "BLOCKED", "protected": None, "detail": str(bp.get("detail") or bp.get("error_kind") or "Remote protection query failed.")}


def audit_pr_readiness(repo_path: Path, *, check_remote: bool = False) -> Dict[str, Any]:
    """Read-only audit of repository PR templates, branch policy, prefix, and optional remote protection."""
    repo_path = repo_path.resolve()
    cfg = load_pr_config(repo_path)
    errors: List[str] = []
    warnings: List[str] = []

    rc_git, _, _ = _run_cmd(["git", "rev-parse", "--show-toplevel"], repo_path)
    is_git = rc_git == 0
    branch = "none"
    dirty = False
    if is_git:
        _, br_out, _ = _run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo_path)
        branch = br_out.strip() or "HEAD"
        _, st_out, _ = _run_cmd(["git", "status", "--porcelain"], repo_path)
        dirty = bool([ln for ln in st_out.splitlines() if ln.strip()])
    else:
        errors.append("Target directory is not a Git repository.")

    pr_tpl_candidates = [
        repo_path / ".github" / "PULL_REQUEST_TEMPLATE.md",
        repo_path / ".github" / "pull_request_template.md",
    ]
    has_pr_template = any(p.is_file() for p in pr_tpl_candidates)

    bug_tpl_candidates = [
        repo_path / ".github" / "ISSUE_TEMPLATE" / "bug-report.yml",
        repo_path / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml",
    ]
    has_bug_template = any(p.is_file() for p in bug_tpl_candidates)
    has_feature_template = (repo_path / ".github" / "ISSUE_TEMPLATE" / "feature-request.yml").is_file()
    has_issue_config = (repo_path / ".github" / "ISSUE_TEMPLATE" / "config.yml").is_file()

    missing_templates: List[str] = []
    if not has_pr_template:
        missing_templates.append(".github/PULL_REQUEST_TEMPLATE.md")
    if not has_bug_template:
        missing_templates.append(".github/ISSUE_TEMPLATE/bug-report.yml")
    if not has_issue_config:
        missing_templates.append(".github/ISSUE_TEMPLATE/config.yml")

    if missing_templates:
        msg = f"Missing GitHub PR/Issue templates: {', '.join(missing_templates)}"
        if cfg["strategy"] == "pr_first":
            errors.append(msg)
        else:
            warnings.append(msg)

    protected_names = {cfg["default_branch"], "main", "master"}
    on_default_branch = branch in protected_names
    branch_prefix_valid = True
    if is_git:
        if on_default_branch:
            if cfg["strategy"] == "pr_first" and not cfg["allow_direct_main_push"]:
                errors.append(
                    f"Working directly on default branch '{branch}' violates pr_workflow.strategy='pr_first'."
                )
            elif cfg["strategy"] == "auto":
                warnings.append(
                    f"Working on default branch '{branch}'; consider creating a topic branch via 'gqg pr start'."
                )
        elif branch == "HEAD":
            warnings.append("Detached HEAD detected (e.g., CI or tag checkout); topic branch prefix check skipped.")
        else:
            branch_prefix_valid = _is_valid_branch_prefix(branch, cfg["allowed_branch_prefixes"])
            if not branch_prefix_valid:
                msg = (
                    f"Branch '{branch}' does not match allowed prefixes: "
                    f"{', '.join(cfg['allowed_branch_prefixes'])}"
                )
                if cfg["strategy"] == "pr_first":
                    errors.append(msg)
                else:
                    warnings.append(msg)

    branch_protection: Dict[str, Any] = {"status": "NOT RUN", "protected": None}
    if check_remote and is_git:
        branch_protection = _check_remote_protection(repo_path, cfg["default_branch"])
        if branch_protection["status"] == "WARNING":
            warnings.append(branch_protection["detail"])

    status = "FAIL" if errors else ("WARNING" if warnings else "PASS")
    return {
        "status": status,
        "ok": len(errors) == 0,
        "strategy": cfg["strategy"],
        "default_branch": cfg["default_branch"],
        "branch": branch,
        "on_default_branch": on_default_branch,
        "branch_prefix_valid": branch_prefix_valid,
        "dirty": dirty,
        "templates": {
            "pull_request_template": has_pr_template,
            "bug_report_template": has_bug_template,
            "feature_request_template": has_feature_template,
            "issue_config": has_issue_config,
            "missing": missing_templates,
        },
        "branch_protection": branch_protection,
        "errors": errors,
        "warnings": warnings,
    }


def _resolve_template_urls(repo_path: Path, default_branch: str) -> Tuple[str, str]:
    docs_url = ""
    cfg_path = repo_path / ".gqg.json"
    if cfg_path.is_file():
        try:
            raw = json.loads(_read_text(cfg_path))
            docs_url = str((raw.get("docs") or {}).get("base_url") or "").strip()
        except json.JSONDecodeError:
            docs_url = ""

    rc_rem, rem_out, _ = _run_cmd(["git", "remote", "get-url", "origin"], repo_path)
    parsed = gqg_github.parse_github_remote(rem_out.strip() if rc_rem == 0 else None)
    repo_web = f"https://github.com/{parsed[0]}/{parsed[1]}" if parsed else "https://github.com"

    if not docs_url:
        docs_url = f"{repo_web}#readme"
    security_url = f"{repo_web}/blob/{default_branch}/SECURITY.md"
    return docs_url, security_url


def scaffold_github_templates(
    repo_path: Path,
    skill_root: Path,
    *,
    bilingual: Optional[str] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """Create missing .github PR and Issue templates from canonical templates/github/."""
    repo_path = repo_path.resolve()
    skill_root = skill_root.resolve()
    cfg = load_pr_config(repo_path)
    src_root = skill_root / "templates" / "github"
    if not src_root.is_dir():
        return {"ok": False, "status": "FAIL", "errors": [f"Missing template directory: {src_root}"]}

    pr_src_name = "PULL_REQUEST_TEMPLATE.ar-en.md" if bilingual == "ar" else "PULL_REQUEST_TEMPLATE.md"
    docs_url, security_url = _resolve_template_urls(repo_path, cfg["default_branch"])

    mapping: List[Tuple[Path, Path]] = [
        (src_root / pr_src_name, repo_path / ".github" / "PULL_REQUEST_TEMPLATE.md"),
        (src_root / "ISSUE_TEMPLATE" / "bug-report.yml", repo_path / ".github" / "ISSUE_TEMPLATE" / "bug-report.yml"),
        (src_root / "ISSUE_TEMPLATE" / "feature-request.yml", repo_path / ".github" / "ISSUE_TEMPLATE" / "feature-request.yml"),
        (src_root / "ISSUE_TEMPLATE" / "config.yml", repo_path / ".github" / "ISSUE_TEMPLATE" / "config.yml"),
    ]

    created: List[str] = []
    updated: List[str] = []
    skipped: List[str] = []
    errors: List[str] = []

    for src, dst in mapping:
        rel_dst = dst.relative_to(repo_path).as_posix()
        if not src.is_file():
            errors.append(f"Missing canonical template source: {src.name}")
            continue
        existed = dst.is_file()
        if existed and not force:
            skipped.append(rel_dst)
            continue
        content = _read_text(src)
        if dst.name == "config.yml":
            content = content.replace("{{DOCS_URL}}", docs_url).replace("{{SECURITY_URL}}", security_url)
        if dst.suffix in {".yml", ".yaml"}:
            valid_yaml, err = _validate_yaml_content(content)
            if not valid_yaml:
                errors.append(f"Invalid YAML generated for {rel_dst}: {err}")
                continue
        _write_lf(dst, content)
        if existed:
            updated.append(rel_dst)
        else:
            created.append(rel_dst)

    return {
        "ok": len(errors) == 0,
        "status": "PASS" if not errors else "FAIL",
        "bilingual": bilingual,
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
    }


def start_pr_branch(
    repo_path: Path,
    *,
    branch_type: str,
    slug: str,
    issue: Optional[int] = None,
    issue_title: Optional[str] = None,
    issue_body: str = "",
    base: Optional[str] = None,
    authorized: bool = False,
    execute: bool = False,
) -> Dict[str, Any]:
    """Safely create a clean topic branch (<type>/<slug>) and optionally open a linked Issue."""
    repo_path = repo_path.resolve()
    cfg = load_pr_config(repo_path)
    base_branch = base or cfg["default_branch"]

    prefix = f"{branch_type.strip().rstrip('/')}/"
    if prefix not in cfg["allowed_branch_prefixes"]:
        return {
            "ok": False,
            "status": "FAIL",
            "errors": [f"Branch type '{branch_type}' is not in allowed prefixes: {cfg['allowed_branch_prefixes']}"],
        }
    clean_slug = slug.strip()
    if not SLUG_RE.fullmatch(clean_slug):
        return {
            "ok": False,
            "status": "FAIL",
            "errors": [f"Invalid branch slug '{slug}'; use lowercase alphanumeric kebab-case."],
        }

    branch_name = f"{prefix}{clean_slug}"
    rc_git, _, _ = _run_cmd(["git", "rev-parse", "--show-toplevel"], repo_path)
    if rc_git != 0:
        return {"ok": False, "status": "FAIL", "errors": ["Target directory is not a Git repository."]}

    _, st_out, _ = _run_cmd(["git", "status", "--porcelain"], repo_path)
    if [ln for ln in st_out.splitlines() if ln.strip()]:
        return {
            "ok": False,
            "status": "FAIL",
            "errors": ["Working tree is dirty; commit or stash changes cleanly before starting a PR branch."],
        }

    # Check if remote issue creation is requested
    planned_commands: List[List[str]] = []
    if issue_title and issue is None:
        planned_commands.append(["gh", "issue", "create", "--title", issue_title, "--body", issue_body or f"Tracking issue for {branch_name}"])
    planned_commands.append(["git", "checkout", base_branch])
    planned_commands.append(["git", "checkout", "-b", branch_name])

    if issue_title and issue is None and not (authorized and execute):
        return {
            "ok": True,
            "status": "DRY_RUN",
            "executed": False,
            "branch": branch_name,
            "base": base_branch,
            "issue_number": None,
            "planned_commands": planned_commands,
            "errors": [],
        }

    created_issue_num: Optional[int] = issue
    created_issue_url: Optional[str] = None
    if issue_title and issue is None:
        if not _which("gh"):
            return {"ok": False, "status": "BLOCKED", "errors": ["GitHub CLI ('gh') is required to create a remote Issue."]}
        rc_iss, iss_out, iss_err = _run_cmd(
            ["gh", "issue", "create", "--title", issue_title, "--body", issue_body or f"Tracking issue for {branch_name}"],
            repo_path,
        )
        if rc_iss != 0:
            return {"ok": False, "status": "FAIL", "errors": [f"gh issue create failed: {iss_err.strip() or iss_out.strip()}"]}
        created_issue_url = iss_out.strip().splitlines()[-1].strip() if iss_out.strip() else ""
        m = re.search(r"/issues/(\d+)", created_issue_url)
        if m:
            created_issue_num = int(m.group(1))

    # Checkout base branch safely and fast-forward if upstream exists
    rc_co, _, err_co = _run_cmd(["git", "checkout", base_branch], repo_path)
    if rc_co != 0:
        return {"ok": False, "status": "FAIL", "errors": [f"Could not checkout base branch '{base_branch}': {err_co.strip()}"]}

    rc_up, _, _ = _run_cmd(["git", "rev-parse", "--abbrev-ref", f"{base_branch}@{{upstream}}"], repo_path)
    if rc_up == 0:
        rc_pull, _, err_pull = _run_cmd(["git", "pull", "--ff-only"], repo_path)
        if rc_pull != 0:
            return {"ok": False, "status": "FAIL", "errors": [f"Could not fast-forward '{base_branch}': {err_pull.strip()}"]}

    rc_new, _, err_new = _run_cmd(["git", "checkout", "-b", branch_name], repo_path)
    if rc_new != 0:
        return {"ok": False, "status": "FAIL", "errors": [f"Could not create branch '{branch_name}': {err_new.strip()}"]}

    return {
        "ok": True,
        "status": "PASS",
        "executed": True,
        "branch": branch_name,
        "base": base_branch,
        "issue_number": created_issue_num,
        "issue_url": created_issue_url,
        "errors": [],
    }


def _build_suggested_pr_body(
    branch: str,
    base: str,
    head_sha: str,
    commits: List[Dict[str, str]],
    diff_stats: str,
    docs_ok: bool,
    preflight_status: str,
    closes: Optional[int] = None,
    custom_summary: Optional[str] = None,
    security_ok: bool = False,
) -> str:
    lines: List[str] = ["## Summary", ""]
    if custom_summary:
        lines.append(custom_summary.strip())
    elif commits:
        for c in commits:
            lines.append(f"- {c['subject']} (`{c['sha'][:7]}`)")
    else:
        lines.append("Structured PR change.")
    lines.append("")

    if closes is not None:
        lines.extend(["## Linked Issue", "", f"Closes #{closes}", ""])

    lines.extend([
        "## Local Verification Evidence (GQG)",
        "",
        f"- **Branch:** `{branch}` -> `{base}`",
        f"- **Head Commit SHA:** `{head_sha}`",
        f"- **Diff Stats:** `{diff_stats or 'N/A'}`",
        "",
        "| Check | Status |",
        "|---|---|",
        f"| Local Preflight (`G09`) | `{preflight_status}` |",
        f"| Documentation Verification (`G08`) | `{'PASS' if docs_ok else 'FAIL'}` |",
        f"| Secret & Injection Scan (`G05`) | `{'PASS' if security_ok else 'FAIL'}` |",
        "",
        "## Quality Governance Checklist",
        "",
        "- [x] Isolated topic branch with approved prefix and non-empty commit delta (`G02`, `G09`)",
        f"- [{'x' if preflight_status == 'PASS' else ' '}] Local verification passed without `--no-verify` (`G09`)",
        "- [ ] Remote CI (`G10`) verified on exact PR head SHA before merge",
    ])
    return "\n".join(lines) + "\n"


def verify_pr_branch(
    repo_path: Path,
    skill_root: Path,
    *,
    base: Optional[str] = None,
    run_preflight: Optional[bool] = None,
) -> Dict[str, Any]:
    """Read-only verification gate before pushing or opening a Pull Request."""
    import gqg  # Local import avoids circular import at module load time

    repo_path = repo_path.resolve()
    skill_root = skill_root.resolve()
    cfg = load_pr_config(repo_path)
    base_branch = base or cfg["default_branch"]
    do_preflight = cfg["require_local_preflight"] if run_preflight is None else run_preflight

    errors: List[str] = []
    warnings: List[str] = []

    rc_git, _, _ = _run_cmd(["git", "rev-parse", "--show-toplevel"], repo_path)
    if rc_git != 0:
        return {"ok": False, "status": "FAIL", "errors": ["Target directory is not a Git repository."], "warnings": []}

    _, br_out, _ = _run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo_path)
    branch = br_out.strip() or "HEAD"
    rc_sha, sha_out, _ = _run_cmd(["git", "rev-parse", "HEAD"], repo_path)
    head_sha = sha_out.strip() if rc_sha == 0 else "UNBORN_HEAD"

    if branch in {base_branch, "main", "master"}:
        errors.append(f"Cannot verify PR from default branch '{branch}'; switch to an approved topic branch.")
    elif not _is_valid_branch_prefix(branch, cfg["allowed_branch_prefixes"]):
        errors.append(f"Branch '{branch}' does not match allowed prefixes: {', '.join(cfg['allowed_branch_prefixes'])}")

    _, st_out, _ = _run_cmd(["git", "status", "--porcelain"], repo_path)
    dirty_lines = [ln for ln in st_out.splitlines() if ln.strip()]
    if dirty_lines:
        errors.append(f"Working tree has {len(dirty_lines)} uncommitted or untracked file(s); commit or clean before opening a PR.")

    # Verify commits ahead of base (Anti-Spam / Zero Fake Work Guard)
    commits: List[Dict[str, str]] = []
    diff_stats = ""
    rc_base, _, _ = _run_cmd(["git", "rev-parse", "--verify", base_branch], repo_path)
    if rc_base != 0:
        errors.append(f"Base branch '{base_branch}' not found locally.")
    else:
        rc_cnt, cnt_out, _ = _run_cmd(["git", "rev-list", "--count", f"{base_branch}..HEAD"], repo_path)
        ahead_count = int(cnt_out.strip()) if rc_cnt == 0 and cnt_out.strip().isdigit() else 0
        if ahead_count == 0:
            errors.append(f"No new commits found compared to '{base_branch}' (empty PR rejected by Anti-Spam guard).")
        else:
            _, log_out, _ = _run_cmd(["git", "log", "--format=%H|%s", f"{base_branch}..HEAD"], repo_path)
            for ln in log_out.splitlines():
                if "|" in ln:
                    sha_part, subj = ln.split("|", 1)
                    commits.append({"sha": sha_part.strip(), "subject": subj.strip()})
            _, stat_out, _ = _run_cmd(["git", "diff", "--shortstat", f"{base_branch}..HEAD"], repo_path)
            diff_stats = stat_out.strip()
            if not diff_stats:
                errors.append(f"Diff against '{base_branch}' is empty (zero file changes rejected by Anti-Spam guard).")

    # Security & prompt-injection scan
    profiles_cfg = gqg.read_json(skill_root / "profiles" / "profiles.json")
    sec_res = gqg.scan_secrets_and_injections(repo_path, profiles_cfg["ignore_directories"])
    if not sec_res["clean"]:
        errors.append(
            f"Security scan failed: {len(sec_res['secret_findings'])} secret(s), "
            f"{len(sec_res['injection_findings'])} injection pattern(s)."
        )

    # Documentation verification (G08)
    docs_res = gqg_docs.verify_docs(repo_path, skill_root=skill_root)
    if not docs_res["ok"]:
        errors.extend([f"docs verify: {e}" for e in docs_res["errors"]])

    # Isolated commit preflight (G09)
    preflight_status = "NOT RUN"
    preflight_res: Dict[str, Any] = {"ok": True, "skipped": True}
    if do_preflight and rc_sha == 0:
        preflight_res = gqg.run_preflight(repo_path, skill_root, commits=["HEAD"])
        preflight_status = "PASS" if preflight_res["ok"] else "FAIL"
        if not preflight_res["ok"]:
            errors.append("Local commit preflight ('gqg preflight --commit HEAD') failed.")
            for commit in preflight_res.get("commits", []):
                if commit.get("error"):
                    errors.append(commit["error"])
                errors.extend(
                    f"{gate['id']} {gate['status']}: {gate['summary']}"
                    for gate in commit.get("gates", [])
                    if gate["id"] not in {"G09", "G10", "G11", "G12"}
                    and gate["status"] not in {"PASS", "NOT APPLICABLE"}
                )

    ok = len(errors) == 0
    suggested_body = _build_suggested_pr_body(
        branch=branch,
        base=base_branch,
        head_sha=head_sha,
        commits=commits,
        diff_stats=diff_stats,
        docs_ok=docs_res["ok"],
        preflight_status=preflight_status,
        security_ok=sec_res["clean"],
    )

    return {
        "ok": ok,
        "status": "PASS" if ok else "FAIL",
        "branch": branch,
        "base": base_branch,
        "head_sha": head_sha,
        "commits": commits,
        "diff_stats": diff_stats,
        "security": sec_res,
        "docs_verification": {
            "ok": docs_res["ok"],
            "status": docs_res.get("status", "PASS" if docs_res["ok"] else "FAIL"),
            "errors": docs_res.get("errors", []),
        },
        "preflight": {
            "status": preflight_status,
            "ok": preflight_res.get("ok", False),
        },
        "suggested_body": suggested_body,
        "errors": errors,
        "warnings": warnings,
    }


def create_pr(
    repo_path: Path,
    skill_root: Path,
    *,
    title: str,
    body: Optional[str] = None,
    closes: Optional[int] = None,
    base: Optional[str] = None,
    draft: bool = False,
    authorized: bool = False,
    execute: bool = False,
) -> Dict[str, Any]:
    """Plan (DRY_RUN) or execute an evidence-bound PR creation after local verification passes."""
    repo_path = repo_path.resolve()
    skill_root = skill_root.resolve()
    cfg = load_pr_config(repo_path)
    base_branch = base or cfg["default_branch"]

    if not title.strip():
        return {"ok": False, "status": "FAIL", "executed": False, "errors": ["PR title is required."]}

    verification = verify_pr_branch(repo_path, skill_root, base=base_branch)
    errors = list(verification["errors"])

    has_closing_ref = closes is not None or bool(body and CLOSING_KEYWORD_RE.search(body))
    if cfg["require_linked_issue"] and not has_closing_ref:
        errors.append("Linked issue required (pass --closes <N> or include 'Closes #N' in body).")

    pr_body = _build_suggested_pr_body(
        branch=verification.get("branch", "HEAD"),
        base=base_branch,
        head_sha=verification.get("head_sha", "UNBORN_HEAD"),
        commits=verification.get("commits", []),
        diff_stats=verification.get("diff_stats", ""),
        docs_ok=verification.get("docs_verification", {}).get("ok", False),
        preflight_status=verification.get("preflight", {}).get("status", "NOT RUN"),
        closes=closes,
        custom_summary=body,
        security_ok=verification.get("security", {}).get("clean", False),
    )

    if errors:
        return {
            "ok": False,
            "status": "FAIL",
            "executed": False,
            "branch": verification.get("branch"),
            "base": base_branch,
            "head_sha": verification.get("head_sha"),
            "pr_body": pr_body,
            "verification": verification,
            "errors": errors,
        }

    branch = verification["branch"]
    push_cmd = ["git", "push", "-u", "origin", branch]
    pr_cmd = ["gh", "pr", "create", "--base", base_branch, "--head", branch, "--title", title.strip(), "--body", pr_body]
    if draft:
        pr_cmd.append("--draft")

    if not (authorized and execute):
        return {
            "ok": True,
            "status": "DRY_RUN",
            "executed": False,
            "branch": branch,
            "base": base_branch,
            "head_sha": verification["head_sha"],
            "title": title.strip(),
            "closes": closes,
            "draft": draft,
            "pr_body": pr_body,
            "planned_commands": [push_cmd, pr_cmd],
            "verification": verification,
            "errors": [],
        }

    if not _which("gh"):
        return {
            "ok": False,
            "status": "BLOCKED",
            "executed": False,
            "errors": ["GitHub CLI ('gh') is required to create a Pull Request."],
        }

    rc_push, push_out, push_err = _run_cmd(push_cmd, repo_path)
    if rc_push != 0:
        return {
            "ok": False,
            "status": "FAIL",
            "executed": False,
            "errors": [f"git push failed: {push_err.strip() or push_out.strip()}"],
        }

    rc_pr, pr_out, pr_err = _run_cmd(pr_cmd, repo_path)
    if rc_pr != 0:
        return {
            "ok": False,
            "status": "FAIL",
            "executed": False,
            "errors": [f"gh pr create failed: {pr_err.strip() or pr_out.strip()}"],
        }

    pr_url = pr_out.strip().splitlines()[-1].strip() if pr_out.strip() else ""
    _append_execution_receipt(
        repo_path,
        {
            "action": "pr_create",
            "status": "PASS",
            "branch": branch,
            "base": base_branch,
            "head_sha": verification["head_sha"],
            "pr_url": pr_url,
            "closes": closes,
            "summary": f"Created PR for {branch} -> {base_branch}: {pr_url}",
        },
    )

    return {
        "ok": True,
        "status": "PASS",
        "executed": True,
        "branch": branch,
        "base": base_branch,
        "head_sha": verification["head_sha"],
        "pr_url": pr_url,
        "pr_body": pr_body,
        "errors": [],
    }


def merge_pr(
    repo_path: Path,
    *,
    pr_number: int,
    strategy: Optional[str] = None,
    wait_ci: bool = False,
    delete_branch: Optional[bool] = None,
    authorized: bool = False,
    execute: bool = False,
    require_workflow: Optional[List[str]] = None,
    poll_interval: float = 5.0,
    max_wait_polls: int = 12,
) -> Dict[str, Any]:
    """Plan (DRY_RUN) or execute an authorized PR merge strictly after G10 CI passes."""
    repo_path = repo_path.resolve()
    cfg = load_pr_config(repo_path)
    merge_strat = strategy or cfg["merge_strategy"]
    if merge_strat not in ALLOWED_MERGE_STRATEGIES:
        return {
            "ok": False,
            "status": "FAIL",
            "executed": False,
            "errors": [f"Invalid merge strategy '{merge_strat}'; expected one of {sorted(ALLOWED_MERGE_STRATEGIES)}."],
        }
    do_delete = cfg["delete_branch_after_merge"] if delete_branch is None else delete_branch
    default_branch = cfg["default_branch"]

    merge_cmd = ["gh", "pr", "merge", str(pr_number), f"--{merge_strat}"]
    if do_delete:
        merge_cmd.append("--delete-branch")
    planned_commands = [
        ["gh", "pr", "view", str(pr_number), "--json", "number,state,mergeable,headRefName,headRefOid,baseRefName,url"],
        merge_cmd,
        ["git", "checkout", default_branch],
        ["git", "pull", "--ff-only"],
    ]

    if not (authorized and execute):
        return {
            "ok": True,
            "status": "DRY_RUN",
            "executed": False,
            "pr_number": pr_number,
            "strategy": merge_strat,
            "delete_branch": do_delete,
            "require_ci_green": cfg["require_ci_green_before_merge"],
            "planned_commands": planned_commands,
            "errors": [],
        }

    if not _which("gh"):
        return {
            "ok": False,
            "status": "BLOCKED",
            "executed": False,
            "pr_number": pr_number,
            "errors": ["GitHub CLI ('gh') is required to inspect and merge a Pull Request."],
        }

    # 1. Inspect live PR state and exact headRefOid
    rc_view, view_out, view_err = _run_cmd(planned_commands[0], repo_path)
    if rc_view != 0:
        return {
            "ok": False,
            "status": "FAIL",
            "executed": False,
            "pr_number": pr_number,
            "errors": [f"gh pr view failed: {view_err.strip() or view_out.strip()}"],
        }
    try:
        pr_meta = json.loads(view_out)
    except json.JSONDecodeError as exc:
        return {"ok": False, "status": "FAIL", "executed": False, "pr_number": pr_number, "errors": [f"Invalid gh pr view JSON: {exc}"]}

    state = str(pr_meta.get("state", "")).upper()
    mergeable = str(pr_meta.get("mergeable", "")).upper()
    head_sha = str(pr_meta.get("headRefOid", "")).strip()
    head_branch = str(pr_meta.get("headRefName", "")).strip()
    base_branch = str(pr_meta.get("baseRefName", "") or default_branch).strip()
    pr_url = str(pr_meta.get("url", "")).strip()

    if state != "OPEN":
        return {"ok": False, "status": "FAIL", "executed": False, "pr_number": pr_number, "errors": [f"PR #{pr_number} is '{state}', must be OPEN."]}
    if mergeable == "CONFLICTING":
        return {"ok": False, "status": "FAIL", "executed": False, "pr_number": pr_number, "errors": [f"PR #{pr_number} has merge conflicts (CONFLICTING)."]}

    # 2. Enforce G10 remote CI on exact headRefOid when required and workflows exist
    wf_dir = repo_path / ".github" / "workflows"
    has_workflows = wf_dir.is_dir() and any(p.suffix in {".yml", ".yaml"} for p in wf_dir.iterdir())
    ci_result: Dict[str, Any] = {"status": "NOT APPLICABLE", "summary": "No GitHub Actions workflows or CI gate disabled."}

    if cfg["require_ci_green_before_merge"] and has_workflows:
        rc_rem, rem_out, _ = _run_cmd(["git", "remote", "get-url", "origin"], repo_path)
        parsed = gqg_github.parse_github_remote(rem_out.strip() if rc_rem == 0 else None)
        if not parsed or not head_sha:
            return {
                "ok": False,
                "status": "BLOCKED",
                "executed": False,
                "pr_number": pr_number,
                "errors": ["Cannot verify G10 CI: missing GitHub remote or PR headRefOid."],
            }
        owner, rname = parsed
        polls = max(1, max_wait_polls) if wait_ci else 1
        for attempt in range(polls):
            fetched = gqg_github.fetch_github_json(
                f"repos/{owner}/{rname}/actions/runs?head_sha={head_sha}&per_page=100"
            )
            if not fetched.get("ok"):
                return {
                    "ok": False,
                    "status": "BLOCKED",
                    "executed": False,
                    "pr_number": pr_number,
                    "head_sha": head_sha,
                    "errors": [f"G10 CI fetch failed: {fetched.get('detail') or fetched.get('error_kind')}"],
                }
            runs = fetched["data"].get("workflow_runs", [])
            ci_result = gqg_github.evaluate_g10_remote_ci(head_sha, runs, require_workflow)
            if ci_result["status"] != "PENDING VERIFICATION" or attempt == polls - 1:
                break
            if poll_interval > 0:
                time.sleep(poll_interval)

        if ci_result["status"] != "PASS":
            return {
                "ok": False,
                "status": "FAIL" if ci_result["status"] == "FAIL" else "BLOCKED",
                "executed": False,
                "pr_number": pr_number,
                "head_sha": head_sha,
                "ci": ci_result,
                "errors": [f"Refusing merge: G10 CI status on {head_sha} is '{ci_result['status']}' ({ci_result['summary']})."],
            }

    # 3. Execute merge
    rc_merge, merge_out, merge_err = _run_cmd(merge_cmd, repo_path)
    if rc_merge != 0:
        return {
            "ok": False,
            "status": "FAIL",
            "executed": False,
            "pr_number": pr_number,
            "head_sha": head_sha,
            "errors": [f"gh pr merge failed: {merge_err.strip() or merge_out.strip()}"],
        }

    # 4. Sync local default branch cleanly (never reset --hard)
    sync_status = "SKIPPED_DIRTY"
    _, st_out, _ = _run_cmd(["git", "status", "--porcelain"], repo_path)
    if not [ln for ln in st_out.splitlines() if ln.strip()]:
        rc_co, _, _ = _run_cmd(["git", "checkout", base_branch], repo_path)
        rc_pull, _, _ = _run_cmd(["git", "pull", "--ff-only"], repo_path) if rc_co == 0 else (1, "", "")
        sync_status = "SYNCED" if (rc_co == 0 and rc_pull == 0) else "SYNC_FAILED"

    receipt_path = _append_execution_receipt(
        repo_path,
        {
            "action": "pr_merge",
            "status": "PASS",
            "pr_number": pr_number,
            "pr_url": pr_url,
            "head_branch": head_branch,
            "base_branch": base_branch,
            "head_sha": head_sha,
            "strategy": merge_strat,
            "delete_branch": do_delete,
            "ci_status": ci_result["status"],
            "local_sync": sync_status,
            "summary": f"Merged PR #{pr_number} ({head_branch} -> {base_branch}) via {merge_strat} after G10 {ci_result['status']}.",
        },
    )

    return {
        "ok": True,
        "status": "PASS",
        "executed": True,
        "pr_number": pr_number,
        "pr_url": pr_url,
        "head_branch": head_branch,
        "base_branch": base_branch,
        "head_sha": head_sha,
        "strategy": merge_strat,
        "delete_branch": do_delete,
        "ci": ci_result,
        "local_sync": sync_status,
        "execution_log": receipt_path.relative_to(repo_path).as_posix(),
        "errors": [],
    }
