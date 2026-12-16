#!/usr/bin/env python3
"""
GitHub Quality Governance (GQG) - Remote CI/Release/Post-Release (G10-G12) Engine.

Implements:
- Exact-SHA remote workflow run verification (G10)
- Release tag/changelog/dist/authorization verification (G11)
- Published release asset & SHA-256 verification (G12)
- Dependabot / PR base-branch drift detection (Q16)
- Honest offline, rate-limit, permission, and queue error diagnosis (Q14)
- Reproducible regression fixture generation for remote failures (Q20)
"""

from __future__ import annotations

import json
import hashlib
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def parse_github_remote(remote_url: Optional[str]) -> Optional[Tuple[str, str]]:
    """Extract (owner, repo) from HTTPS or SSH GitHub remote URLs without leaking credentials."""
    if not remote_url:
        return None
    clean = re.sub(r"https://[^/\s:@]+:[^/\s@]+@", "https://", remote_url.strip())
    m = re.search(r"github\.com[:/]([^/\s]+)/([^/\s.]+?)(?:\.git)?$", clean)
    if not m:
        return None
    return m.group(1), m.group(2)


def fetch_github_json(
    endpoint: str,
    timeout: int = 10,
    opener: Optional[Any] = None,
) -> Dict[str, Any]:
    """Query GitHub REST API via gh CLI or HTTPS with honest network/auth/rate-limit diagnostics."""
    clean_ep = endpoint.lstrip("/")
    if shutil.which("gh"):
        try:
            proc = subprocess.run(
                ["gh", "api", clean_ep],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            if proc.returncode == 0:
                return {"ok": True, "source": "gh_cli", "data": json.loads(proc.stdout)}
            err_l = proc.stderr.lower()
            if "401" in err_l or "not logged" in err_l or "authentication" in err_l:
                return {"ok": False, "error_kind": "permission_or_auth", "detail": proc.stderr.strip()}
            if "403" in err_l or "rate limit" in err_l:
                return {"ok": False, "error_kind": "rate_limit_or_permission", "detail": proc.stderr.strip()}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error_kind": "gh_error", "detail": str(exc)}

    url = f"https://api.github.com/{clean_ep}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "github-quality-governance",
        },
    )
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return {"ok": True, "source": "rest_api", "data": json.loads(body)}
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return {"ok": False, "error_kind": "permission_or_auth", "http_status": 401, "detail": str(exc)}
        if exc.code in {403, 429}:
            return {"ok": False, "error_kind": "rate_limit_or_permission", "http_status": exc.code, "detail": str(exc)}
        return {"ok": False, "error_kind": "http_error", "http_status": exc.code, "detail": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error_kind": "network_offline_or_service", "detail": str(exc)}


def evaluate_g10_remote_ci(
    target_sha: str,
    workflow_runs: List[Dict[str, Any]],
    required_workflows: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Evaluate G10 strictly against runs matching the exact target commit SHA (Q13)."""
    exact_runs = [r for r in workflow_runs if str(r.get("head_sha", "")).lower() == target_sha.lower()]
    other_sha_runs = [r for r in workflow_runs if str(r.get("head_sha", "")).lower() != target_sha.lower()]
    required = set(required_workflows or ())
    latest: Dict[Any, Dict[str, Any]] = {}
    for run in exact_runs:
        if required and run.get("name") not in required:
            continue
        key = run.get("workflow_id") or run.get("name") or run.get("id")
        ordering = (int(run.get("run_number") or 0), int(run.get("run_attempt") or 0), int(run.get("id") or 0))
        prior = latest.get(key, {})
        prior_ordering = (int(prior.get("run_number") or 0), int(prior.get("run_attempt") or 0), int(prior.get("id") or 0))
        if not prior or ordering > prior_ordering:
            latest[key] = run
    matching = list(latest.values())

    if not matching:
        note = f"No remote CI runs found for exact target SHA {target_sha}."
        if other_sha_runs:
            note += f" Found {len(other_sha_runs)} run(s) for different commit SHAs (ignored)."
        return {
            "status": "PENDING VERIFICATION",
            "target_sha": target_sha,
            "matched_runs": [],
            "stale_sha_runs_ignored": len(other_sha_runs),
            "summary": note,
        }

    failed = [r for r in matching if r.get("status") == "completed" and r.get("conclusion") != "success"]
    pending = [r for r in matching if r.get("status") != "completed"]
    passed = [r for r in matching if r.get("status") == "completed" and r.get("conclusion") == "success"]

    if failed:
        return {
            "status": "FAIL",
            "target_sha": target_sha,
            "matched_runs": matching,
            "summary": f"{len(failed)} workflow run(s) failed on target SHA {target_sha}.",
        }
    if pending:
        return {
            "status": "PENDING VERIFICATION",
            "target_sha": target_sha,
            "matched_runs": matching,
            "summary": f"{len(pending)} workflow run(s) still queued/in_progress on target SHA {target_sha}.",
        }
    if required_workflows:
        seen_names = {str(r.get("name", "")) for r in passed}
        missing_req = [w for w in required_workflows if w not in seen_names]
        if missing_req:
            return {
                "status": "PENDING VERIFICATION",
                "target_sha": target_sha,
                "matched_runs": matching,
                "summary": f"Missing required workflow run(s) on {target_sha}: {missing_req}",
            }

    return {
        "status": "PASS",
        "target_sha": target_sha,
        "matched_runs": matching,
        "summary": f"All {len(passed)} matched workflow run(s) succeeded on exact SHA {target_sha}.",
    }


def evaluate_g11_release(
    repo_path: Path,
    tag_name: str,
    g09_status: str,
    g10_status: str,
    dist_ok: bool,
    authorized: bool = False,
) -> Dict[str, Any]:
    """Evaluate G11 release readiness (requires G09, G10 PASS, tag==vVERSION, changelog, dist, auth)."""
    version = (repo_path / "VERSION").read_text(encoding="utf-8").strip() if (repo_path / "VERSION").is_file() else ""
    changelog_ok = False
    if (repo_path / "CHANGELOG.md").is_file() and version:
        changelog_ok = f"## [{version}]" in (repo_path / "CHANGELOG.md").read_text(encoding="utf-8")

    errors: List[str] = []
    if not version or tag_name != f"v{version}":
        errors.append(f"Release tag '{tag_name}' does not match VERSION 'v{version}'.")
    if not changelog_ok:
        errors.append(f"CHANGELOG.md missing section '## [{version}]'.")
    if not dist_ok:
        errors.append("Distribution package/checksum verification failed.")
    if g09_status != "PASS":
        errors.append(f"Prerequisite G09 is {g09_status}, must be PASS.")
    if g10_status != "PASS":
        errors.append(f"Prerequisite G10 is {g10_status}, must be PASS.")

    if errors:
        return {"status": "FAIL" if g09_status == "FAIL" or g10_status == "FAIL" or not dist_ok else "BLOCKED", "errors": errors}
    if not authorized:
        return {"status": "BLOCKED", "errors": ["Explicit user release authorization is required."]}
    return {"status": "PASS", "errors": [], "tag": tag_name, "version": version}


def evaluate_g12_post_release(
    release_payload: Dict[str, Any],
    expected_checksums: Dict[str, str],
) -> Dict[str, Any]:
    """Verify published GitHub release assets and SHA-256 digests against local build (Q15)."""
    assets = release_payload.get("assets") or []
    asset_map = {str(a.get("name")): a for a in assets if isinstance(a, dict) and a.get("name")}
    errors: List[str] = []
    if not expected_checksums:
        errors.append("No expected release asset checksums provided.")
    if release_payload.get("draft"):
        errors.append("Release is still a draft.")
    if len(asset_map) != len(assets):
        errors.append("Release asset records contain duplicate or missing filenames.")

    for fname, expected_sha in expected_checksums.items():
        if fname not in asset_map:
            errors.append(f"Published release missing required asset: {fname}")
            continue
        asset_sha = str(asset_map[fname].get("digest") or asset_map[fname].get("sha256") or "").lower()
        asset_sha = asset_sha.removeprefix("sha256:")
        if not re.fullmatch(r"[0-9a-f]{64}", asset_sha):
            errors.append(f"Published release asset has no verified SHA-256 digest: {fname}")
        elif asset_sha != expected_sha.lower():
            errors.append(f"Asset checksum mismatch for {fname}: {asset_sha} != {expected_sha}")

    return {
        "status": "PASS" if not errors else "FAIL",
        "release_url": release_payload.get("html_url"),
        "checked_assets": sorted(expected_checksums.keys()),
        "errors": errors,
    }


def verify_release_downloads(repository: str, tag: str, checksums: Dict[str, str]) -> Dict[str, Any]:
    """Compare published GitHub asset metadata and downloaded asset bytes with local digests."""
    fetched = fetch_github_json(f"repos/{repository}/releases/tags/{tag}")
    if not fetched["ok"]:
        return {"status": "BLOCKED", "errors": [fetched.get("error_kind", "GitHub query failed")]}

    release = fetched["data"]
    result = evaluate_g12_post_release(release, checksums)
    if release.get("tag_name") != tag:
        result["errors"].append("Published release tag does not match the requested tag.")
        result["status"] = "FAIL"
    if result["status"] != "PASS":
        return result

    gh = shutil.which("gh")
    if not gh:
        return {**result, "status": "BLOCKED", "errors": ["GitHub CLI is required to download release asset bytes."]}
    with tempfile.TemporaryDirectory(prefix="gqg-release-") as download_dir:
        command = [gh, "release", "download", tag, "--repo", repository, "--dir", download_dir]
        for name in checksums:
            command.extend(["--pattern", name])
        try:
            subprocess.run(command, capture_output=True, check=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            return {**result, "status": "BLOCKED", "errors": ["GitHub CLI could not download all required release assets."]}
        for name, expected in checksums.items():
            asset = Path(download_dir) / name
            if not asset.is_file():
                result["errors"].append(f"GitHub download did not produce required asset: {name}")
                continue
            with asset.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected.lower():
                    result["errors"].append(f"Downloaded asset checksum mismatch: {name}")
    result["status"] = "FAIL" if result["errors"] else "PASS"
    result["downloaded_checksums_verified"] = result["status"] == "PASS"
    return result


def check_dependabot_pr_drift(pr_payload: Dict[str, Any], current_base_sha: str) -> Dict[str, Any]:
    """Detect if base branch moved after PR checks ran (Q16)."""
    pr_base_sha = str((pr_payload.get("base") or {}).get("sha", ""))
    pr_head_sha = str((pr_payload.get("head") or {}).get("sha", ""))
    if not pr_base_sha or pr_base_sha != current_base_sha:
        return {
            "ready_to_merge": False,
            "reason": f"Base branch moved ({pr_base_sha} != {current_base_sha}); re-run checks against updated base before merge.",
            "pr_head_sha": pr_head_sha,
            "pr_base_sha": pr_base_sha,
            "current_base_sha": current_base_sha,
        }
    return {
        "ready_to_merge": True,
        "reason": "PR base SHA matches current base branch head.",
        "pr_head_sha": pr_head_sha,
        "pr_base_sha": pr_base_sha,
        "current_base_sha": current_base_sha,
    }


def build_regression_record(
    failure_id: str,
    commit_sha: str,
    log_excerpt: str,
    repro_command: str,
) -> Dict[str, Any]:
    """Create a structured local regression record from a remote CI failure (Q20)."""
    return {
        "failure_id": failure_id,
        "commit_sha": commit_sha,
        "repro_command": repro_command,
        "log_excerpt": log_excerpt[:500],
        "status": "OPEN_LOCAL_REGRESSION",
        "required_action": "Add automated test reproducing this failure and verify FAIL->PASS before next push.",
    }
