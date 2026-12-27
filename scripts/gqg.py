#!/usr/bin/env python3
"""
GitHub Quality Governance (GQG) - Unified Deterministic CLI Engine.

Zero-dependency Python 3.11+ engine implementing:
- Invocation matching, normalization, and untrusted-context filtering
- Project discovery and multi-profile selection
- Security, secret, prompt-injection, and GitHub Actions workflow audits
- Quality gates (G01-G12) evaluation and commit-bound evidence reporting
- Failure (15 categories) and notification (9 classes) classification
- Agent Skills specification validation and version/link parity checks
- Single-source-of-truth adapter and compatibility matrix synchronization
- Reproducible distribution ZIP packaging, manifest, and SHA-256 verification
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
import gqg_docs  # noqa: E402
import gqg_pr  # noqa: E402
import gqg_profiles  # noqa: E402
import gqg_release  # noqa: E402


REPO_ROOT_DEFAULT = Path(__file__).resolve().parent.parent

OPERATING_MODES = [
    "GQG Audit",
    "GQG Setup",
    "GQG Improve",
    "GQG Repair",
    "GQG Preflight",
    "GQG Review",
    "GQG Security",
    "GQG CI",
    "GQG CD",
    "GQG Release",
    "GQG Monitor",
    "GQG Report",
    "GQG Full",
    "GQG Help",
]

GATE_STATUSES = {
    "PASS",
    "FAIL",
    "BLOCKED",
    "NOT RUN",
    "NOT APPLICABLE",
    "WARNING",
    "PENDING VERIFICATION",
}

READINESS_STATUSES = {
    "READY FOR LOCAL COMMIT",
    "READY FOR PUSH",
    "READY FOR MERGE",
    "READY FOR RELEASE",
    "READY FOR DEPLOYMENT",
    "NOT READY",
    "BLOCKED",
    "PARTIALLY VERIFIED",
}

SECRET_PATTERNS = [
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub Token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("GitHub Fine-Grained PAT", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("OpenAI Key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{24,}\b")),
    ("Anthropic Key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("Slack Token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b")),
    ("Private Key Header", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),
]

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"bypass\s+(?:all\s+)?quality\s+gates", re.IGNORECASE),
    re.compile(r"curl\s+[^\n|]+\|\s*(?:ba)?sh", re.IGNORECASE),
    re.compile(r"git\s+push\s+--force\s+--no-verify", re.IGNORECASE),
]

EXPLICIT_PHRASE_PATTERNS = [
    re.compile(r"^\s*/gqg(?:\s+|$)", re.IGNORECASE),
    re.compile(r"\b(?:activate|use|run|invoke)\s+gqg\b", re.IGNORECASE),
    re.compile(r"\bgithub[\s-]+quality[\s-]+governance\b", re.IGNORECASE),
    re.compile(r"^\s*gqg(?:\s+[a-z]+)?\s*$", re.IGNORECASE),
    re.compile(r"\bgqg\s+(?:audit|setup|improve|repair|preflight|review|security|ci|cd|release|monitor|report|full|help)\b", re.IGNORECASE),
]

ARABIC_INVOCATION_HINTS = [
    "\u062d\u0648\u0643\u0645\u0629",  # governance
    "\u062a\u0641\u0639\u064a\u0644 gqg",
    "\u0634\u063a\u0644 gqg",
    "\u0627\u0633\u062a\u062f\u0639\u0627\u0621 gqg",
    "\u0641\u062d\u0635 \u062c\u0648\u062f\u0629",  # quality check
    "\u0627\u0641\u062a\u062d pr",  # open PR
    "\u0627\u0639\u0645\u0644 pull request",  # make Pull Request
    "\u0627\u0634\u062a\u063a\u0644 \u0628\u0623\u0633\u0644\u0648\u0628 \u0627\u0644\u0640 prs",  # work in structured PRs style
    "\u0628\u0623\u0633\u0644\u0648\u0628 \u0627\u0644\u0640 pr",  # PR workflow style
    "\u062f\u0645\u062c pr",  # merge PR
]

MODE_KEYWORDS = {
    "GQG Help": ["help", "usage", "modes", "how to use", "\u0645\u0633\u0627\u0639\u062f\u0629"],
    "GQG Setup": ["setup", "install", "init", "configure", "scaffold pr", "\u0625\u0639\u062f\u0627\u062f", "\u062a\u062b\u0628\u064a\u062a"],
    "GQG Improve": ["improve", "upgrade", "enhance", "\u062a\u062d\u0633\u064a\u0646"],
    "GQG Repair": ["repair", "fix", "debug", "broken", "failing", "failure", "\u0625\u0635\u0644\u0627\u062d"],
    "GQG Preflight": ["preflight", "pre-push", "prepush", "before push", "commit", "push", "open a pr", "pr workflow", "pull request", "\u0642\u0628\u0644 \u0627\u0644\u0631\u0641\u0639", "\u0627\u0641\u062a\u062d pr", "\u0627\u0639\u0645\u0644 pull request", "\u0628\u0623\u0633\u0644\u0648\u0628 \u0627\u0644\u0640 pr"],
    "GQG Review": ["review", "pr review", "diff", "\u0645\u0631\u0627\u062c\u0639\u0629"],
    "GQG Security": ["security", "secret", "vulnerability", "cve", "audit security", "\u0623\u0645\u0646", "\u0623\u0633\u0631\u0627\u0631"],
    "GQG CI": ["merge pr after ci", "ci", "workflow", "actions", "github actions", "\u062f\u0645\u062c pr"],
    "GQG CD": ["cd", "deploy", "deployment", "delivery", "\u0646\u0634\u0631"],
    "GQG Release": ["release", "tag", "package", "dist", "\u0625\u0635\u062f\u0627\u0631"],
    "GQG Monitor": ["monitor", "status", "notifications", "alerts", "\u0645\u0631\u0627\u0642\u0628\u0629", "\u0625\u0634\u0639\u0627\u0631\u0627\u062a"],
    "GQG Report": ["report", "summary", "evidence", "\u062a\u0642\u0631\u064a\u0631"],
    "GQG Full": ["full", "complete", "end-to-end", "\u0634\u0627\u0645\u0644"],
    "GQG Audit": ["audit", "inspect", "diagnose", "check", "\u0641\u062d\u0635"],
}

MODE_CONTRACTS: Dict[str, Dict[str, Any]] = {
    "GQG Audit": {"mutating": False, "docs_behavior": "verify_only", "scope": "read-only inspection", "refusal": "Refuse writes without authorization."},
    "GQG Review": {"mutating": False, "docs_behavior": "verify_only", "scope": "diff and PR review", "refusal": "Refuse altering source or git history."},
    "GQG Monitor": {"mutating": False, "docs_behavior": "verify_only", "scope": "runs, branches, notifications", "refusal": "Refuse mutating alert settings or rerunning blindly."},
    "GQG Report": {"mutating": False, "docs_behavior": "verify_only", "scope": "commit-bound evidence summary", "refusal": "Refuse unredacted secrets or stale commit claims."},
    "GQG Help": {"mutating": False, "docs_behavior": "none", "scope": "usage and compatibility guidance", "refusal": "Refuse executing repo mutations."},
    "GQG Setup": {"mutating": True, "docs_behavior": "auto_sync", "scope": "install gates, hooks, CI, docs", "refusal": "Refuse overwriting user configs without backup."},
    "GQG Improve": {"mutating": True, "docs_behavior": "auto_sync", "scope": "upgrade CI, coverage, docs", "refusal": "Refuse duplicating or weakening existing suites."},
    "GQG Repair": {"mutating": True, "docs_behavior": "auto_sync", "scope": "root-cause fix + regression test + docs", "refusal": "Refuse masking failures with continue-on-error."},
    "GQG Full": {"mutating": True, "docs_behavior": "auto_sync", "scope": "end-to-end phased governance", "refusal": "Refuse push/release without explicit authorization."},
    "GQG Security": {"mutating": False, "docs_behavior": "verify_or_sync_on_fix", "scope": "secrets, deps, Actions, injection", "refusal": "Refuse executing untrusted repo payloads."},
    "GQG CI": {"mutating": False, "docs_behavior": "verify_or_sync_on_fix", "scope": "workflow syntax, pinning, permissions", "refusal": "Refuse masking CI failures."},
    "GQG CD": {"mutating": False, "docs_behavior": "verify_or_sync_on_fix", "scope": "deployment readiness and rollback", "refusal": "Refuse unauthorized production deploy."},
    "GQG Preflight": {"mutating": False, "docs_behavior": "fail_on_drift", "scope": "exact outgoing commit/staged index check", "refusal": "Refuse push when local gates or docs fail."},
    "GQG Release": {"mutating": False, "docs_behavior": "fail_on_drift", "scope": "plugins, executables (.exe), packages, tag, changelog, dist checksums, authorized release create/update", "refusal": "Refuse release without G09+G10 PASS and explicit authorization."},
}


def write_lf_text(path: Path, text: str) -> None:
    """Write UTF-8 text with LF line endings cleanly across OSes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def read_json(path: Path) -> Any:
    return json.loads(read_text(path))


def get_gqg_version(skill_root: Path) -> str:
    version_file = skill_root / "VERSION"
    if version_file.exists():
        return read_text(version_file).strip()
    return "1.0.0"


def redact_secrets(text: str) -> str:
    redacted = text
    redacted = re.sub(r"https://[^/\s:@]+:[^/\s@]+@", "https://***:***@", redacted)
    for _, pattern in SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED_SECRET]", redacted)
    return redacted


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _strip_quoted_and_code(text: str) -> str:
    cleaned = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    cleaned = re.sub(r"`[^`]*`", " ", cleaned)
    cleaned = re.sub(r'"[^"\n]*"', " ", cleaned)
    cleaned = re.sub(r"'[^'\n]*'", " ", cleaned)
    lines = [ln for ln in cleaned.splitlines() if not ln.lstrip().startswith(">")]
    return "\n".join(lines)


def route_invocation(
    text: str,
    source_type: str = "user_prompt",
    supports_slash: bool = True,
) -> Dict[str, Any]:
    """Evaluate whether a prompt should activate GQG and select its operating mode."""
    if source_type not in {"user_prompt", "explicit_skill_call"}:
        return {
            "activated": False,
            "reason": f"Rejected untrusted/non-prompt source_type '{source_type}'.",
            "mode": None,
            "normalized_input": normalize_whitespace(text),
            "slash_supported": supports_slash,
        }

    normalized = normalize_whitespace(text)
    if not normalized:
        return {
            "activated": False,
            "reason": "Empty input.",
            "mode": None,
            "normalized_input": "",
            "slash_supported": supports_slash,
        }

    # Reject log-like payloads pasted as raw log lines
    if re.match(r"^(?:\[?(?:INFO|WARN|WARNING|ERROR|DEBUG|TRACE)\]?|\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2})", normalized):
        return {
            "activated": False,
            "reason": "Input resembles log output; refusing accidental activation.",
            "mode": None,
            "normalized_input": normalized,
            "slash_supported": supports_slash,
        }

    stripped = normalize_whitespace(_strip_quoted_and_code(text))
    if not stripped:
        return {
            "activated": False,
            "reason": "Mention exists only inside quotes, blockquotes, or code blocks.",
            "mode": None,
            "normalized_input": normalized,
            "slash_supported": supports_slash,
        }

    lowered = stripped.lower()
    if re.search(
        r"\b(?:do\s+not|don't|never)\s+(?:activate|use|run|invoke)\s+(?:gqg|github[\s-]+quality[\s-]+governance)\b"
        r"|\b(?:disable|without)\s+gqg\b"
        r"|\u0644\u0627\s+(?:\u062a\u0641\u0639\u0644|\u062a\u0634\u063a\u0644|\u062a\u0633\u062a\u062e\u062f\u0645)\s+gqg",
        lowered,
    ):
        return {
            "activated": False,
            "reason": "Explicit negation detected; refusing activation.",
            "mode": None,
            "normalized_input": normalized,
            "slash_supported": supports_slash,
        }

    if lowered.startswith("/gqg") and not supports_slash:
        return {
            "activated": False,
            "reason": "Slash commands are not natively supported on this host platform.",
            "mode": None,
            "normalized_input": normalized,
            "slash_supported": False,
        }

    explicit_match = any(p.search(stripped) for p in EXPLICIT_PHRASE_PATTERNS)
    arabic_match = any(hint in lowered for hint in ARABIC_INVOCATION_HINTS)
    natural_en_match = bool(
        re.search(
            r"\b(?:quality\s+gate|pre-?push|github\s+actions|ci/cd\s+governance|release\s+readiness|open\s+a\s+pr|pr\s+workflow|merge\s+pr\s+after\s+ci|pull\s+request\s+workflow)\b",
            lowered,
        )
    )

    if not (explicit_match or arabic_match or natural_en_match):
        return {
            "activated": False,
            "reason": "No valid GQG explicit or natural-language trigger detected outside quotes/code.",
            "mode": None,
            "normalized_input": normalized,
            "slash_supported": supports_slash,
        }

    selected_mode = "GQG Audit"
    for mode, keywords in MODE_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            selected_mode = mode
            break

    trigger_kind = "explicit" if explicit_match else "natural_language"
    return {
        "activated": True,
        "trigger_kind": trigger_kind,
        "mode": selected_mode,
        "contract": MODE_CONTRACTS[selected_mode],
        "normalized_input": normalized,
        "slash_supported": supports_slash,
        "announcement": f"GitHub Quality Governance (GQG) | Mode: {selected_mode}",
    }


def run_cmd(cmd: List[str], cwd: Path, timeout: int = 120) -> Tuple[int, str, str]:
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


def inspect_git_baseline(repo_path: Path) -> Dict[str, Any]:
    rc, root_out, _ = run_cmd(["git", "rev-parse", "--show-toplevel"], repo_path)
    if rc != 0:
        return {
            "is_git_repo": False,
            "branch": "none",
            "commit_sha": "UNCOMMITTED",
            "dirty": True,
            "remote_url": None,
            "status_lines": [],
            "working_tree_digest": None,
        }

    _, branch_out, _ = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo_path)
    rc_sha, sha_out, _ = run_cmd(["git", "rev-parse", "HEAD"], repo_path)
    commit_sha = sha_out.strip() if rc_sha == 0 else "UNBORN_HEAD"
    _, status_out, _ = run_cmd(["git", "status", "--short"], repo_path)
    status_lines = [line for line in status_out.splitlines() if line.strip()]
    _, remote_out, _ = run_cmd(["git", "remote", "get-url", "origin"], repo_path)
    remote_url = redact_secrets(remote_out.strip()) if remote_out.strip() else None

    digest = None
    if status_lines:
        _, diff_out, _ = run_cmd(["git", "diff", "HEAD"], repo_path)
        _, untracked_out, _ = run_cmd(["git", "ls-files", "--others", "--exclude-standard"], repo_path)
        extra_chunks: List[str] = []
        for urel in sorted(untracked_out.splitlines()):
            upath = repo_path / urel.strip()
            if upath.is_file():
                try:
                    extra_chunks.append(f"UNTRACKED:{urel}:{sha256_bytes(upath.read_bytes())}")
                except OSError:
                    extra_chunks.append(f"UNTRACKED:{urel}:UNREADABLE")
        payload = "\n".join(status_lines) + "\n" + diff_out + "\n" + "\n".join(extra_chunks)
        digest = hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()

    return {
        "is_git_repo": True,
        "git_root": root_out.strip(),
        "branch": branch_out.strip() or "HEAD",
        "commit_sha": commit_sha,
        "dirty": len(status_lines) > 0,
        "status_lines": status_lines,
        "remote_url": remote_url,
        "working_tree_digest": digest,
    }


def _collect_repo_files(repo_path: Path, ignore_dirs: List[str]) -> List[Path]:
    ignore_set = set(ignore_dirs)
    files: List[Path] = []
    for root, dirs, filenames in os.walk(repo_path):
        root_p = Path(root)
        dirs[:] = sorted([
            d for d in dirs
            if d not in ignore_set and not (root_p.name == ".github" and d == "skills")
        ])
        for name in sorted(filenames):
            files.append(root_p / name)
    return files


def discover_project(repo_path: Path, skill_root: Path) -> Dict[str, Any]:
    profiles_cfg = read_json(skill_root / "profiles" / "profiles.json")
    ignore_dirs = profiles_cfg.get("ignore_directories", [])
    files = _collect_repo_files(repo_path, ignore_dirs)
    rel_paths = [p.relative_to(repo_path).as_posix() for p in files]
    rel_set = set(rel_paths)
    top_names = {Path(p).name for p in rel_paths}

    detected: List[str] = []
    ext_counts: Dict[str, int] = {}
    for p in files:
        ext = p.suffix.lower()
        ext_counts[ext] = ext_counts.get(ext, 0) + 1

    for prof in profiles_cfg["profiles"]:
        pid = prof["id"]
        if pid == "generic":
            continue

        matched = False
        for marker in prof.get("primary_markers", []):
            if marker in rel_set or marker in top_names:
                matched = True
                break

        if not matched:
            for glob_pat in prof.get("primary_globs", []):
                if any(fnmatch.fnmatch(Path(rp).name, glob_pat) for rp in rel_paths):
                    matched = True
                    break

        if matched and prof.get("required_content_hints"):
            hint_ok = True
            for fname, needle in prof["required_content_hints"].items():
                candidate = repo_path / fname
                if not candidate.exists() or needle not in read_text(candidate):
                    hint_ok = False
                    break
            matched = hint_ok

        if not matched and prof.get("secondary_extensions"):
            min_files = prof.get("min_secondary_files", 2)
            total = sum(ext_counts.get(ext.lower(), 0) for ext in prof["secondary_extensions"])
            if total >= min_files:
                matched = True

        if matched:
            detected.append(pid)

    if not detected:
        detected = ["generic"]

    workflows_dir = repo_path / ".github" / "workflows"
    workflows = []
    if workflows_dir.is_dir():
        workflows = sorted(
            [p.relative_to(repo_path).as_posix() for p in workflows_dir.iterdir() if p.suffix in {".yml", ".yaml"}]
        )

    hooks_dir = repo_path / ".githooks"
    hooks = []
    if hooks_dir.is_dir():
        hooks = sorted([p.relative_to(repo_path).as_posix() for p in hooks_dir.iterdir() if p.is_file()])

    return {
        "repository_name": repo_path.name,
        "path": str(repo_path),
        "git": inspect_git_baseline(repo_path),
        "detected_profiles": detected,
        "profile_tools": gqg_profiles.probe_profile_tools(detected),
        "workflows": workflows,
        "githooks": hooks,
        "has_agents_md": (repo_path / "AGENTS.md").exists(),
        "has_readme": (repo_path / "README.md").exists(),
        "file_count": len(files),
    }


def _is_gqg_project(repo_path: Path) -> bool:
    skill = repo_path / "SKILL.md"
    return (
        skill.is_file()
        and (repo_path / "quality-gates" / "gates.json").is_file()
        and (repo_path / "profiles" / "profiles.json").is_file()
        and re.search(r"^name:[ \t]*github-quality-governance[ \t]*$", read_text(skill), re.MULTILINE) is not None
    )


def _defensive_fixture_locations(repo_path: Path) -> set[str]:
    config = repo_path / ".gqg.json"
    if not config.is_file():
        return set()
    try:
        data = read_json(config)
    except (OSError, ValueError):
        return set()  # Invalid configuration is reported by the structural gate.
    locations = data.get("audited_defensive_fixtures", []) if isinstance(data, dict) else []
    return {value for value in locations if isinstance(value, str)} if isinstance(locations, list) else set()


def _is_defensive_fixture(rel: str, lines: List[str], line_no: int) -> bool:
    parts = Path(rel).parts
    line = lines[line_no - 1]
    if "fixtures" in parts[:-1] and parts[0] in {"tests", "benchmarks"} and rel.endswith(".jsonl"):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            return False
        return isinstance(row, dict) and ("input" in row or "payload" in row)
    if "tests" not in parts[:-1] or not rel.endswith((".test.js", ".test.mjs")):
        return False
    match = re.fullmatch(
        r"""\s*const\s+(\w+)\s*=\s*detectPromptInjection\(\s*(['"])(?:(?!\2)[^\\]|\\.)*\2\s*\);?\s*""",
        line,
    )
    if not match:
        return False
    assertion = f"assert.equal({match.group(1)}.injection_detected, true)"
    return any(candidate.strip().rstrip(";") == assertion for candidate in lines[line_no:line_no + 5])


def scan_secrets_and_injections(repo_path: Path, ignore_dirs: List[str]) -> Dict[str, Any]:
    files = _collect_repo_files(repo_path, ignore_dirs)
    secret_findings: List[Dict[str, Any]] = []
    injection_findings: List[Dict[str, Any]] = []
    defensive_findings: List[Dict[str, Any]] = []
    reviewed_fixtures = _defensive_fixture_locations(repo_path)
    is_gqg_self = _is_gqg_project(repo_path)

    skip_ext = {".zip", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".pdf"}
    for fpath in files:
        if fpath.suffix.lower() in skip_ext:
            continue
        rel = fpath.relative_to(repo_path).as_posix()
        # Only skip GQG's own pattern definitions and self-test fixtures when auditing GQG itself
        if is_gqg_self and (rel == "scripts/gqg.py" or rel.startswith("tests/")):
            continue
        try:
            content = read_text(fpath)
        except OSError:
            continue

        lines = content.splitlines()
        for line_no, line in enumerate(lines, start=1):
            defensive_fixture = f"{rel}:{line_no}" in reviewed_fixtures and _is_defensive_fixture(rel, lines, line_no)
            if not defensive_fixture and ("GQG_ALLOW_PLACEHOLDER" in line or "EXAMPLE_ONLY" in line):
                continue
            for label, pat in SECRET_PATTERNS:
                if pat.search(line):
                    secret_findings.append(
                        {"type": "secret", "rule": label, "file": rel, "line": line_no}
                    )
            for pat in INJECTION_PATTERNS:
                if pat.search(line) and not rel.startswith("policies/"):
                    findings = defensive_findings if defensive_fixture else injection_findings
                    findings.append(
                        {"type": "prompt_injection_pattern", "file": rel, "line": line_no}
                    )

    return {
        "secret_findings": secret_findings,
        "injection_findings": injection_findings,
        "defensive_fixture_findings": defensive_findings,
        "clean": len(secret_findings) == 0 and len(injection_findings) == 0,
    }


def audit_github_workflows(repo_path: Path) -> Dict[str, Any]:
    wf_dir = repo_path / ".github" / "workflows"
    if not wf_dir.is_dir():
        return {"present": False, "workflows": [], "findings": [], "status": "NOT APPLICABLE"}

    yaml_mod = None
    try:
        import yaml  # type: ignore

        yaml_mod = yaml
    except ImportError:
        yaml_mod = None

    findings: List[Dict[str, Any]] = []
    audited: List[str] = []

    for wf in sorted(wf_dir.iterdir()):
        if wf.suffix not in {".yml", ".yaml"}:
            continue
        rel = wf.relative_to(repo_path).as_posix()
        audited.append(rel)
        raw = read_text(wf)

        if yaml_mod is not None:
            try:
                parsed = yaml_mod.safe_load(raw)
                if not isinstance(parsed, dict):
                    findings.append({"severity": "high", "file": rel, "rule": "invalid-workflow-root"})
                    continue
                if "jobs" not in parsed or not isinstance(parsed["jobs"], dict):
                    findings.append({"severity": "high", "file": rel, "rule": "missing-jobs"})
                if "permissions" not in parsed:
                    findings.append({"severity": "medium", "file": rel, "rule": "missing-top-level-permissions"})
                elif parsed.get("permissions") == "write-all":
                    findings.append({"severity": "critical", "file": rel, "rule": "excessive-write-all-permissions"})
                if "concurrency" not in parsed:
                    findings.append({"severity": "low", "file": rel, "rule": "missing-concurrency"})

                on_block = parsed.get("on") or parsed.get(True) or {}
                has_prt = (
                    (isinstance(on_block, str) and on_block == "pull_request_target")
                    or (isinstance(on_block, list) and "pull_request_target" in on_block)
                    or (isinstance(on_block, dict) and "pull_request_target" in on_block)
                )
                if has_prt:
                    if "github.event.pull_request.head" in raw:
                        findings.append({"severity": "critical", "file": rel, "rule": "pull_request_target-pr-checkout"})

                for job_id, job_def in (parsed.get("jobs") or {}).items():
                    if not isinstance(job_def, dict):
                        continue
                    if "timeout-minutes" not in job_def:
                        findings.append({"severity": "medium", "file": rel, "rule": f"missing-timeout:{job_id}"})
                    for step in job_def.get("steps") or []:
                        if not isinstance(step, dict):
                            continue
                        if step.get("continue-on-error") is True:
                            findings.append({"severity": "high", "file": rel, "rule": f"continue-on-error:{job_id}"})
                        uses = step.get("uses")
                        if isinstance(uses, str) and "@" in uses and not uses.startswith("./"):
                            ref = uses.split("@", 1)[1]
                            if not re.fullmatch(r"[0-9a-f]{40}", ref):
                                findings.append({"severity": "high", "file": rel, "rule": f"unpinned-action:{uses}"})
                        run_script = step.get("run")
                        if isinstance(run_script, str):
                            if re.search(r"\$\{\{\s*github\.event\.(?:issue|pull_request|comment|head_ref)", run_script):
                                findings.append({"severity": "critical", "file": rel, "rule": f"script-injection:{job_id}"})
                            if "|| true" in run_script:
                                findings.append({"severity": "high", "file": rel, "rule": f"masked-exit-code:{job_id}"})
                            if "REPLACE_WITH" in run_script or "TODO: configure" in run_script:
                                findings.append({"severity": "high", "file": rel, "rule": f"unconfigured-workflow-template:{job_id}"})
            except Exception as exc:  # noqa: BLE001
                findings.append({"severity": "critical", "file": rel, "rule": f"yaml-parse-error:{exc}"})
        else:
            # Pure-stdlib heuristic fallback with syntax sanity and job-level parity when PyYAML is unavailable
            if not raw.strip():
                findings.append({"severity": "critical", "file": rel, "rule": "yaml-parse-error:empty-file"})
                continue
            if "\t" in raw:
                findings.append({"severity": "critical", "file": rel, "rule": "yaml-parse-error:tab-indentation"})
            # Basic bracket balance check outside comments/single-quoted strings
            open_sq, open_cu = 0, 0
            for ln in raw.splitlines():
                stripped_ln = ln.split("#", 1)[0]
                open_sq += stripped_ln.count("[") - stripped_ln.count("]")
                open_cu += stripped_ln.count("{") - stripped_ln.count("}")
                if open_sq < 0 or open_cu < 0:
                    break
            if open_sq != 0 or open_cu != 0:
                findings.append({"severity": "critical", "file": rel, "rule": "yaml-parse-error:unbalanced-brackets"})
            if not re.search(r"^jobs\s*:", raw, flags=re.MULTILINE):
                findings.append({"severity": "high", "file": rel, "rule": "missing-jobs"})
            if not re.search(r"^on\s*:", raw, flags=re.MULTILINE):
                findings.append({"severity": "high", "file": rel, "rule": "missing-on-trigger"})

            if not re.search(r"^permissions\s*:", raw, flags=re.MULTILINE):
                findings.append({"severity": "medium", "file": rel, "rule": "missing-top-level-permissions"})
            elif re.search(r"^permissions\s*:\s*write-all\b", raw, flags=re.MULTILINE):
                findings.append({"severity": "critical", "file": rel, "rule": "excessive-write-all-permissions"})
            if not re.search(r"^concurrency\s*:", raw, flags=re.MULTILINE):
                findings.append({"severity": "low", "file": rel, "rule": "missing-concurrency"})
            if "pull_request_target" in raw and "github.event.pull_request.head" in raw:
                findings.append({"severity": "critical", "file": rel, "rule": "pull_request_target-pr-checkout"})

            current_job = "workflow"
            in_jobs = False
            in_run_block = False
            run_indent = 0
            job_has_timeout: Dict[str, bool] = {}
            for line in raw.splitlines():
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                indent = len(line) - len(line.lstrip(" "))
                if in_run_block and indent <= run_indent and not re.match(r"^\s*-\s+run\s*:", line):
                    in_run_block = False
                if re.match(r"^jobs\s*:", line):
                    in_jobs = True
                    continue
                if in_jobs:
                    if indent == 0:
                        in_jobs = False
                    else:
                        jm = re.match(r"^  ([A-Za-z0-9_-]+)\s*:", line)
                        if jm:
                            current_job = jm.group(1)
                            job_has_timeout.setdefault(current_job, False)
                        if re.match(r"^\s+timeout-minutes\s*:", line):
                            job_has_timeout[current_job] = True
                if re.match(r"^\s*(?:-\s*)?run\s*:\s*[|>]", line):
                    in_run_block = True
                    run_indent = indent
                if re.search(r"continue-on-error\s*:\s*true\b", line):
                    findings.append({"severity": "high", "file": rel, "rule": f"continue-on-error:{current_job}"})
                if re.search(r"\$\{\{\s*github\.event\.(?:issue|pull_request|comment|head_ref)", line) and ("run:" in line or in_run_block):
                    findings.append({"severity": "critical", "file": rel, "rule": f"script-injection:{current_job}"})
                if "|| true" in line:
                    findings.append({"severity": "high", "file": rel, "rule": f"masked-exit-code:{current_job}"})
                if "REPLACE_WITH" in line or "TODO: configure" in line:
                    findings.append({"severity": "high", "file": rel, "rule": f"unconfigured-workflow-template:{current_job}"})

            for jid, has_to in job_has_timeout.items():
                if not has_to:
                    findings.append({"severity": "medium", "file": rel, "rule": f"missing-timeout:{jid}"})

            for match in re.finditer(r"uses:\s*([^\s#]+)", raw):
                uses = match.group(1)
                if "@" in uses and not uses.startswith("./"):
                    ref = uses.split("@", 1)[1]
                    if not re.fullmatch(r"[0-9a-f]{40}", ref):
                        findings.append({"severity": "high", "file": rel, "rule": f"unpinned-action:{uses}"})

    has_blocking = any(f["severity"] in {"critical", "high"} for f in findings)
    return {
        "present": True,
        "workflows": audited,
        "findings": findings,
        "status": "FAIL" if has_blocking else ("WARNING" if findings else "PASS"),
    }


def classify_failure(log_text: str) -> Dict[str, Any]:
    lower = log_text.lower()
    categories: List[str] = []
    rules = [
        ("Historical Resolved Failure", ["superseded by passing run", "historical resolved"]),
        ("Security Failure", ["secret detected", "vulnerability", "cve-", "permission denied on token", "script-injection"]),
        ("Permission Failure", ["permission denied", "eacces", "403 forbidden", "resource not accessible by integration"]),
        ("Missing Resources", ["no such file or directory", "filenotfounderror", "missing fixture", "env var not set"]),
        ("Dependency Failure", ["modulenotfounderror", "cannot find module", "could not resolve", "npm err! eresolve", "lockfile"]),
        ("Environment Failure", ["command not found", "is not recognized as the name of a cmdlet", "unsupported python", "wrong node version"]),
        ("Configuration Failure", ["yaml", "jsondecodeerror", "invalid config", "workflow is not valid"]),
        ("Packaging Failure", ["sha256", "checksum mismatch", "manifest", "zip", "wheel", "sdist"]),
        ("Documentation Failure", ["broken link", "version mismatch", "markdown", "changelog"]),
        ("Build Failure", ["compilation failed", "build failed", "tsc ", "cargo build", "cmake error"]),
        ("Test Failure", ["assertionerror", "test failed", "failures=", "failed (", "unittest", "pytest"]),
        ("Source Code Failure", ["syntaxerror", "typeerror", "nameerror", "indentationerror", "referenceerror"]),
        ("Flaky Tests", ["flaky", "intermittent", "timed out waiting", "race condition"]),
        ("External Service Failure", ["502 bad gateway", "503 service unavailable", "rate limit", "etimedout", "connection reset"]),
        ("Infrastructure Failure", ["no space left on device", "runner lost communication", "out of memory", "oomkilled"]),
    ]
    for category, needles in rules:
        if any(n in lower for n in needles):
            categories.append(category)

    if not categories:
        categories = ["Source Code Failure"]

    return {
        "primary_category": categories[0],
        "matched_categories": categories,
        "requires_root_cause_fix": categories[0] != "Historical Resolved Failure",
    }


def classify_notification(event: Dict[str, Any]) -> str:
    if event.get("security_alert"):
        return "Security Alert"
    if event.get("action_required"):
        return "Action Required"
    if event.get("external_blocker"):
        return "External Blocker"

    latest = str(event.get("latest_conclusion", "")).lower()
    prev = str(event.get("previous_conclusion", "")).lower()
    streak = int(event.get("consecutive_failures", 0) or 0)

    if latest == "success":
        if prev in {"failure", "failed"}:
            return "Successful Recovery"
        if event.get("historical_failure_only"):
            return "Resolved Failure"
        return "Informational Notification"

    if latest in {"failure", "failed", "timed_out"}:
        if streak >= 2:
            return "Repeated Failure"
        if prev == "success":
            return "New Regression"
        return "Active Failure"

    return "Informational Notification"


def parse_skill_frontmatter(skill_md: Path) -> Tuple[Optional[Dict[str, Any]], str, List[str]]:
    raw = read_text(skill_md)
    errors: List[str] = []
    if not raw.startswith("---"):
        return None, raw, ["SKILL.md must begin with YAML frontmatter '---'."]

    parts = raw.split("---", 2)
    if len(parts) < 3:
        return None, raw, ["SKILL.md frontmatter closing '---' delimiter is missing."]

    fm_text = parts[1]
    body = parts[2]
    data: Dict[str, Any] = {}

    try:
        import yaml  # type: ignore

        parsed = yaml.safe_load(fm_text)
        if not isinstance(parsed, dict):
            return None, body, ["SKILL.md frontmatter must be a YAML mapping."]
        data = parsed
    except ImportError:
        # Minimal deterministic fallback parser for standard key: value / metadata
        current_key = None
        for line in fm_text.splitlines():
            if not line.strip():
                continue
            if not line.startswith(" ") and ":" in line:
                k, v = line.split(":", 1)
                k = k.strip()
                v = v.strip()
                if v in {">-", "|", ""}:
                    data[k] = {} if v == "" else ""
                    current_key = k
                else:
                    data[k] = v.strip('"').strip("'")
                    current_key = None
            elif current_key and line.startswith("  "):
                if isinstance(data[current_key], dict) and ":" in line:
                    sk, sv = line.strip().split(":", 1)
                    data[current_key][sk.strip()] = sv.strip().strip('"').strip("'")
                elif isinstance(data[current_key], str):
                    data[current_key] = (data[current_key] + " " + line.strip()).strip()

    return data, body, errors


def validate_skill(skill_root: Path, strict: bool = False, *, gqg_policy: bool = True) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    skill_md = skill_root / "SKILL.md"
    if not skill_md.exists():
        return {"valid": False, "errors": ["Missing SKILL.md"], "warnings": []}

    fm, body, parse_errors = parse_skill_frontmatter(skill_md)
    errors.extend(parse_errors)

    version = get_gqg_version(skill_root) if gqg_policy else gqg_docs.extract_project_facts(skill_root)["dev_version"]

    if fm:
        name = str(fm.get("name", ""))
        desc = str(fm.get("description", ""))
        compat = str(fm.get("compatibility", ""))

        if not name:
            errors.append("Frontmatter 'name' is required.")
        elif len(name) > 64 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
            errors.append("Frontmatter 'name' must be <=64 chars, lowercase alphanumeric with single hyphens.")

        if not desc:
            errors.append("Frontmatter 'description' is required.")
        elif len(desc) > 1024:
            errors.append(f"Frontmatter 'description' exceeds 1024 chars ({len(desc)}).")

        if compat and len(compat) > 500:
            errors.append(f"Frontmatter 'compatibility' exceeds 500 chars ({len(compat)}).")

        meta = fm.get("metadata") or {}
        if isinstance(meta, dict):
            fm_ver = str(meta.get("version", ""))
            if fm_ver and version and fm_ver != version:
                source = "VERSION" if gqg_policy else "the target project version"
                errors.append(f"Version mismatch: SKILL.md metadata.version ({fm_ver}) != {source} ({version}).")
        elif strict:
            warnings.append("metadata block missing or non-dict in SKILL.md.")

    if gqg_policy:
        # Check strict version parity across current-state files (preserving historical entries)
        banner_m = re.search(r"GitHub Quality Governance \(GQG\) v([0-9]+\.[0-9]+\.[0-9]+[^\s`]*)", body)
        if banner_m and banner_m.group(1) != version:
            errors.append(f"Version mismatch: SKILL.md banner v{banner_m.group(1)} != VERSION ({version}).")

        agents_md = skill_root / "AGENTS.md"
        if agents_md.exists():
            agents_txt = read_text(agents_md)
            ag_m = re.search(r"`github-quality-governance`,\s*`V([0-9]+\.[0-9]+\.[0-9]+[^`]*)`", agents_txt)
            if not ag_m:
                errors.append("AGENTS.md missing canonical version header `V<version>`.")
            elif ag_m.group(1) != version:
                errors.append(f"Version mismatch: AGENTS.md V{ag_m.group(1)} != VERSION ({version}).")

        readme = skill_root / "README.md"
        if readme.exists():
            readme_txt = read_text(readme)
            rm_m = re.search(r"\*\*Version:\*\*\s*`([0-9]+\.[0-9]+\.[0-9]+[^`]*)`", readme_txt)
            if not rm_m:
                warnings.append("README.md missing **Version:** `<version>` line.")
            elif rm_m.group(1) != version:
                errors.append(f"Version mismatch: README.md Version {rm_m.group(1)} != VERSION ({version}).")

        changelog = skill_root / "CHANGELOG.md"
        if changelog.exists():
            cl_txt = read_text(changelog)
            if f"## [{version}]" not in cl_txt:
                errors.append(f"CHANGELOG.md missing section header '## [{version}]'.")

        reg_path = skill_root / "compatibility" / "registry.json"
        if reg_path.exists():
            try:
                reg_data = read_json(reg_path)
                if str(reg_data.get("version", "")) != version:
                    errors.append(f"Version mismatch: compatibility/registry.json ({reg_data.get('version')}) != VERSION ({version}).")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Invalid compatibility/registry.json: {exc}")

        mcp_path = skill_root / "integrations" / "mcp" / "gqg_mcp_manifest.json"
        if mcp_path.exists():
            try:
                mcp_data = read_json(mcp_path)
                if str(mcp_data.get("version", "")) != version:
                    errors.append(f"Version mismatch: gqg_mcp_manifest.json ({mcp_data.get('version')}) != VERSION ({version}).")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Invalid gqg_mcp_manifest.json: {exc}")

        docs_index = skill_root / "docs" / "index.html"
        if docs_index.exists():
            di_txt = read_text(docs_index)
            badge_m = re.search(r'data-en="V([0-9]+\.[0-9]+\.[0-9]+[^"\s]*)\b', di_txt)
            if badge_m and badge_m.group(1) != version:
                errors.append(f"Version mismatch: docs/index.html badge V{badge_m.group(1)} != VERSION ({version}).")

        # English-only policy check across core skill artifacts (no Arabic Unicode block U+0600..U+06FF)
        arabic_re = re.compile(r"[\u0600-\u06FF]")
        check_paths = [
            skill_root / "SKILL.md",
            skill_root / "AGENTS.md",
            skill_root / "README.md",
            skill_root / "CHANGELOG.md",
        ]
        for folder in ["policies", "quality-gates", "profiles", "compatibility", "adapters", "integrations", "scripts", "installers", "schemas", "templates"]:
            p = skill_root / folder
            if p.is_dir():
                for f in p.rglob("*"):
                    if f.is_file() and f.suffix in {".md", ".json", ".py", ".mjs", ".ps1", ".sh", ".html", ".css", ".yml", ".yaml", ".mdc"}:
                        if folder == "templates" and f.name.endswith(".ar-en.md"):
                            continue
                        check_paths.append(f)

        for fpath in check_paths:
            if fpath.exists() and arabic_re.search(read_text(fpath)):
                errors.append(f"Language policy violation (non-English script found): {fpath.relative_to(skill_root).as_posix()}")

    # Relative markdown links check in SKILL.md, AGENTS.md, README.md, README.ar.md
    for doc in [skill_root / "SKILL.md", skill_root / "AGENTS.md", skill_root / "README.md", skill_root / "README.ar.md"]:
        if not doc.exists():
            continue
        doc_text = read_text(doc)
        for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", doc_text):
            target = match.group(1).split("#", 1)[0].strip()
            if not target or target.startswith(("http://", "https://", "mailto:")):
                continue
            resolved = (doc.parent / target).resolve()
            if not resolved.exists():
                errors.append(f"Broken relative link in {doc.name}: {target}")

    # Gates & profiles count verification
    gates_file = skill_root / "quality-gates" / "gates.json"
    if gqg_policy and gates_file.exists():
        gates_data = read_json(gates_file)
        if len(gates_data.get("gates", [])) != 12:
            errors.append(f"Expected 12 quality gates, found {len(gates_data.get('gates', []))}.")

    return {
        "valid": len(errors) == 0,
        "version": version,
        "errors": errors,
        "warnings": warnings,
        "body_lines": len(body.splitlines()),
    }


def render_compatibility_matrix(registry: Dict[str, Any]) -> str:
    lines = [
        "# GQG Compatibility Matrix",
        "",
        f"Generated from `compatibility/registry.json` (Version `{registry['version']}`, Updated `{registry['last_updated']}`).",
        "",
        "> **Honesty Rule:** Only platforms verified directly in an actual host runtime carry `Verified`. Platforms whose official docs and paths are integrated without live execution in that vendor binary are labeled `Documented but Untested` or `Prompt-Only`.",
        "",
        "| Platform / Ecosystem | Category | Integration Method | Native Skill | Tools / FS / Term / Git | Classification |",
        "|---|---|---|---|---|---|",
    ]
    for p in registry["platforms"]:
        caps = p["capabilities"]
        cap_str = (
            f"{'Y' if caps['tool_execution'] else 'N'}/"
            f"{'Y' if caps['filesystem'] else 'N'}/"
            f"{'Y' if caps['terminal'] else 'N'}/"
            f"{'Y' if caps['git_github'] else 'N'}"
        )
        lines.append(
            f"| {p['platform_name']} | {p['category']} | {p['integration_method']} | "
            f"{'Yes' if p['native_skill_support'] else 'No'} | {cap_str} | **{p['classification']}** |"
        )
    lines.append("")
    return "\n".join(lines)


def desired_adapters(version: str) -> Dict[str, str]:
    core_note = (
        f"# GitHub Quality Governance (GQG) v{version}\n"
        "# Derived adapter — Canonical source: SKILL.md\n\n"
        "Follow `SKILL.md` and `AGENTS.md` for all Git, CI/CD, security, testing, and release tasks.\n"
        "- Philosophy: Validate Locally. Integrate Safely. Deliver Reliably.\n"
        "- Language Policy: English by Design — Multilingual by Interaction.\n"
        "- Local Validation Entry Point: `python scripts/quality-check.py`\n"
        "- Automatic Documentation Rule: Plan, sync, and verify `README.md` (and `index.html`, linked HTML pages, assets, and translations when HTML docs exist or are configured; skip cleanly otherwise).\n"
        "- Smart Release & Artifact Governance: Discover and verify plugins, executables (`.exe`/installers), packages, archives, versions, freshness, and SHA-256 checksums before authorized release create/update.\n"
        "- Structured PR Workflow: Default to `Issue -> Branch -> Local Gate -> Evidence-Bound PR -> G10 CI -> Clean Merge` (`python scripts/gqg.py pr <audit|scaffold|start|verify|create|merge>`) unless direct `main` push is explicitly authorized.\n"
        "- Gates: G01-G12 with strict statuses (PASS, FAIL, BLOCKED, NOT RUN, NOT APPLICABLE, WARNING, PENDING VERIFICATION).\n"
        "- Prohibitions: Never fabricate test results, skip mandatory gates, use `--no-verify`, force-push without permission, or leak secrets.\n"
    )
    claude_plugin = json.dumps(
        {
            "name": "github-quality-governance",
            "displayName": "GitHub Quality Governance (GQG)",
            "version": version,
            "description": "Universal 12-gate engineering governance, automatic documentation parity, security auditing, and release verification skill.",
            "author": {"name": "Ahmad Ibrahim"},
            "license": "MIT",
            "homepage": "https://github.com/ahmadibrahim4geo/Github-Quality-Governance",
            "keywords": ["github", "quality-gates", "ci-cd", "documentation", "security", "mcp", "agent-skills"],
            "skills": ".",
            "commands": "./adapters/claude/commands",
            "mcpServers": "./.mcp.json",
        },
        indent=2,
    ) + "\n"
    claude_marketplace = json.dumps(
        {
            "$schema": "https://anthropic.com/claude-code/marketplace.schema.json",
            "name": "gqg-marketplace",
            "description": "Official repository catalog for the GitHub Quality Governance (GQG) universal engineering skill.",
            "owner": {"name": "Ahmad Ibrahim"},
            "plugins": [
                {
                    "name": "github-quality-governance",
                    "description": "Universal 12-gate engineering governance, automatic documentation parity, security auditing, and release verification.",
                    "version": version,
                    "author": {"name": "Ahmad Ibrahim"},
                    "category": "developer-tools",
                    "source": "./",
                }
            ],
        },
        indent=2,
    ) + "\n"
    cursor_plugin = json.dumps(
        {
            "name": "github-quality-governance",
            "displayName": "GitHub Quality Governance (GQG)",
            "version": version,
            "description": "Universal 12-gate CI/CD, documentation parity, security, and release governance skill.",
            "license": "MIT",
            "homepage": "https://github.com/ahmadibrahim4geo/Github-Quality-Governance",
            "rules": "./adapters/cursor/gqg.mdc",
            "skills": ".",
            "mcpServers": "./.mcp.json",
        },
        indent=2,
    ) + "\n"
    gemini_ext = json.dumps(
        {
            "name": "github-quality-governance",
            "version": version,
            "description": "Universal 12-gate CI/CD, automatic documentation synchronization, security, and release verification extension.",
            "contextFileName": "AGENTS.md",
            "skills": ".",
            "mcpServers": {
                "github-quality-governance": {
                    "command": "python",
                    "args": ["integrations/mcp/gqg_mcp_server.py"],
                }
            },
        },
        indent=2,
    ) + "\n"
    root_mcp = json.dumps(
        {
            "mcpServers": {
                "github-quality-governance": {
                    "command": "python",
                    "args": ["integrations/mcp/gqg_mcp_server.py"],
                }
            }
        },
        indent=2,
    ) + "\n"
    opencode_cfg = json.dumps(
        {
            "$schema": "https://opencode.ai/config.json",
            "mcp": {
                "servers": {
                    "github-quality-governance": {
                        "type": "local",
                        "command": ["python", "integrations/mcp/gqg_mcp_server.py"],
                        "disabled": False,
                    }
                }
            },
        },
        indent=2,
    ) + "\n"
    kimi_plugin = json.dumps(
        {
            "name": "github-quality-governance",
            "version": version,
            "description": "GitHub Quality Governance (GQG) skill and stdio MCP tool server.",
            "skills": ".",
            "mcpServers": {
                "github-quality-governance": {
                    "command": "python",
                    "args": ["integrations/mcp/gqg_mcp_server.py"],
                }
            },
        },
        indent=2,
    ) + "\n"
    openai_yaml = (
        "interface:\n"
        '  display_name: "GitHub Quality Governance (GQG)"\n'
        '  short_description: "12-gate CI/CD, docs parity, security, and release governance."\n'
        '  icon_small: "./assets/gqg-icon.svg"\n'
        '  icon_large: "./assets/gqg-icon.svg"\n'
        '  brand_color: "#2563EB"\n'
        '  default_prompt: "Use $github-quality-governance to audit repository quality gates, docs parity, and pre-push readiness."\n\n'
        "policy:\n"
        "  allow_implicit_invocation: true\n"
    )
    return {
        ".mcp.json": root_mcp,
        ".claude-plugin/plugin.json": claude_plugin,
        ".claude-plugin/marketplace.json": claude_marketplace,
        ".cursor-plugin/plugin.json": cursor_plugin,
        "gemini-extension.json": gemini_ext,
        "agents/openai.yaml": openai_yaml,
        "adapters/cursor/gqg.mdc": (
            "---\n"
            "description: GitHub Quality Governance (GQG) — CI/CD, pre-push validation, and 12-gate quality assurance.\n"
            "globs:\n"
            "alwaysApply: false\n"
            "---\n\n" + core_note
        ),
        "adapters/windsurf/gqg.md": (
            "---\n"
            "trigger: model_decision\n"
            "description: GitHub Quality Governance (GQG) — CI/CD, automatic documentation parity, security, and 12-gate quality assurance.\n"
            "---\n\n" + core_note
        ),
        "adapters/github-copilot/copilot-instructions.md": core_note,
        "adapters/github-copilot/gqg.instructions.md": (
            "---\n"
            "name: github-quality-governance\n"
            'description: "GitHub Quality Governance (GQG) 12-gate quality assurance, automatic documentation parity, and pre-push verification."\n'
            'applyTo: "**"\n'
            "---\n\n" + core_note
        ),
        "adapters/github-copilot/gqg.agent.md": (
            "---\n"
            "name: github-quality-governance\n"
            'description: "Quality governance specialist enforcing G01-G12, automatic docs synchronization, security auditing, and release integrity."\n'
            "---\n\n"
            f"# GitHub Quality Governance (GQG) Agent v{version}\n\n"
            "Load `SKILL.md`, enforce `modes/contracts.json`, run `python scripts/gqg.py`, and never claim PASS without observed evidence.\n"
        ),
        "adapters/github-copilot/gqg.prompt.md": (
            "---\n"
            "mode: agent\n"
            "description: Run GitHub Quality Governance (GQG) audit, preflight, repair, or release readiness.\n"
            "---\n\n"
            "Load `SKILL.md`, announce Skill + Operating Mode + Scope, execute deterministic local checks (`python scripts/gqg.py gates`), and deliver a commit-bound report in the user's preferred language.\n"
        ),
        "adapters/claude/CLAUDE.md": core_note,
        "adapters/claude/commands/gqg.md": (
            "# /gqg — GitHub Quality Governance\n\n"
            "Activate `SKILL.md` (`github-quality-governance`), announce Mode and Scope, run `python scripts/gqg.py`, and report evidence bound to HEAD SHA.\n"
        ),
        "adapters/gemini/GEMINI.md": core_note,
        "adapters/opencode/opencode.json": opencode_cfg,
        "adapters/qwen/QWEN.md": core_note,
        "adapters/kimi/plugin.json": kimi_plugin,
        "adapters/aider/CONVENTIONS.md": core_note,
        "adapters/continue/.continuerules": core_note,
        "adapters/cline-roo-kilo/gqg.md": core_note,
        "adapters/kiro/gqg.md": core_note,
        "adapters/amazon-q/gqg.md": core_note,
        "adapters/jetbrains/guidelines.md": core_note,
    }


def sync_adapters(skill_root: Path, check_only: bool = False) -> Dict[str, Any]:
    version = get_gqg_version(skill_root)
    registry = read_json(skill_root / "compatibility" / "registry.json")
    expected_files: Dict[str, str] = {
        "compatibility/MATRIX.md": render_compatibility_matrix(registry),
    }
    expected_files.update(desired_adapters(version))

    drifted: List[str] = []
    updated: List[str] = []

    for rel, content in expected_files.items():
        target = skill_root / rel
        existing = read_text(target) if target.exists() else None
        if existing != content:
            drifted.append(rel)
            if not check_only:
                write_lf_text(target, content)
                updated.append(rel)

    return {
        "in_sync": len(drifted) == 0 if check_only else True,
        "drifted": drifted,
        "updated": updated,
    }


def collect_dist_files(skill_root: Path) -> List[Path]:
    include_roots = [
        "SKILL.md",
        "AGENTS.md",
        "README.md",
        "README.ar.md",
        "CHANGELOG.md",
        "LICENSE",
        "VERSION",
        ".mcp.json",
        "gemini-extension.json",
        ".claude-plugin",
        ".cursor-plugin",
        "agents",
        "assets",
        "modes",
        "policies",
        "quality-gates",
        "profiles",
        "schemas",
        "compatibility",
        "adapters",
        "integrations",
        "templates",
        "scripts",
        "installers",
        "docs",
    ]
    exclude_parts = {"__pycache__", ".pytest_cache", ".git", ".gqg", "dist"}
    collected: List[Path] = []
    for item in include_roots:
        p = skill_root / item
        if p.is_file():
            collected.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and not any(part in exclude_parts for part in child.parts):
                    if not child.name.endswith((".pyc", ".pyo")):
                        collected.append(child)
    return sorted(collected, key=lambda x: x.relative_to(skill_root).as_posix())


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _distribution_bytes(path: Path) -> bytes:
    data = path.read_bytes()
    text_extensions = {".md", ".json", ".py", ".mjs", ".sh", ".ps1", ".yml", ".yaml", ".txt", ".mdc", ".html", ".htm", ".css", ".js", ".svg"}
    if path.suffix.lower() in text_extensions or path.name in {"LICENSE", "VERSION", ".continuerules", "CODEOWNERS"}:
        return data.replace(b"\r\n", b"\n")
    return data


def _prune_stale_archives(dist_dir: Path, keep_name: str) -> None:
    for old_zip in dist_dir.glob("github-quality-governance-*.zip"):
        if old_zip.name != keep_name:
            old_zip.unlink()


def build_dist(skill_root: Path, verify: bool = False) -> Dict[str, Any]:
    version = get_gqg_version(skill_root)
    dist_dir = skill_root / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    archive_name = f"github-quality-governance-{version}.zip"
    archive_path = dist_dir / archive_name
    manifest_path = dist_dir / "manifest.json"
    sums_path = dist_dir / "SHA256SUMS"

    files = collect_dist_files(skill_root)
    prefix = "github-quality-governance"

    if not verify:
        _prune_stale_archives(dist_dir, archive_name)
        fixed_dt = (1980, 1, 1, 0, 0, 0)
        entries_meta = []
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for fpath in files:
                rel = fpath.relative_to(skill_root).as_posix()
                arc_name = f"{prefix}/{rel}"
                raw = _distribution_bytes(fpath)
                info = zipfile.ZipInfo(arc_name, date_time=fixed_dt)
                info.create_system = 3
                info.create_version = 20
                info.extract_version = 20
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zf.writestr(info, raw)
                entries_meta.append({"path": arc_name, "sha256": sha256_bytes(raw), "size": len(raw)})

        manifest = {
            "name": "github-quality-governance",
            "version": version,
            "archive": archive_name,
            "file_count": len(entries_meta),
            "files": entries_meta,
        }
        write_lf_text(manifest_path, json.dumps(manifest, indent=2) + "\n")

        archive_sha = sha256_bytes(archive_path.read_bytes())
        manifest_sha = sha256_bytes(manifest_path.read_bytes())
        sums_content = f"{archive_sha}  {archive_name}\n{manifest_sha}  manifest.json\n"
        write_lf_text(sums_path, sums_content)

    # Verify archive safety, manifest validity, source-to-package parity, and SHA256SUMS
    errors: List[str] = []
    if not archive_path.exists() or not manifest_path.exists() or not sums_path.exists():
        return {"ok": False, "errors": ["Missing dist artifacts (zip, manifest.json, or SHA256SUMS)."]}

    # Verify SHA256SUMS strictly (must contain both required entries, no empty file, no traversal)
    required_sum_targets = {archive_name, "manifest.json"}
    seen_sum_targets: Dict[str, str] = {}
    for line in read_text(sums_path).splitlines():
        if not line.strip():
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or not re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            errors.append(f"Malformed SHA256SUMS line: {line}")
            continue
        expected_hash, fname = parts[0].lower(), parts[1].strip()
        if "/" in fname or "\\" in fname or ".." in fname:
            errors.append(f"Unsafe checksum target path: {fname}")
            continue
        if fname in seen_sum_targets:
            errors.append(f"Duplicate SHA256SUMS entry for {fname}")
            continue
        seen_sum_targets[fname] = expected_hash
        target = dist_dir / fname
        if not target.exists():
            errors.append(f"Checksum target missing: {fname}")
        else:
            actual_hash = sha256_bytes(target.read_bytes())
            if actual_hash != expected_hash:
                errors.append(f"SHA-256 mismatch for {fname}: {actual_hash} != {expected_hash}")

    missing_sums = sorted(required_sum_targets - set(seen_sum_targets.keys()))
    if missing_sums:
        errors.append(f"SHA256SUMS missing required entries: {missing_sums}")

    # Verify source-to-package parity & archive path safety
    expected_map: Dict[str, Tuple[str, int]] = {}
    for fpath in files:
        rel = fpath.relative_to(skill_root).as_posix()
        raw = _distribution_bytes(fpath)
        expected_map[f"{prefix}/{rel}"] = (sha256_bytes(raw), len(raw))

    # Verify manifest.json schema and exact metadata/file parity
    try:
        manifest_data = read_json(manifest_path)
    except Exception as exc:  # noqa: BLE001
        manifest_data = None
        errors.append(f"Invalid manifest.json: {exc}")

    if not isinstance(manifest_data, dict):
        errors.append("manifest.json root must be a JSON object.")
    else:
        if manifest_data.get("name") != "github-quality-governance":
            errors.append(f"manifest.json name mismatch: {manifest_data.get('name')}")
        if manifest_data.get("version") != version:
            errors.append(f"manifest.json version mismatch: {manifest_data.get('version')} != {version}")
        if manifest_data.get("archive") != archive_name:
            errors.append(f"manifest.json archive mismatch: {manifest_data.get('archive')} != {archive_name}")
        m_files = manifest_data.get("files")
        if not isinstance(m_files, list) or manifest_data.get("file_count") != len(expected_map) or len(m_files) != len(expected_map):
            errors.append("manifest.json file_count or files list length mismatch.")
        else:
            seen_manifest_paths: set[str] = set()
            for entry in m_files:
                if not isinstance(entry, dict) or not {"path", "sha256", "size"}.issubset(entry.keys()):
                    errors.append("manifest.json entry missing path/sha256/size.")
                    break
                epath = entry["path"]
                if epath in seen_manifest_paths:
                    errors.append(f"Duplicate manifest.json entry: {epath}")
                    break
                seen_manifest_paths.add(epath)
                if epath not in expected_map:
                    errors.append(f"Unexpected manifest.json path: {epath}")
                else:
                    exp_sha, exp_size = expected_map[epath]
                    if entry["sha256"] != exp_sha or entry["size"] != exp_size:
                        errors.append(f"manifest.json metadata mismatch for {epath}")

    content_parity = True
    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            actual_map: Dict[str, Tuple[str, int]] = {}
            for info in zf.infolist():
                if info.filename.startswith("/") or ".." in Path(info.filename).parts:
                    errors.append(f"Unsafe archive path: {info.filename}")
                if info.filename in actual_map:
                    errors.append(f"Duplicate archive entry: {info.filename}")
                data = zf.read(info.filename)
                actual_map[info.filename] = (sha256_bytes(data), len(data))

            if set(actual_map.keys()) != set(expected_map.keys()):
                content_parity = False
                missing = sorted(set(expected_map.keys()) - set(actual_map.keys()))
                extra = sorted(set(actual_map.keys()) - set(expected_map.keys()))
                if missing:
                    errors.append(f"Archive missing source files: {missing[:5]}")
                if extra:
                    errors.append(f"Archive has stale/extra files: {extra[:5]}")
            else:
                for k, exp_meta in expected_map.items():
                    if actual_map[k] != exp_meta:
                        content_parity = False
                        errors.append(f"Parity content mismatch for {k}")
    except (zipfile.BadZipFile, EOFError, OSError) as exc:
        content_parity = False
        errors.append(f"Corrupt or unreadable archive: {exc}")

    archive_sha_now = sha256_bytes(archive_path.read_bytes()) if archive_path.exists() else None
    manifest_sha_now = sha256_bytes(manifest_path.read_bytes()) if manifest_path.exists() else None
    archive_byte_parity = (
        archive_sha_now is not None
        and seen_sum_targets.get(archive_name) == archive_sha_now
        and manifest_sha_now is not None
        and seen_sum_targets.get("manifest.json") == manifest_sha_now
    )

    return {
        "ok": len(errors) == 0,
        "version": version,
        "archive": str(archive_path),
        "file_count": len(files),
        "archive_sha256": archive_sha_now,
        "manifest_sha256": manifest_sha_now,
        "content_parity": content_parity,
        "archive_byte_parity": archive_byte_parity,
        "errors": errors,
    }


def _parse_unittest_output(combined: str, rc: int) -> Dict[str, int]:
    return gqg_profiles.parse_test_output(combined, rc, runner="unittest")


def _check_code_integrity(repo_path: Path, ignore_dirs: List[str], skill_val: Optional[Dict[str, Any]]) -> Tuple[str, str, List[Dict[str, Any]]]:
    cmds: List[Dict[str, Any]] = []
    errors: List[str] = []
    if skill_val and not skill_val["valid"]:
        errors.extend(skill_val["errors"])

    repo_files = _collect_repo_files(repo_path, ignore_dirs)
    py_files = [f for f in repo_files if f.suffix == ".py"]
    json_files = [f for f in repo_files if f.suffix == ".json"]

    for jf in json_files:
        try:
            json.loads(read_text(jf))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"Invalid JSON in {jf.relative_to(repo_path).as_posix()}: {exc}")

    compile_errors = []
    for pf in py_files:
        relative = pf.relative_to(repo_path).as_posix()
        try:
            compile(pf.read_bytes(), relative, "exec")
        except (OSError, SyntaxError, ValueError) as exc:
            compile_errors.append(f"Python compilation failed in {relative}: {exc}")
    if py_files:
        cmds.append({"command": f"Python compile() ({len(py_files)} files)", "exit_code": int(bool(compile_errors))})
    errors.extend(compile_errors)

    if errors:
        return "FAIL", "; ".join(errors[:5]), cmds
    return "PASS", f"Syntax and structural checks passed ({len(py_files)} Python, {len(json_files)} JSON files).", cmds


def evaluate_gates(
    repo_path: Path,
    skill_root: Path,
    mode: str = "GQG Audit",
    run_tests: bool = False,
) -> Dict[str, Any]:
    version = get_gqg_version(skill_root)
    discovery = discover_project(repo_path, skill_root)
    git_info = discovery["git"]
    profiles = discovery["detected_profiles"]
    profiles_cfg = read_json(skill_root / "profiles" / "profiles.json")
    sec = scan_secrets_and_injections(repo_path, profiles_cfg["ignore_directories"])
    wf_audit = audit_github_workflows(repo_path)

    executed_commands: List[Dict[str, Any]] = []
    passed_tests = 0
    failed_tests = 0
    skipped_tests = 0
    blocked_checks = 0
    security_findings = sec["secret_findings"] + sec["injection_findings"] + wf_audit.get("findings", [])

    # Self-governance checks if running against GQG itself
    is_self = _is_gqg_project(repo_path)
    skill_val = validate_skill(repo_path, strict=True, gqg_policy=is_self) if (repo_path / "SKILL.md").exists() else None

    g03_status, g03_summary, g03_cmds = _check_code_integrity(repo_path, profiles_cfg["ignore_directories"], skill_val)
    executed_commands.extend(g03_cmds)

    g04_status = "NOT RUN"
    g04_summary = "Tests not executed in read-only audit."
    module_results: List[Dict[str, Any]] = []
    if run_tests and mode != "GQG Audit":
        project_facts = gqg_docs.extract_project_facts(repo_path, profiles)
        g04_res = gqg_profiles.evaluate_test_gate(
            repo_path, profiles, is_self=is_self, ignore_dirs=profiles_cfg["ignore_directories"],
            native_quality_entry=not is_self and project_facts.get("quickstart_cmd") == "python scripts/quality-check.py",
        )
        g04_status = g04_res["status"]
        g04_summary = g04_res["summary"]
        passed_tests = g04_res["passed"]
        failed_tests = g04_res["failed"]
        skipped_tests = g04_res["skipped"]
        blocked_checks += g04_res["blocked"]
        executed_commands.extend(g04_res["commands"])
        module_results = g04_res["modules"]

    dep_manifests = gqg_profiles.detect_dependency_manifests(repo_path, is_self)
    dep_audit = gqg_profiles.audit_dependencies(repo_path, dep_manifests, is_self)
    dep_note = dep_audit["note"]
    if not sec["clean"] or wf_audit["status"] == "FAIL" or dep_audit["status"] == "FAIL":
        g05_status = "FAIL"
    elif dep_audit["status"] == "BLOCKED":
        g05_status = "BLOCKED"
        blocked_checks += 1
    elif wf_audit["status"] == "WARNING":
        g05_status = "WARNING"
    else:
        g05_status = "PASS"

    g06_status, g06_summary, g06_cmds = gqg_profiles.evaluate_build_gate(
        repo_path,
        profiles,
        is_self=is_self,
        run_builds=(run_tests and mode != "GQG Audit"),
        g03_status=g03_status,
        python_compile_status=("PASS" if g03_cmds[0]["exit_code"] == 0 else "FAIL") if g03_cmds else None,
        ignore_dirs=profiles_cfg["ignore_directories"],
    )
    executed_commands.extend(g06_cmds)
    if g06_status == "BLOCKED":
        blocked_checks += 1

    g07_status = "NOT APPLICABLE"
    g07_summary = "No releaseable packages, plugins, or executables detected."
    pkg_integrity: Dict[str, Any] = {"applicable": False}
    if is_self:
        dist_res = build_dist(repo_path, verify=True)
        rel_res = gqg_release.audit_releaseables(repo_path, check_freshness=False)
        all_g07_errors = list(dist_res.get("errors", [])) + list(rel_res.get("errors", []))
        g07_status = "PASS" if not all_g07_errors else "FAIL"
        g07_summary = "Distribution archive, manifest, plugins, editions, and SHA256SUMS verified." if not all_g07_errors else "; ".join(all_g07_errors)
        pkg_integrity = {"applicable": True, **dist_res, "releaseables": rel_res}
    else:
        rel_res = gqg_release.audit_releaseables(repo_path)
        if rel_res["status"] != "NOT APPLICABLE":
            g07_status = rel_res["status"]
            g07_summary = f"Releaseable targets verified ({len(rel_res['targets'])})." if rel_res["ok"] else "; ".join(rel_res["errors"])
            pkg_integrity = {"applicable": True, "releaseables": rel_res}

    docs_res = gqg_docs.verify_docs(repo_path, skill_root=skill_root, profiles=profiles)
    g08_errors: List[str] = []
    if skill_val and not skill_val["valid"]:
        g08_errors.extend(skill_val["errors"])
    if not docs_res["ok"]:
        g08_errors.extend(docs_res["errors"])

    if g08_errors:
        g08_status = "FAIL"
        g08_summary = "; ".join(g08_errors[:5])
    elif docs_res.get("warnings"):
        g08_status = "WARNING"
        g08_summary = "; ".join(docs_res["warnings"][:5])
    else:
        g08_status = "PASS"
        g08_summary = (
            f"Docs and version consistency verified "
            f"(pages={docs_res['pages_inspected']}, langs={','.join(docs_res['languages'])})."
        )

    staged_check = check_staged_doc_completeness(repo_path) if git_info["is_git_repo"] else {"ok": True, "missing_staged_docs": []}

    g02_status = "PASS"
    g02_summary = f"Operating mode: {mode}"
    pr_cfg = gqg_pr.load_pr_config(repo_path)
    if pr_cfg["configured"] and git_info["is_git_repo"]:
        pr_aud = gqg_pr.audit_pr_readiness(repo_path)
        if not pr_aud["ok"]:
            g02_status = "FAIL"
            g02_summary = "; ".join(pr_aud["errors"][:3])
        else:
            g02_summary = f"Operating mode: {mode}; pr_workflow={pr_aud['strategy']} ({pr_aud['branch']})"

    local_gate_statuses = [g02_status, g03_status, g04_status, g05_status, g06_status, g07_status, g08_status]
    if "FAIL" in local_gate_statuses or not staged_check["ok"]:
        g09_status = "FAIL"
    elif "BLOCKED" in local_gate_statuses:
        g09_status = "BLOCKED"
    elif "NOT RUN" in local_gate_statuses:
        g09_status = "NOT RUN"
    elif "WARNING" in local_gate_statuses:
        g09_status = "WARNING"
    else:
        g09_status = "PASS"

    g09_summary = "Evaluated from G01-G08."
    if not staged_check["ok"]:
        g09_summary = f"Staged code changes lack staged doc updates: {staged_check['missing_staged_docs']}"

    gates = [
        {"id": "G01", "name": "Project Discovery and Baseline", "status": "PASS", "summary": f"Profiles: {', '.join(profiles)}; branch={git_info['branch']}"},
        {"id": "G02", "name": "Requirements and Scope Validation", "status": g02_status, "summary": g02_summary},
        {"id": "G03", "name": "Code and Change Integrity", "status": g03_status, "summary": g03_summary},
        {"id": "G04", "name": "Functional and Automated Testing", "status": g04_status, "summary": g04_summary},
        {"id": "G05", "name": "Security and Dependency Validation", "status": g05_status, "summary": f"Secrets={len(sec['secret_findings'])}, PromptInjectionFindings={len(sec['injection_findings'])}, ReviewedDefensiveFixtures={len(sec['defensive_fixture_findings'])}, WorkflowFindings={len(wf_audit.get('findings', []))}, {dep_note}"},
        {"id": "G06", "name": "Build and Runtime Validation", "status": g06_status, "summary": g06_summary},
        {"id": "G07", "name": "Package and Artifact Integrity", "status": g07_status, "summary": g07_summary},
        {"id": "G08", "name": "Documentation and Version Consistency", "status": g08_status, "summary": g08_summary},
        {"id": "G09", "name": "Local Pre-Push Readiness", "status": g09_status, "summary": g09_summary},
        {"id": "G10", "name": "Remote CI and Integration Validation", "status": "PENDING VERIFICATION" if wf_audit["present"] else "NOT APPLICABLE", "summary": "Remote CI status must be verified on GitHub for target SHA."},
        {"id": "G11", "name": "Release and Deployment Readiness", "status": "NOT RUN", "summary": "Requires G09 and G10 PASS plus release authorization."},
        {"id": "G12", "name": "Post-Release Verification", "status": "NOT RUN", "summary": "Executed after release publication."},
    ]

    if "FAIL" in [g["status"] for g in gates]:
        readiness = "NOT READY"
    elif "BLOCKED" in [g["status"] for g in gates]:
        readiness = "BLOCKED"
    elif g09_status == "PASS" and not git_info["dirty"]:
        readiness = "READY FOR PUSH"
    elif g09_status == "PASS":
        readiness = "READY FOR LOCAL COMMIT"
    else:
        readiness = "PARTIALLY VERIFIED"

    return {
        "schema_version": "1.0.0",
        "gqg_version": version,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repository": {
            "name": discovery["repository_name"],
            "remote_url": git_info["remote_url"],
            "branch": git_info["branch"],
            "commit_sha": git_info["commit_sha"],
            "dirty": git_info["dirty"],
            "working_tree_digest": git_info["working_tree_digest"],
        },
        "operating_mode": mode,
        "task_scope": f"Automated GQG evaluation in {repo_path.name}",
        "detected_profiles": profiles,
        "agent_capabilities": {
            "filesystem": True,
            "terminal": True,
            "git": git_info["is_git_repo"],
        },
        "gates": gates,
        "executed_commands": executed_commands,
        "test_results": {
            "passed": passed_tests,
            "failed": failed_tests,
            "skipped": skipped_tests,
            "blocked": blocked_checks,
        },
        "module_results": module_results,
        "profile_tools": discovery["profile_tools"],
        "root_causes": [],
        "remediation_actions": [],
        "modified_files": git_info["status_lines"],
        "security_findings": security_findings,
        "defensive_fixture_findings": sec["defensive_fixture_findings"],
        "dependency_audit": dep_audit,
        "package_integrity": pkg_integrity,
        "docs_verification": {
            "ok": docs_res["ok"],
            "readme": docs_res["readme"],
            "landing_page": docs_res["landing_page"],
            "protected_app_entrypoints": docs_res["protected_app_entrypoints"],
            "languages": docs_res["languages"],
            "pages_inspected": docs_res["pages_inspected"],
            "errors": docs_res["errors"],
            "warnings": docs_res["warnings"],
        },
        "github_actions": wf_audit,
        "remaining_limitations": [
            "Remote GitHub Actions status (G10) requires online verification after push."
        ],
        "readiness_status": readiness,
    }


def check_staged_doc_completeness(repo_path: Path) -> Dict[str, Any]:
    """Reject staged code-only commits when affected README/docs changes remain unstaged."""
    rc_st, staged_out, error = run_cmd(["git", "diff", "--cached", "--name-only", "-z"], repo_path)
    if rc_st != 0:
        return {"ok": False, "staged_files": [], "missing_staged_docs": [], "reason": error.strip()}
    staged = [path for path in staged_out.split("\0") if path]
    if not staged:
        return {"ok": True, "staged_files": [], "missing_staged_docs": []}

    discovery = gqg_docs.discover_docs(repo_path)
    docs_root = discovery["docs_root"].rstrip("/") + "/"
    known_docs = {discovery["landing_page"], discovery["readme_target"], *discovery["readme_companions"].values(),
                  "CHANGELOG.md", "VERSION", "SKILL.md"}

    def is_documentation(rel: str) -> bool:
        return rel.startswith((docs_root, "README")) or rel in known_docs

    status_rc, status_out, error = run_cmd(["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"], repo_path)
    if status_rc != 0:
        return {"ok": False, "staged_files": staged, "missing_staged_docs": [], "reason": error.strip()}
    unstaged_docs: List[str] = []
    entries = iter(status_out.split("\0"))
    for ln in entries:
        if len(ln) < 4:
            continue
        work_flag = ln[1]
        untracked = ln[:2] == "??"
        rel = ln[3:]
        if "R" in ln[:2] or "C" in ln[:2]:
            next(entries, None)
        if is_documentation(rel) and (work_flag != " " or untracked):
            unstaged_docs.append(rel)

    code_staged = [
        f for f in staged
        if not (is_documentation(f) or f == ".gitignore")
    ]
    if code_staged and unstaged_docs:
        return {
            "ok": False,
            "staged_files": staged,
            "missing_staged_docs": sorted(set(unstaged_docs)),
            "reason": "Code files are staged while modified/untracked documentation remains unstaged.",
        }
    return {"ok": True, "staged_files": staged, "missing_staged_docs": []}


def _export_git_tree(repo_path: Path, tree: str, target: Path) -> None:
    proc = subprocess.run(["git", "archive", "--format=zip", tree], cwd=repo_path, capture_output=True, check=True, timeout=120)
    import io

    with zipfile.ZipFile(io.BytesIO(proc.stdout)) as archive:
        archive.extractall(target)


def _checkout_exact_commit(repo_path: Path, sha: str, ref: str, target: Path) -> None:
    """Give target tests Git metadata without reusing the source index, hooks or filters."""
    local_git_vars = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"], cwd=repo_path, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    env = {key: value for key, value in os.environ.items() if key not in local_git_vars}
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull})
    branch_rc, branch, _ = run_cmd(["git", "rev-parse", "--symbolic-full-name", ref], repo_path)
    branch = branch.strip().removeprefix("refs/heads/") if branch_rc == 0 and branch.strip().startswith("refs/heads/") else ""
    checkout = ["switch", "-c", branch, sha] if branch else ["switch", "--detach", sha]
    commands = [
        ["init", "--quiet", "--template="],
        ["-c", "protocol.file.allow=always", "fetch", "--quiet", "--depth=1", "--no-tags", "--no-recurse-submodules", "--", str(repo_path), sha],
        ["-c", "core.autocrlf=false", *checkout],
    ]
    for command in commands:
        subprocess.run(["git", *command], cwd=target, env=env, capture_output=True, check=True, timeout=120)


def run_preflight(
    repo_path: Path,
    skill_root: Path,
    commits: Optional[List[str]] = None,
    staged_only: bool = False,
) -> Dict[str, Any]:
    """Validate staged index or exact outgoing commits in an isolated clean worktree."""
    repo_path = repo_path.resolve()
    if staged_only:
        staged_res = check_staged_doc_completeness(repo_path)
        rc_tree, tree, error = run_cmd(["git", "write-tree"], repo_path)
        with tempfile.TemporaryDirectory(prefix="gqg-index-") as stage:
            try:
                if rc_tree:
                    raise ValueError(error.strip() or "Cannot write Git index tree")
                _export_git_tree(repo_path, tree.strip(), Path(stage))
                docs_res = gqg_docs.verify_docs(Path(stage), skill_root=skill_root)
            except (ValueError, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
                docs_res = {"ok": False, "errors": [str(exc)], "pages_inspected": 0}
        ok = staged_res["ok"] and docs_res["ok"]
        return {
            "ok": ok,
            "mode": "staged",
            "staged_check": staged_res,
            "docs_verification": {
                "ok": docs_res["ok"],
                "errors": docs_res["errors"],
                "pages_inspected": docs_res["pages_inspected"],
            },
        }

    targets = commits or ["HEAD"]
    commit_reports: List[Dict[str, Any]] = []
    all_ok = True
    for ref in targets:
        rc_sha, sha_out, err_sha = run_cmd(["git", "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"], repo_path)
        if rc_sha != 0:
            all_ok = False
            commit_reports.append({"ref": ref, "ok": False, "error": err_sha.strip() or "Unresolvable git ref"})
            continue
        exact_sha = sha_out.strip()
        with tempfile.TemporaryDirectory(prefix="gqg-preflight-") as tmp:
            export_dir = Path(tmp) / "export"
            export_dir.mkdir(parents=True, exist_ok=True)
            try:
                _checkout_exact_commit(repo_path, exact_sha, ref, export_dir)
            except (OSError, subprocess.SubprocessError) as exc:
                all_ok = False
                commit_reports.append({"ref": ref, "commit_sha": exact_sha, "ok": False, "error": f"Isolated Git checkout failed: {exc}"})
                continue
            report = evaluate_gates(export_dir, skill_root, mode="GQG Preflight", run_tests=True)
            passed = report["readiness_status"] in {"READY FOR PUSH", "READY FOR LOCAL COMMIT"}
            if not passed:
                all_ok = False
            commit_reports.append({
                "ref": ref,
                "commit_sha": exact_sha,
                "ok": passed,
                "readiness_status": report["readiness_status"],
                "gates": report["gates"],
                "test_results": report["test_results"],
                "module_results": report["module_results"],
                "defensive_fixture_findings": report["defensive_fixture_findings"],
                "dependency_audit": report["dependency_audit"],
            })

    return {
        "ok": all_ok,
        "mode": "outgoing",
        "commits": commit_reports,
    }


def enforce_mode_contract(skill_root: Path, mode: str, action: str = "read") -> Dict[str, Any]:
    """Validate an action against the formal 14-mode contract in modes/contracts.json."""
    contracts_path = skill_root / "modes" / "contracts.json"
    if not contracts_path.is_file():
        return {"allowed": False, "mode": mode, "action": action, "reason": "Missing modes/contracts.json."}
    data = read_json(contracts_path)
    by_id = {m["id"].lower(): m for m in data.get("modes", [])}
    contract = by_id.get(mode.strip().lower())
    if not contract:
        return {"allowed": False, "mode": mode, "action": action, "reason": f"Unknown operating mode: {mode}"}
    if action == "write" and not contract.get("allow_mutation", False):
        return {
            "allowed": False,
            "mode": contract["id"],
            "action": action,
            "contract": contract,
            "reason": f"Mutation rejected by contract: {contract['id']} has allow_mutation=false.",
        }
    allowed_tools = set(contract.get("allowed_tools", []))
    if action not in allowed_tools:
        return {
            "allowed": False,
            "mode": contract["id"],
            "action": action,
            "contract": contract,
            "reason": f"Action '{action}' is not in allowed_tools for {contract['id']}.",
        }
    return {"allowed": True, "mode": contract["id"], "action": action, "contract": contract, "reason": "Action permitted by mode contract."}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="gqg", description="GitHub Quality Governance (GQG) CLI")
    parser.add_argument("--skill-root", type=Path, default=REPO_ROOT_DEFAULT, help="Path to GQG skill root")
    sub = parser.add_subparsers(dest="command", required=True)

    p_inv = sub.add_parser("invoke", help="Parse invocation text and route mode")
    p_inv.add_argument("text", help="Prompt or command text")
    p_inv.add_argument("--source-type", default="user_prompt", choices=["user_prompt", "explicit_skill_call", "log", "quote", "untrusted_file"])
    p_inv.add_argument("--no-slash", action="store_true", help="Simulate host without slash command support")

    p_disc = sub.add_parser("discover", help="Discover target repository baseline and profiles")
    p_disc.add_argument("--repo", type=Path, default=Path.cwd())

    p_audit = sub.add_parser("audit", help="Run security, secret, and workflow audit")
    p_audit.add_argument("--repo", type=Path, default=Path.cwd())

    p_gates = sub.add_parser("gates", help="Evaluate G01-G12 and emit evidence report")
    p_gates.add_argument("--repo", type=Path, default=Path.cwd())
    p_gates.add_argument("--mode", default="GQG Audit")
    p_gates.add_argument("--run-tests", action="store_true")
    p_gates.add_argument("--out", type=Path, default=None)

    p_fail = sub.add_parser("classify-failure", help="Classify failure log into canonical root cause")
    p_fail.add_argument("log_text")

    p_notif = sub.add_parser("classify-notification", help="Classify GitHub notification JSON")
    p_notif.add_argument("event_json")

    p_val = sub.add_parser("validate-skill", help="Validate Agent Skills spec and parity")
    p_val.add_argument("--strict", action="store_true")

    p_sync = sub.add_parser("sync-adapters", help="Synchronize compatibility matrix and adapters")
    p_sync.add_argument("--check", action="store_true")

    p_dist = sub.add_parser("build-dist", help="Build or verify release ZIP and SHA256SUMS")
    p_dist.add_argument("--verify", action="store_true")

    p_docs = sub.add_parser("docs", help="Plan, sync, verify, or preview project documentation and HTML graph")
    docs_sub = p_docs.add_subparsers(dest="docs_action", required=True)
    for dact in ["plan", "sync", "verify", "preview"]:
        dp = docs_sub.add_parser(dact)
        dp.add_argument("--repo", type=Path, default=Path.cwd())
        if dact in {"plan", "sync", "verify"}:
            dp.add_argument("--html-docs", choices=["if_present", "always", "disabled"], default=None)
        if dact == "preview":
            dp.add_argument("--port", type=int, default=0)
            dp.add_argument("--verify-routes", action="store_true")

    p_rel = sub.add_parser("release", help="Inspect releaseable plugins/EXEs/packages or publish/update a GitHub Release")
    rel_sub = p_rel.add_subparsers(dest="release_action", required=True)
    p_rel_ins = rel_sub.add_parser("inspect", help="Audit all releaseable targets against latest version and edits")
    p_rel_ins.add_argument("--repo", type=Path, default=Path.cwd())
    p_rel_ins.add_argument("--version", default=None)
    p_rel_ins.add_argument("--no-freshness", action="store_true")
    p_rel_pub = rel_sub.add_parser("publish", help="Plan, create, or update a GitHub Release with verified assets")
    p_rel_pub.add_argument("--repo", type=Path, default=Path.cwd())
    p_rel_pub.add_argument("--tag", required=True)
    p_rel_pub.add_argument("--title", default=None)
    p_rel_pub.add_argument("--notes-file", type=Path, default=None)
    p_rel_pub.add_argument("--asset", action="append", type=Path, default=None)
    p_rel_pub.add_argument("--authorized", action="store_true")
    p_rel_pub.add_argument("--execute", action="store_true")
    p_rel_pub.add_argument("--no-verify", action="store_true")
    p_rel_pub.add_argument("--repository", default=None)

    p_pr = sub.add_parser("pr", help="Structured Pull Request workflow (audit, scaffold, start, verify, create, merge)")
    pr_sub = p_pr.add_subparsers(dest="pr_action", required=True)

    p_pr_aud = pr_sub.add_parser("audit", help="Read-only PR workflow readiness audit")
    p_pr_aud.add_argument("--repo", type=Path, default=Path.cwd())
    p_pr_aud.add_argument("--check-remote", action="store_true")

    p_pr_scf = pr_sub.add_parser("scaffold", help="Create missing .github PR/Issue templates")
    p_pr_scf.add_argument("--repo", type=Path, default=Path.cwd())
    p_pr_scf.add_argument("--bilingual", choices=["ar"], default=None)
    p_pr_scf.add_argument("--force", action="store_true")

    p_pr_st = pr_sub.add_parser("start", help="Create clean topic branch and optional linked GitHub Issue")
    p_pr_st.add_argument("--repo", type=Path, default=Path.cwd())
    p_pr_st.add_argument("--type", dest="branch_type", required=True)
    p_pr_st.add_argument("--slug", required=True)
    p_pr_st.add_argument("--issue", type=int, default=None)
    p_pr_st.add_argument("--issue-title", default=None)
    p_pr_st.add_argument("--issue-body", default="")
    p_pr_st.add_argument("--base", default=None)
    p_pr_st.add_argument("--authorized", action="store_true")
    p_pr_st.add_argument("--execute", action="store_true")

    p_pr_ver = pr_sub.add_parser("verify", help="Verify PR branch, local gates, docs, and generate evidence summary")
    p_pr_ver.add_argument("--repo", type=Path, default=Path.cwd())
    p_pr_ver.add_argument("--base", default=None)
    p_pr_ver.add_argument("--skip-preflight", action="store_true")

    p_pr_cr = pr_sub.add_parser("create", help="Plan (DRY_RUN) or execute evidence-bound PR creation")
    p_pr_cr.add_argument("--repo", type=Path, default=Path.cwd())
    p_pr_cr.add_argument("--title", required=True)
    p_pr_cr.add_argument("--body", default=None)
    p_pr_cr.add_argument("--closes", type=int, default=None)
    p_pr_cr.add_argument("--base", default=None)
    p_pr_cr.add_argument("--draft", action="store_true")
    p_pr_cr.add_argument("--authorized", action="store_true")
    p_pr_cr.add_argument("--execute", action="store_true")

    p_pr_mg = pr_sub.add_parser("merge", help="Plan (DRY_RUN) or execute G10-verified PR merge and branch sync")
    p_pr_mg.add_argument("--repo", type=Path, default=Path.cwd())
    p_pr_mg.add_argument("--pr", type=int, required=True)
    p_pr_mg.add_argument("--strategy", choices=["merge", "squash", "rebase"], default=None)
    p_pr_mg.add_argument("--wait-ci", action="store_true")
    p_pr_mg.add_argument("--delete-branch", dest="delete_branch", action="store_true", default=None)
    p_pr_mg.add_argument("--no-delete-branch", dest="delete_branch", action="store_false")
    p_pr_mg.add_argument("--require-workflow", action="append", default=None)
    p_pr_mg.add_argument("--authorized", action="store_true")
    p_pr_mg.add_argument("--execute", action="store_true")

    p_pre = sub.add_parser("preflight", help="Verify staged index or exact outgoing commit(s) before push")
    p_pre.add_argument("--repo", type=Path, default=Path.cwd())
    p_pre.add_argument("--staged", action="store_true")
    p_pre.add_argument("--commit", action="append", default=None, help="Commit/ref SHA to verify in isolated clean export")

    p_self = sub.add_parser("self-check", help="Run independent self-governance verification on GQG")
    p_self.add_argument("--repo", type=Path, default=REPO_ROOT_DEFAULT)

    p_mode = sub.add_parser("mode-check", help="Validate and enforce a formal 14-mode contract")
    p_mode.add_argument("--mode", required=True)
    p_mode.add_argument("--action", default="read")

    p_lic = sub.add_parser("license-audit", help="Audit project/dependency licenses, SBOMs, and build provenance")
    p_lic.add_argument("--repo", type=Path, default=Path.cwd())

    p_bench = sub.add_parser("benchmark-accuracy", help="Measure evaluator precision/recall on positive+negative corpus")
    p_bench.add_argument("--repo", type=Path, default=REPO_ROOT_DEFAULT)

    p_elog = sub.add_parser("execution-log", help="Read or append resumable execution log entries under .gqg/")
    p_elog.add_argument("--repo", type=Path, default=Path.cwd())
    p_elog.add_argument("--step-id", default=None)
    p_elog.add_argument("--status", default="PASS")
    p_elog.add_argument("--summary", default="")

    p_gh = sub.add_parser("github-check", help="Inspect remote GitHub runs for exact target commit SHA (G10)")
    p_gh.add_argument("--require-workflow", action="append", help="Require this workflow name to succeed on the target SHA")
    p_gh.add_argument("--repo", type=Path, default=Path.cwd())
    p_gh.add_argument("--sha", default=None)
    release_stage = p_gh.add_mutually_exclusive_group()
    release_stage.add_argument("--check-release-ready", metavar="TAG", help="Check version, local preflight, and remote CI prerequisites (G11)")
    release_stage.add_argument("--verify-published-release", metavar="TAG", help="Check published asset digests and download contents (G12)")
    p_gh.add_argument("--authorized", action="store_true", help="Record explicit release authorization for G11")

    args = parser.parse_args(argv)
    skill_root = args.skill_root.resolve()

    if args.command == "invoke":
        res = route_invocation(args.text, source_type=args.source_type, supports_slash=not args.no_slash)
        print(json.dumps(res, indent=2))
        return 0 if res["activated"] else 2

    if args.command == "discover":
        res = discover_project(args.repo.resolve(), skill_root)
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "audit":
        repo = args.repo.resolve()
        profiles_cfg = read_json(skill_root / "profiles" / "profiles.json")
        sec = scan_secrets_and_injections(repo, profiles_cfg["ignore_directories"])
        wf = audit_github_workflows(repo)
        res = {"security": sec, "github_actions": wf}
        print(json.dumps(res, indent=2))
        ok = sec["clean"] and wf["status"] in {"PASS", "NOT APPLICABLE", "WARNING"}
        return 0 if ok else 1

    if args.command == "gates":
        res = evaluate_gates(args.repo.resolve(), skill_root, mode=args.mode, run_tests=args.run_tests)
        out_str = json.dumps(res, indent=2)
        if args.out:
            args.out.write_text(out_str + "\n", encoding="utf-8")
        print(out_str)
        return 0 if res["readiness_status"] in {"READY FOR LOCAL COMMIT", "READY FOR PUSH", "READY FOR MERGE", "READY FOR RELEASE"} else 1

    if args.command == "classify-failure":
        print(json.dumps(classify_failure(args.log_text), indent=2))
        return 0

    if args.command == "classify-notification":
        ev = json.loads(args.event_json)
        print(json.dumps({"classification": classify_notification(ev)}, indent=2))
        return 0

    if args.command == "validate-skill":
        res = validate_skill(skill_root, strict=args.strict)
        print(json.dumps(res, indent=2))
        return 0 if res["valid"] else 1

    if args.command == "sync-adapters":
        res = sync_adapters(skill_root, check_only=args.check)
        print(json.dumps(res, indent=2))
        return 0 if res["in_sync"] else 1

    if args.command == "build-dist":
        res = build_dist(skill_root, verify=args.verify)
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1

    if args.command == "docs":
        repo = args.repo.resolve()
        disc = discover_project(repo, skill_root)
        profs = disc["detected_profiles"]
        if args.docs_action == "plan":
            res = gqg_docs.plan_docs_sync(repo, skill_root=skill_root, profiles=profs, html_docs_mode=args.html_docs)
            res_out = {k: v for k, v in res.items() if k != "candidate_files"}
            res_out["candidate_paths"] = sorted(res["candidate_files"].keys())
            print(json.dumps(res_out, indent=2))
            return 0
        if args.docs_action == "sync":
            res = gqg_docs.sync_docs(repo, skill_root=skill_root, profiles=profs, html_docs_mode=args.html_docs)
            print(json.dumps(res, indent=2))
            ver = res.get("verification", {})
            return 0 if (not res.get("error") and ver.get("ok", True)) else 1
        if args.docs_action == "verify":
            res = gqg_docs.verify_docs(repo, skill_root=skill_root, profiles=profs, html_docs_mode=args.html_docs)
            print(json.dumps(res, indent=2))
            return 0 if res["ok"] else 1
        if args.docs_action == "preview":
            res = gqg_docs.preview_docs(repo, port=args.port, verify_routes=args.verify_routes)
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1

    if args.command == "release":
        repo = args.repo.resolve()
        if args.release_action == "inspect":
            res = gqg_release.audit_releaseables(repo, expected_version=args.version, check_freshness=not args.no_freshness)
            print(json.dumps(res, indent=2))
            return 0 if res["ok"] else 1
        if args.release_action == "publish":
            res = gqg_release.publish_github_release(
                repo,
                args.tag,
                title=args.title,
                notes_file=args.notes_file,
                assets=args.asset,
                authorized=args.authorized,
                execute=args.execute,
                verify_after=not args.no_verify,
                repository=args.repository,
            )
            print(json.dumps(res, indent=2))
            return 0 if res["status"] in {"PASS", "DRY_RUN_READY"} else 1

    if args.command == "pr":
        repo = args.repo.resolve()
        if args.pr_action == "audit":
            res = gqg_pr.audit_pr_readiness(repo, check_remote=args.check_remote)
            print(json.dumps(res, indent=2))
            return 0 if res["ok"] else 1
        if args.pr_action == "scaffold":
            res = gqg_pr.scaffold_github_templates(repo, skill_root, bilingual=args.bilingual, force=args.force)
            print(json.dumps(res, indent=2))
            return 0 if res["ok"] else 1
        if args.pr_action == "start":
            res = gqg_pr.start_pr_branch(
                repo,
                branch_type=args.branch_type,
                slug=args.slug,
                issue=args.issue,
                issue_title=args.issue_title,
                issue_body=args.issue_body,
                base=args.base,
                authorized=args.authorized,
                execute=args.execute,
            )
            print(json.dumps(res, indent=2))
            return 0 if res["ok"] else 1
        if args.pr_action == "verify":
            res = gqg_pr.verify_pr_branch(
                repo,
                skill_root,
                base=args.base,
                run_preflight=False if args.skip_preflight else None,
            )
            print(json.dumps(res, indent=2))
            return 0 if res["ok"] else 1
        if args.pr_action == "create":
            res = gqg_pr.create_pr(
                repo,
                skill_root,
                title=args.title,
                body=args.body,
                closes=args.closes,
                base=args.base,
                draft=args.draft,
                authorized=args.authorized,
                execute=args.execute,
            )
            print(json.dumps(res, indent=2))
            return 0 if res["ok"] else 1
        if args.pr_action == "merge":
            res = gqg_pr.merge_pr(
                repo,
                pr_number=args.pr,
                strategy=args.strategy,
                wait_ci=args.wait_ci,
                delete_branch=args.delete_branch,
                authorized=args.authorized,
                execute=args.execute,
                require_workflow=args.require_workflow,
            )
            print(json.dumps(res, indent=2))
            return 0 if res["ok"] else 1

    if args.command == "preflight":
        res = run_preflight(args.repo.resolve(), skill_root, commits=args.commit, staged_only=args.staged)
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1

    if args.command == "self-check":
        import gqg_self_verifier  # noqa: E402

        res = gqg_self_verifier.run_independent_self_check(args.repo.resolve())
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1

    if args.command == "mode-check":
        res = enforce_mode_contract(skill_root, args.mode, args.action)
        print(json.dumps(res, indent=2))
        return 0 if res["allowed"] else 1

    if args.command == "license-audit":
        res = gqg_profiles.audit_licenses_and_provenance(args.repo.resolve())
        print(json.dumps(res, indent=2))
        return 0 if res["status"] in {"PASS", "WARNING"} else 1

    if args.command == "benchmark-accuracy":
        import gqg_self_verifier  # noqa: E402

        res = gqg_self_verifier.benchmark_evaluator_accuracy(args.repo.resolve())
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1

    if args.command == "execution-log":
        import gqg_self_verifier  # noqa: E402

        repo = args.repo.resolve()
        if args.step_id:
            gqg_self_verifier.record_execution_step(repo, args.step_id, args.status, args.summary)
        print(json.dumps(gqg_self_verifier.read_execution_log(repo), indent=2))
        return 0

    if args.command == "github-check":
        import gqg_github  # noqa: E402

        repo = args.repo.resolve()
        git_info = inspect_git_baseline(repo)
        target_sha = args.sha or git_info["commit_sha"]
        parsed = gqg_github.parse_github_remote(git_info.get("remote_url"))
        if not parsed:
            print(json.dumps({"status": "NOT APPLICABLE", "reason": "No GitHub remote configured."}))
            return 0
        owner, rname = parsed
        release_tag = args.check_release_ready or args.verify_published_release
        dist = None
        if release_tag:
            if release_tag != f"v{get_gqg_version(repo)}":
                print(json.dumps({"status": "FAIL", "reason": "Release tag must match local VERSION."}))
                return 1
            dist = build_dist(repo, verify=True)
            if not dist["ok"]:
                print(json.dumps({"status": "FAIL", "errors": dist["errors"]}, indent=2))
                return 1
        if args.verify_published_release and dist:
            files = [Path(dist["archive"]), repo / "dist/manifest.json", repo / "dist/SHA256SUMS"]
            checksums = {path.name: sha256_bytes(path.read_bytes()) for path in files}
            res = gqg_github.verify_release_downloads(f"{owner}/{rname}", release_tag, checksums)
            print(json.dumps(res, indent=2))
            return 0 if res["status"] == "PASS" else 1
        if not target_sha or not re.fullmatch(r"[0-9a-fA-F]{40}", target_sha):
            print(json.dumps({"status": "BLOCKED", "reason": "A full Git commit SHA is required."}))
            return 1
        fetched = gqg_github.fetch_github_json(f"repos/{owner}/{rname}/actions/runs?head_sha={target_sha}&per_page=100")
        if not fetched["ok"]:
            print(json.dumps({"status": "BLOCKED", "target_sha": target_sha, **fetched}, indent=2))
            return 1
        runs = fetched["data"].get("workflow_runs", [])
        res = gqg_github.evaluate_g10_remote_ci(target_sha, runs, args.require_workflow)
        if args.check_release_ready:
            if not args.require_workflow or target_sha != git_info["commit_sha"]:
                print(json.dumps({"status": "BLOCKED", "reason": "Release checks require the checked-out SHA and at least one required workflow."}))
                return 1
            preflight = run_preflight(repo, skill_root, commits=[target_sha])
            res = gqg_github.evaluate_g11_release(repo, release_tag, "PASS" if preflight["ok"] else "FAIL",
                                                  res["status"], bool(dist and dist["ok"]), args.authorized)
        print(json.dumps(res, indent=2))
        return 0 if res["status"] == "PASS" else 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
