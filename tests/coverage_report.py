"""Report the V2.0 engine line and acceptance or rejection branch targets."""

import argparse
import json
from pathlib import Path


CRITICAL_FUNCTIONS = {
    "installers/install.py": {"install_skill", "rollback_skill"},
    "scripts/gqg.py": {"validate_skill", "build_dist", "evaluate_gates", "check_staged_doc_completeness", "run_preflight"},
    "scripts/gqg_docs.py": {"sync_docs", "verify_docs"},
    "scripts/gqg_github.py": {"evaluate_g10_remote_ci", "evaluate_g11_release", "evaluate_g12_post_release", "verify_release_downloads"},
    "scripts/gqg_profiles.py": {"audit_dependencies", "evaluate_test_gate", "evaluate_build_gate", "_evaluate_build_target"},
    "scripts/gqg_self_verifier.py": {"validate_cached_evidence", "verify_candidate_rejects_broken_fixtures"},
}


def evaluate_coverage(data):
    files = {path.replace("\\", "/"): item for path, item in data["files"].items()}
    branches_covered = branches_total = 0
    missing = []
    for path, names in CRITICAL_FUNCTIONS.items():
        functions = files.get(path, {}).get("functions", {})
        missing.extend(f"{path}:{name}" for name in sorted(names - functions.keys()))
        for name in sorted(names & functions.keys()):
            counts = functions[name]["summary"]
            branches_covered += counts["covered_branches"]
            branches_total += counts["num_branches"]

    lines = data["totals"]
    engine_lines = lines["covered_lines"] / lines["num_statements"] if lines["num_statements"] else 0
    critical_branches = branches_covered / branches_total if branches_total else 0
    return {
        "engine_lines": {"covered": lines["covered_lines"], "total": lines["num_statements"], "percent": round(100 * engine_lines, 2), "target": 90},
        "critical_branches": {"covered": branches_covered, "total": branches_total, "percent": round(100 * critical_branches, 2), "target": 95},
        "missing_functions": missing,
        "passed": bool(data["meta"].get("branch_coverage")) and not missing and engine_lines >= 0.90 and critical_branches >= 0.95,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("coverage_json", type=Path)
    parser.add_argument("--require-targets", action="store_true")
    args = parser.parse_args()
    result = evaluate_coverage(json.loads(args.coverage_json.read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2))
    raise SystemExit(1 if args.require_targets and not result["passed"] else 0)
