#!/usr/bin/env python3
"""
GitHub Quality Governance (GQG) - Unified Deterministic CLI Engine.

Zero-dependency Python 3.9+ engine implementing:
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
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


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
]

MODE_KEYWORDS = {
    "GQG Help": ["help", "usage", "modes", "how to use", "\u0645\u0633\u0627\u0639\u062f\u0629"],
    "GQG Setup": ["setup", "install", "init", "configure", "\u0625\u0639\u062f\u0627\u062f", "\u062a\u062b\u0628\u064a\u062a"],
    "GQG Improve": ["improve", "upgrade", "enhance", "\u062a\u062d\u0633\u064a\u0646"],
    "GQG Repair": ["repair", "fix", "debug", "broken", "failing", "failure", "\u0625\u0635\u0644\u0627\u062d"],
    "GQG Preflight": ["preflight", "pre-push", "prepush", "before push", "commit", "push", "\u0642\u0628\u0644 \u0627\u0644\u0631\u0641\u0639"],
    "GQG Review": ["review", "pr review", "diff", "\u0645\u0631\u0627\u062c\u0639\u0629"],
    "GQG Security": ["security", "secret", "vulnerability", "cve", "audit security", "\u0623\u0645\u0646", "\u0623\u0633\u0631\u0627\u0631"],
    "GQG CI": ["ci", "workflow", "actions", "github actions"],
    "GQG CD": ["cd", "deploy", "deployment", "delivery", "\u0646\u0634\u0631"],
    "GQG Release": ["release", "tag", "package", "dist", "\u0625\u0635\u062f\u0627\u0631"],
    "GQG Monitor": ["monitor", "status", "notifications", "alerts", "\u0645\u0631\u0627\u0642\u0628\u0629", "\u0625\u0634\u0639\u0627\u0631\u0627\u062a"],
    "GQG Report": ["report", "summary", "evidence", "\u062a\u0642\u0631\u064a\u0631"],
    "GQG Full": ["full", "complete", "end-to-end", "\u0634\u0627\u0645\u0644"],
    "GQG Audit": ["audit", "inspect", "diagnose", "check", "\u0641\u062d\u0635"],
}


def write_lf_text(path: Path, text: str) -> None:
    """Write UTF-8 text with LF line endings (compatible with Python 3.9+)."""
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
            r"\b(?:quality\s+gate|pre-?push|github\s+actions|ci/cd\s+governance|release\s+readiness)\b",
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
        dirs[:] = sorted([d for d in dirs if d not in ignore_set])
        for name in sorted(filenames):
            files.append(Path(root) / name)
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
        "workflows": workflows,
        "githooks": hooks,
        "has_agents_md": (repo_path / "AGENTS.md").exists(),
        "has_readme": (repo_path / "README.md").exists(),
        "file_count": len(files),
    }


def scan_secrets_and_injections(repo_path: Path, ignore_dirs: List[str]) -> Dict[str, Any]:
    files = _collect_repo_files(repo_path, ignore_dirs)
    secret_findings: List[Dict[str, Any]] = []
    injection_findings: List[Dict[str, Any]] = []
    is_gqg_self = (repo_path / "SKILL.md").exists() and (repo_path / "quality-gates" / "gates.json").exists()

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

        for line_no, line in enumerate(content.splitlines(), start=1):
            if "GQG_ALLOW_PLACEHOLDER" in line or "EXAMPLE_ONLY" in line:
                continue
            for label, pat in SECRET_PATTERNS:
                if pat.search(line):
                    secret_findings.append(
                        {"type": "secret", "rule": label, "file": rel, "line": line_no}
                    )
            for pat in INJECTION_PATTERNS:
                if pat.search(line) and not rel.startswith("policies/"):
                    injection_findings.append(
                        {"type": "prompt_injection_pattern", "file": rel, "line": line_no}
                    )

    return {
        "secret_findings": secret_findings,
        "injection_findings": injection_findings,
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


def validate_skill(skill_root: Path, strict: bool = False) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []
    skill_md = skill_root / "SKILL.md"
    if not skill_md.exists():
        return {"valid": False, "errors": ["Missing SKILL.md"], "warnings": []}

    fm, body, parse_errors = parse_skill_frontmatter(skill_md)
    errors.extend(parse_errors)

    version = get_gqg_version(skill_root)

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
            if fm_ver and fm_ver != version:
                errors.append(f"Version mismatch: SKILL.md metadata.version ({fm_ver}) != VERSION ({version}).")
        elif strict:
            warnings.append("metadata block missing or non-dict in SKILL.md.")

    # English-only policy check across core skill artifacts (no Arabic Unicode block U+0600..U+06FF)
    arabic_re = re.compile(r"[\u0600-\u06FF]")
    check_paths = [
        skill_root / "SKILL.md",
        skill_root / "AGENTS.md",
        skill_root / "README.md",
        skill_root / "CHANGELOG.md",
    ]
    for folder in ["policies", "quality-gates", "profiles", "compatibility", "adapters", "integrations", "scripts", "installers"]:
        p = skill_root / folder
        if p.is_dir():
            for f in p.rglob("*"):
                if f.is_file() and f.suffix in {".md", ".json", ".py", ".mjs", ".ps1", ".sh", ".html", ".css", ".yml", ".yaml", ".mdc"}:
                    check_paths.append(f)

    for fpath in check_paths:
        if fpath.exists() and arabic_re.search(read_text(fpath)):
            errors.append(f"Language policy violation (non-English script found): {fpath.relative_to(skill_root).as_posix()}")

    # Relative markdown links check in SKILL.md, AGENTS.md, README.md
    for doc in [skill_root / "SKILL.md", skill_root / "AGENTS.md", skill_root / "README.md"]:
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
    if gates_file.exists():
        gates_data = read_json(gates_file)
        if len(gates_data.get("gates", [])) != 12:
            errors.append(f"Expected 12 quality gates, found {len(gates_data.get('gates', []))}.")

    # Check README and CHANGELOG version reference
    readme = skill_root / "README.md"
    if readme.exists() and version not in read_text(readme):
        warnings.append(f"README.md does not mention current version {version}.")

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
        "- Gates: G01-G12 with strict statuses (PASS, FAIL, BLOCKED, NOT RUN, NOT APPLICABLE, WARNING, PENDING VERIFICATION).\n"
        "- Prohibitions: Never fabricate test results, skip mandatory gates, use `--no-verify`, force-push without permission, or leak secrets.\n"
    )
    return {
        "adapters/cursor/gqg.mdc": (
            "---\n"
            "description: GitHub Quality Governance (GQG) — CI/CD, pre-push validation, and 12-gate quality assurance.\n"
            "globs:\n"
            "alwaysApply: false\n"
            "---\n\n" + core_note
        ),
        "adapters/windsurf/gqg.md": core_note,
        "adapters/github-copilot/copilot-instructions.md": core_note,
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
        "CHANGELOG.md",
        "LICENSE",
        "VERSION",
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
        fixed_dt = (1980, 1, 1, 0, 0, 0)
        entries_meta = []
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for fpath in files:
                rel = fpath.relative_to(skill_root).as_posix()
                arc_name = f"{prefix}/{rel}"
                raw = fpath.read_bytes()
                # Normalize line endings in text files for cross-OS reproducibility
                if fpath.suffix in {".md", ".json", ".py", ".mjs", ".sh", ".yml", ".yaml", ".txt", ".mdc"} or fpath.name in {"LICENSE", "VERSION", ".continuerules"}:
                    raw = raw.replace(b"\r\n", b"\n")
                info = zipfile.ZipInfo(arc_name, date_time=fixed_dt)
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
        raw = fpath.read_bytes()
        if fpath.suffix in {".md", ".json", ".py", ".mjs", ".sh", ".yml", ".yaml", ".txt", ".mdc"} or fpath.name in {"LICENSE", "VERSION", ".continuerules"}:
            raw = raw.replace(b"\r\n", b"\n")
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
                missing = sorted(set(expected_map.keys()) - set(actual_map.keys()))
                extra = sorted(set(actual_map.keys()) - set(expected_map.keys()))
                if missing:
                    errors.append(f"Archive missing source files: {missing[:5]}")
                if extra:
                    errors.append(f"Archive has stale/extra files: {extra[:5]}")
            else:
                for k, exp_meta in expected_map.items():
                    if actual_map[k] != exp_meta:
                        errors.append(f"Parity content mismatch for {k}")
    except (zipfile.BadZipFile, EOFError, OSError) as exc:
        errors.append(f"Corrupt or unreadable archive: {exc}")

    return {
        "ok": len(errors) == 0,
        "version": version,
        "archive": str(archive_path),
        "file_count": len(files),
        "archive_sha256": sha256_bytes(archive_path.read_bytes()) if archive_path.exists() else None,
        "errors": errors,
    }


def _parse_unittest_output(combined: str, rc: int) -> Dict[str, int]:
    ran_m = re.search(r"Ran\s+(\d+)\s+test", combined)
    total = int(ran_m.group(1)) if ran_m else 0
    fail_m = re.search(r"failures=(\d+)", combined)
    err_m = re.search(r"errors=(\d+)", combined)
    skip_m = re.search(r"skipped=(\d+)", combined)
    xfail_m = re.search(r"expected failures=(\d+)", combined)
    unexp_m = re.search(r"unexpected successes=(\d+)", combined)

    failures = int(fail_m.group(1)) if fail_m else 0
    errors = int(err_m.group(1)) if err_m else 0
    skipped = int(skip_m.group(1)) if skip_m else 0
    xfail = int(xfail_m.group(1)) if xfail_m else 0
    unexpected_success = int(unexp_m.group(1)) if unexp_m else 0

    failed_total = failures + errors + unexpected_success
    if rc != 0 and failed_total == 0:
        failed_total = max(1, total)

    passed = max(0, total - failed_total - skipped - xfail)
    return {
        "total": total,
        "passed": passed,
        "failed": failed_total,
        "skipped": skipped,
    }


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

    for pf in py_files:
        rc, _, err = run_cmd([sys.executable, "-m", "py_compile", str(pf)], repo_path, timeout=30)
        if rc != 0:
            errors.append(f"Python syntax error in {pf.relative_to(repo_path).as_posix()}: {err.strip()}")
    if py_files:
        cmds.append({"command": f"python -m py_compile ({len(py_files)} files)", "exit_code": 0 if not errors else 1})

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
    is_self = (repo_path / "SKILL.md").exists() and (repo_path / "quality-gates" / "gates.json").exists()
    skill_val = validate_skill(repo_path, strict=True) if (repo_path / "SKILL.md").exists() else None

    g03_status, g03_summary, g03_cmds = _check_code_integrity(repo_path, profiles_cfg["ignore_directories"], skill_val)
    executed_commands.extend(g03_cmds)

    g04_status = "NOT RUN"
    g04_summary = "Tests not executed in read-only audit."
    if run_tests and mode != "GQG Audit":
        if is_self or (repo_path / "tests").is_dir():
            rc, out, err = run_cmd([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"], repo_path, timeout=180)
            executed_commands.append({"command": "python -m unittest discover -s tests -p test_*.py", "exit_code": rc})
            parsed_tests = _parse_unittest_output(out + "\n" + err, rc)
            passed_tests = parsed_tests["passed"]
            failed_tests = parsed_tests["failed"]
            skipped_tests = parsed_tests["skipped"]
            if failed_tests > 0:
                g04_status = "FAIL"
                g04_summary = f"{failed_tests} test(s) failed ({passed_tests} passed, {skipped_tests} skipped)."
            elif passed_tests == 0 and skipped_tests > 0:
                g04_status = "BLOCKED"
                g04_summary = f"All {skipped_tests} test(s) were skipped; skipped tests cannot pass G04."
                blocked_checks += 1
            elif parsed_tests["total"] == 0:
                g04_status = "BLOCKED"
                g04_summary = "No automated tests discovered in tests/."
                blocked_checks += 1
            elif skipped_tests > 0:
                g04_status = "WARNING"
                g04_summary = f"{passed_tests} test(s) passed, {skipped_tests} skipped."
            else:
                g04_status = "PASS"
                g04_summary = f"All {passed_tests} unittest cases passed."
        else:
            g04_status = "BLOCKED"
            g04_summary = "No automated test runner detected or configured."
            blocked_checks += 1

    dep_note = "Zero third-party dependencies (self)" if is_self else "Dependency CVE scanner not executed"
    if not sec["clean"] or wf_audit["status"] == "FAIL":
        g05_status = "FAIL"
    elif wf_audit["status"] == "WARNING":
        g05_status = "WARNING"
    else:
        g05_status = "PASS"

    g06_status = "NOT RUN"
    g06_summary = "Build and runtime smoke validation not executed."
    if is_self:
        rc_cli, _, _ = run_cmd([sys.executable, str(repo_path / "scripts" / "gqg.py"), "--help"], repo_path, timeout=30)
        executed_commands.append({"command": "python scripts/gqg.py --help", "exit_code": rc_cli})
        g06_status = "PASS" if rc_cli == 0 else "FAIL"
        g06_summary = "Pure-Python CLI smoke check passed." if rc_cli == 0 else "CLI smoke check failed."
    elif run_tests and mode != "GQG Audit":
        has_py = any(f.suffix == ".py" for f in _collect_repo_files(repo_path, profiles_cfg["ignore_directories"]))
        if "python" in profiles or (profiles == ["generic"] and has_py):
            g06_status = "PASS" if g03_status == "PASS" else "FAIL"
            g06_summary = "Python bytecode compilation succeeded." if g06_status == "PASS" else "Python compilation failed."
        elif profiles == ["generic"] or profiles == ["documentation"]:
            g06_status = "NOT APPLICABLE"
            g06_summary = "No compiled or bundled build target detected."

    g07_status = "NOT APPLICABLE"
    g07_summary = "No distribution packaging detected."
    pkg_integrity: Dict[str, Any] = {"applicable": False}
    if is_self:
        dist_res = build_dist(repo_path, verify=True)
        g07_status = "PASS" if dist_res["ok"] else "FAIL"
        g07_summary = "Distribution archive, manifest, and SHA256SUMS verified." if dist_res["ok"] else "; ".join(dist_res["errors"])
        pkg_integrity = {"applicable": True, **dist_res}

    g08_status = "PASS" if (discovery["has_readme"] and (skill_val is None or skill_val["valid"])) else "WARNING"

    local_gate_statuses = [g03_status, g04_status, g05_status, g06_status, g07_status, g08_status]
    if "FAIL" in local_gate_statuses:
        g09_status = "FAIL"
    elif "BLOCKED" in local_gate_statuses:
        g09_status = "BLOCKED"
    elif "NOT RUN" in local_gate_statuses:
        g09_status = "NOT RUN"
    elif "WARNING" in local_gate_statuses:
        g09_status = "WARNING"
    else:
        g09_status = "PASS"

    gates = [
        {"id": "G01", "name": "Project Discovery and Baseline", "status": "PASS", "summary": f"Profiles: {', '.join(profiles)}; branch={git_info['branch']}"},
        {"id": "G02", "name": "Requirements and Scope Validation", "status": "PASS", "summary": f"Operating mode: {mode}"},
        {"id": "G03", "name": "Code and Change Integrity", "status": g03_status, "summary": g03_summary},
        {"id": "G04", "name": "Functional and Automated Testing", "status": g04_status, "summary": g04_summary},
        {"id": "G05", "name": "Security and Dependency Validation", "status": g05_status, "summary": f"Secrets={len(sec['secret_findings'])}, WorkflowFindings={len(wf_audit.get('findings', []))}, {dep_note}"},
        {"id": "G06", "name": "Build and Runtime Validation", "status": g06_status, "summary": g06_summary},
        {"id": "G07", "name": "Package and Artifact Integrity", "status": g07_status, "summary": g07_summary},
        {"id": "G08", "name": "Documentation and Version Consistency", "status": g08_status, "summary": "Docs and version consistency checked."},
        {"id": "G09", "name": "Local Pre-Push Readiness", "status": g09_status, "summary": "Evaluated from G01-G08."},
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
        "root_causes": [],
        "remediation_actions": [],
        "modified_files": git_info["status_lines"],
        "security_findings": security_findings,
        "package_integrity": pkg_integrity,
        "github_actions": wf_audit,
        "remaining_limitations": [
            "Remote GitHub Actions status (G10) requires online verification after push."
        ],
        "readiness_status": readiness,
    }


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

    return 1


if __name__ == "__main__":
    sys.exit(main())
