#!/usr/bin/env python3
"""
GitHub Quality Governance (GQG) - Independent Reference & Self-Governance Verifier.

Separated from gqg.evaluate_gates to prevent circular self-approval:
- Computes commit/environment/dependency-bound input fingerprints & invalidates stale evidence
- Executes negative canary tests against permissive/tampered candidate engines (Q03)
- Validates local bare-repository pre-push flows without GitHub network access (Q11, Q12)
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


LOCKFILE_NAMES = (
    "VERSION",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "requirements.txt",
    "pyproject.toml",
    "Cargo.lock",
    "go.sum",
    "Gemfile.lock",
)


def compute_evidence_fingerprint(repo_path: Path, skill_root: Path) -> Dict[str, Any]:
    """Compute deterministic fingerprint binding evidence to commit, tree, runtime, and dependencies."""
    repo_path = repo_path.resolve()
    skill_root = skill_root.resolve()

    rc_sha, sha_out, _ = _run(["git", "rev-parse", "HEAD"], repo_path)
    commit_sha = sha_out.strip() if rc_sha == 0 else "NO_GIT"

    rc_st, st_out, _ = _run(["git", "status", "--porcelain"], repo_path)
    dirty_lines = [ln for ln in st_out.splitlines() if ln.strip()] if rc_st == 0 else []
    complete = rc_sha == 0 and rc_st == 0
    dirty_content: Dict[str, Any] = {}
    if dirty_lines:
        for label, args in (("working", []), ("staged", ["--cached"])):
            rc, diff, _ = _run(["git", "diff", "--no-ext-diff", "--no-textconv", "--binary", *args], repo_path)
            complete = complete and rc == 0
            dirty_content[label] = diff
        rc, untracked, _ = _run(["git", "ls-files", "--others", "--exclude-standard", "-z"], repo_path)
        complete = complete and rc == 0
        for rel in filter(None, untracked.split("\0")):
            path = repo_path / rel
            try:
                content = os.fsencode(os.readlink(path)) if path.is_symlink() else path.read_bytes()
                dirty_content[rel] = hashlib.sha256(content).hexdigest()
            except OSError:
                complete = False

    dep_hashes: Dict[str, str] = {}
    for fname in LOCKFILE_NAMES:
        p = repo_path / fname
        if p.is_file():
            dep_hashes[fname] = hashlib.sha256(p.read_bytes()).hexdigest()

    gqg_ver_path = skill_root / "VERSION"
    gqg_version = gqg_ver_path.read_text(encoding="utf-8").strip() if gqg_ver_path.is_file() else "unknown"

    payload = {
        "commit_sha": commit_sha,
        "dirty": len(dirty_lines) > 0,
        "dirty_digest": _digest(dirty_content) if dirty_lines else None,
        "gqg_version": gqg_version,
        "python_version": platform.python_version(),
        "os": platform.system(),
        "dependency_manifests": dep_hashes,
    }
    return {"fingerprint": _digest(payload) if complete else None, "inputs": payload}


def _digest(payload: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def validate_cached_evidence(prior_fingerprint: Dict[str, Any], current_fingerprint: Dict[str, Any]) -> Dict[str, Any]:
    """Invalidate cached evidence whenever commit, dirty tree, runtime, or dependency manifest changes."""
    prior = prior_fingerprint.get("fingerprint")
    current = current_fingerprint.get("fingerprint")
    if not prior or not current:
        return {"valid": False, "reasons": ["Fingerprint is missing or incomplete"]}
    if prior == current:
        return {"valid": True, "reasons": []}

    reasons: List[str] = []
    old_in = prior_fingerprint.get("inputs", {})
    new_in = current_fingerprint.get("inputs", {})
    for key in ["commit_sha", "dirty_digest", "gqg_version", "python_version", "os", "dependency_manifests"]:
        if old_in.get(key) != new_in.get(key):
            reasons.append(f"Changed input: {key}")
    if not reasons:
        reasons.append("Fingerprint mismatch")
    return {"valid": False, "reasons": reasons}


def _run(cmd: List[str], cwd: Path, timeout: int = 60) -> tuple[int, str, str]:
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
    except Exception as exc:  # noqa: BLE001
        return 1, "", str(exc)


def verify_candidate_rejects_broken_fixtures(candidate_skill_root: Path) -> Dict[str, Any]:
    """Run independent adversarial checks to ensure candidate GQG rejects broken states."""
    candidate_gqg = candidate_skill_root / "scripts" / "gqg.py"
    if not candidate_gqg.is_file():
        return {"ok": False, "checks": [], "errors": ["Candidate missing scripts/gqg.py"]}

    checks: List[Dict[str, Any]] = []
    errors: List[str] = []

    with tempfile.TemporaryDirectory(prefix="gqg-ref-canary-") as tmp:
        tmp_path = Path(tmp)

        # Canary A: Syntax error + all-skipped tests must NOT pass
        bad_code_repo = tmp_path / "bad_code_repo"
        bad_code_repo.mkdir()
        (bad_code_repo / "README.md").write_text("# Bad\n", encoding="utf-8")
        (bad_code_repo / "docs").mkdir()
        (bad_code_repo / "docs" / "index.html").write_text(
            '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Bad</title></head><body>OK</body></html>\n',
            encoding="utf-8",
        )
        (bad_code_repo / "broken.py").write_text("def bad(:\n    pass\n", encoding="utf-8")
        (bad_code_repo / "tests").mkdir()
        (bad_code_repo / "tests" / "test_skip.py").write_text(
            "import unittest\nclass T(unittest.TestCase):\n"
            "    @unittest.skip('skip')\n    def test_x(self):\n        self.fail('no')\n",
            encoding="utf-8",
        )
        rc, out, _ = _run(
            [sys.executable, str(candidate_gqg), "--skill-root", str(candidate_skill_root), "gates", "--repo", str(bad_code_repo), "--mode", "GQG Preflight", "--run-tests"],
            bad_code_repo,
        )
        rejected_bad_code = rc != 0
        checks.append({"canary": "reject_syntax_and_skipped_tests", "passed": rejected_bad_code})
        if not rejected_bad_code:
            errors.append("Candidate falsely approved broken syntax + all-skipped tests.")

        # Canary B: Stale Arabic deep subpage with working links must fail G08
        stale_ar_repo = tmp_path / "stale_ar_repo"
        (stale_ar_repo / "docs" / "ar" / "sub").mkdir(parents=True)
        (stale_ar_repo / "docs" / "sub").mkdir(parents=True)
        (stale_ar_repo / "README.md").write_text("# Geo\n", encoding="utf-8")
        (stale_ar_repo / "README.ar.md").write_text("# Geo\n", encoding="utf-8")
        (stale_ar_repo / "docs" / "index.html").write_text(
            '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>En</title></head><body><a href="sub/guide.html">G</a></body></html>\n',
            encoding="utf-8",
        )
        (stale_ar_repo / "docs" / "sub" / "guide.html").write_text(
            '<!DOCTYPE html><html lang="en" dir="ltr"><head><title>G</title></head><body><code>tool run --v2</code></body></html>\n',
            encoding="utf-8",
        )
        (stale_ar_repo / "docs" / "ar" / "index.html").write_text(
            '<!DOCTYPE html><html lang="ar" dir="rtl"><head><title>Ar</title></head><body><a href="sub/guide.html">G</a></body></html>\n',
            encoding="utf-8",
        )
        (stale_ar_repo / "docs" / "ar" / "sub" / "guide.html").write_text(
            '<!DOCTYPE html><html lang="ar" dir="rtl"><head><title>G</title></head><body><code>tool run --v1</code></body></html>\n',
            encoding="utf-8",
        )
        rc_d, _, _ = _run(
            [sys.executable, str(candidate_gqg), "--skill-root", str(candidate_skill_root), "docs", "verify", "--repo", str(stale_ar_repo)],
            stale_ar_repo,
        )
        rejected_stale_ar = rc_d != 0
        checks.append({"canary": "reject_stale_arabic_subpage", "passed": rejected_stale_ar})
        if not rejected_stale_ar:
            errors.append("Candidate failed to detect stale Arabic subpage.")

        # Canary C: Empty manifest / empty SHA256SUMS must fail build-dist --verify
        clone = tmp_path / "dist_tamper"
        shutil.copytree(candidate_skill_root, clone, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        _run([sys.executable, str(clone / "scripts" / "gqg.py"), "--skill-root", str(clone), "build-dist"], clone)
        (clone / "dist").mkdir(parents=True, exist_ok=True)
        (clone / "dist" / "SHA256SUMS").write_text("", encoding="utf-8")
        rc_dist, _, _ = _run(
            [sys.executable, str(clone / "scripts" / "gqg.py"), "--skill-root", str(clone), "build-dist", "--verify"],
            clone,
        )
        rejected_empty_sums = rc_dist != 0
        checks.append({"canary": "reject_empty_checksums", "passed": rejected_empty_sums})
        if not rejected_empty_sums:
            errors.append("Candidate accepted empty SHA256SUMS.")

    return {"ok": len(errors) == 0, "checks": checks, "errors": errors}


def run_independent_self_check(skill_root: Path) -> Dict[str, Any]:
    """Run independent self-governance check on GQG without trusting candidate self-reports."""
    skill_root = skill_root.resolve()
    errors: List[str] = []

    # 1. Independent structural checks (do not delegate to gqg.validate_skill)
    ver_file = skill_root / "VERSION"
    if not ver_file.is_file():
        return {"ok": False, "errors": ["Missing VERSION file"]}
    version = ver_file.read_text(encoding="utf-8").strip()

    gates_file = skill_root / "quality-gates" / "gates.json"
    gates_data = json.loads(gates_file.read_text(encoding="utf-8"))
    if len(gates_data.get("gates", [])) != 12 or len(gates_data.get("statuses", [])) != 7:
        errors.append("quality-gates/gates.json must define exactly 12 gates and 7 statuses.")

    profiles_file = skill_root / "profiles" / "profiles.json"
    profiles_data = json.loads(profiles_file.read_text(encoding="utf-8"))
    if len(profiles_data.get("profiles", [])) < 35:
        errors.append("profiles/profiles.json must define at least 35 profiles.")

    # 2. Adversarial rejection suite against candidate
    canary_res = verify_candidate_rejects_broken_fixtures(skill_root)
    if not canary_res["ok"]:
        errors.extend(canary_res["errors"])

    # 3. Evidence fingerprint
    fp = compute_evidence_fingerprint(skill_root, skill_root)

    return {
        "ok": len(errors) == 0,
        "version": version,
        "canaries": canary_res["checks"],
        "evidence_fingerprint": fp,
        "errors": errors,
    }


SECRET_REDACT_RE = re.compile(r"(gh[pousr]_[A-Za-z0-9_]{10,}|github_pat_[A-Za-z0-9_]{10,}|sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16})")


def redact_sensitive(text: str) -> str:
    return SECRET_REDACT_RE.sub("[REDACTED]", text)


def run_with_evidence_cache(
    repo_path: Path,
    check_id: str,
    current_fingerprint: Dict[str, Any],
    runner: Callable[[], Dict[str, Any]],
) -> Dict[str, Any]:
    """Reuse trusted cached check output only when input fingerprints strictly match."""
    repo_path = repo_path.resolve()
    cache_path = repo_path / ".gqg" / "evidence-cache.json"
    cache_data: Dict[str, Any] = {}
    if cache_path.is_file():
        try:
            cache_data = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            cache_data = {}
    entry = cache_data.get(check_id)
    if isinstance(entry, dict) and validate_cached_evidence(entry.get("fingerprint", {}), current_fingerprint)["valid"]:
        return {"cache_hit": True, "check_id": check_id, "duration_ms": 0, "project_files": entry.get("project_files", 0), "result": entry.get("result")}
    t0 = time.perf_counter()
    result = runner()
    duration_ms = int((time.perf_counter() - t0) * 1000)
    project_files = sum(1 for p in repo_path.rglob("*") if p.is_file() and ".git" not in p.parts and ".gqg" not in p.parts)
    cache_data[check_id] = {"fingerprint": current_fingerprint, "duration_ms": duration_ms, "project_files": project_files, "result": result}
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache_data, indent=2) + "\n", encoding="utf-8")
    return {"cache_hit": False, "check_id": check_id, "duration_ms": duration_ms, "project_files": project_files, "result": result}


def record_execution_step(
    repo_path: Path,
    step_id: str,
    status: str,
    summary: str,
    *,
    files: Optional[List[str]] = None,
    duration_ms: int = 0,
    commit_sha: Optional[str] = None,
) -> Path:
    """Persist resumable milestone/step execution history under .gqg/execution-log.json."""
    repo_path = repo_path.resolve()
    log_path = repo_path / ".gqg" / "execution-log.json"
    log_data = read_execution_log(repo_path)
    entries: List[Dict[str, Any]] = log_data["entries"]
    head_rc, head_out, _ = _run(["git", "rev-parse", "HEAD"], repo_path)
    entries.append({
        "step_id": step_id,
        "status": status,
        "summary": redact_sensitive(summary),
        "files": sorted(set(files or [])),
        "duration_ms": duration_ms,
        "commit_sha": commit_sha or (head_out.strip() if head_rc == 0 else None),
    })
    log_data["last_step"] = step_id
    log_data["last_status"] = status
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(log_data, indent=2) + "\n", encoding="utf-8")
    return log_path


def read_execution_log(repo_path: Path) -> Dict[str, Any]:
    log_path = repo_path.resolve() / ".gqg" / "execution-log.json"
    if log_path.is_file():
        try:
            data = json.loads(log_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("entries"), list):
                return data
        except Exception:  # noqa: BLE001
            pass
    return {"schema_version": "1.0.0", "last_step": None, "last_status": None, "entries": []}


def benchmark_evaluator_accuracy(skill_root: Path) -> Dict[str, Any]:
    """Measure evaluator precision/recall on a labeled positive+negative fixture corpus (Section 10.1)."""
    import gqg_docs  # noqa: E402
    import gqg_profiles  # noqa: E402

    skill_root = skill_root.resolve()
    t0 = time.perf_counter()
    cases: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="gqg-acc-bench-") as tmp:
        root = Path(tmp).resolve()
        # Positive 1: Clean docs project
        p1 = root / "pos_docs"
        (p1 / "docs").mkdir(parents=True)
        (p1 / "README.md").write_text("# Good\nSee [docs](docs/index.html).\n", encoding="utf-8")
        (p1 / "docs" / "index.html").write_text('<!DOCTYPE html><html lang="en" dir="ltr"><head><title>Good</title></head><body><h1>Good</h1></body></html>\n', encoding="utf-8")
        cases.append({"id": "pos_clean_docs", "expected_pass": True, "actual_pass": gqg_docs.verify_docs(p1, skill_root=skill_root)["ok"]})

        # Negative 1: Broken redirect loop
        n1 = root / "neg_redirect_loop"
        (n1 / "docs").mkdir(parents=True)
        (n1 / "README.md").write_text("# Loop\n", encoding="utf-8")
        (n1 / "docs" / "index.html").write_text('<!DOCTYPE html><html lang="en"><head><meta http-equiv="refresh" content="0; url=b.html"><title>A</title></head><body><a href="b.html">B</a></body></html>\n', encoding="utf-8")
        (n1 / "docs" / "b.html").write_text('<!DOCTYPE html><html lang="en"><head><meta http-equiv="refresh" content="0; url=index.html"><title>B</title></head><body></body></html>\n', encoding="utf-8")
        cases.append({"id": "neg_redirect_loop", "expected_pass": False, "actual_pass": gqg_docs.verify_docs(n1, skill_root=skill_root)["ok"]})

        # Positive 2: Valid GeoJSON
        p2 = root / "pos_gis"
        p2.mkdir()
        (p2 / "zone.geojson").write_text('{"type":"Feature","geometry":{"type":"Point","coordinates":[31.2,30.0]}}\n', encoding="utf-8")
        res_p2 = gqg_profiles._validate_domain_checks(p2, ["gis"], [])
        cases.append({"id": "pos_valid_geojson", "expected_pass": True, "actual_pass": bool(res_p2 and res_p2[0] == "PASS")})

        # Negative 2: Out-of-bounds GeoJSON
        n2 = root / "neg_gis"
        n2.mkdir()
        (n2 / "bad.geojson").write_text('{"type":"Feature","geometry":{"type":"Point","coordinates":[999.0,30.0]}}\n', encoding="utf-8")
        res_n2 = gqg_profiles._validate_domain_checks(n2, ["gis"], [])
        cases.append({"id": "neg_oob_geojson", "expected_pass": False, "actual_pass": bool(res_n2 and res_n2[0] == "PASS")})

        # Positive 3: Valid scientific tolerance
        p3 = root / "pos_sci"
        p3.mkdir()
        (p3 / "scientific-spec.json").write_text(json.dumps({"samples": [{"name": "s1", "expected": 10.0, "observed": 10.0001, "atol": 1e-3, "rtol": 1e-3, "expected_unit": "m", "observed_unit": "m"}]}), encoding="utf-8")
        res_p3 = gqg_profiles._validate_domain_checks(p3, ["scientific-software"], [])
        cases.append({"id": "pos_scientific_within_tol", "expected_pass": True, "actual_pass": bool(res_p3 and res_p3[0] == "PASS")})

        # Negative 3: Exceeded scientific tolerance
        n3 = root / "neg_sci"
        n3.mkdir()
        (n3 / "scientific-spec.json").write_text(json.dumps({"samples": [{"name": "s1", "expected": 10.0, "observed": 12.5, "atol": 1e-3, "rtol": 1e-3, "expected_unit": "m", "observed_unit": "m"}]}), encoding="utf-8")
        res_n3 = gqg_profiles._validate_domain_checks(n3, ["scientific-software"], [])
        cases.append({"id": "neg_scientific_exceeded_tol", "expected_pass": False, "actual_pass": bool(res_n3 and res_n3[0] == "PASS")})

    # Include the 3 independent adversarial canaries as negative samples
    canaries = verify_candidate_rejects_broken_fixtures(skill_root)
    for c in canaries["checks"]:
        cases.append({"id": f"canary_{c['canary']}", "expected_pass": False, "actual_pass": not c["passed"]})

    tp = sum(1 for c in cases if c["expected_pass"] and c["actual_pass"])
    tn = sum(1 for c in cases if not c["expected_pass"] and not c["actual_pass"])
    fp = sum(1 for c in cases if not c["expected_pass"] and c["actual_pass"])
    fn = sum(1 for c in cases if c["expected_pass"] and not c["actual_pass"])
    precision = round(tp / (tp + fp), 4) if (tp + fp) else 1.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) else 1.0
    return {
        "sample_size": len(cases),
        "true_positives": tp,
        "true_negatives": tn,
        "false_positives": fp,
        "false_negatives": fn,
        "critical_false_passes": fp,
        "precision": precision,
        "recall": recall,
        "duration_ms": int((time.perf_counter() - t0) * 1000),
        "cases": cases,
        "passed": fp == 0 and fn == 0,
    }
