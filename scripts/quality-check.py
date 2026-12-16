#!/usr/bin/env python3
"""
Single local quality-check entry point for GitHub Quality Governance (GQG).
Mirrors CI validation commands locally so developers validate before pushing.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_step(label: str, args: list[str]) -> bool:
    print(f"==> {label}")
    proc = subprocess.run(args, cwd=str(ROOT))
    if proc.returncode != 0:
        print(f"[FAIL] {label} exited with code {proc.returncode}", file=sys.stderr)
        return False
    print(f"[PASS] {label}")
    return True


def main() -> int:
    steps = [
        ("Validate SKILL.md, links, version & English policy", [sys.executable, "scripts/gqg.py", "validate-skill", "--strict"]),
        ("Verify adapters and compatibility matrix parity", [sys.executable, "scripts/gqg.py", "sync-adapters", "--check"]),
        ("Verify documentation, HTML graph & language parity", [sys.executable, "scripts/gqg.py", "docs", "verify", "--repo", "."]),
        ("Run security & GitHub Actions workflow audit", [sys.executable, "scripts/gqg.py", "audit", "--repo", "."]),
        ("Verify distribution archive, manifest & SHA256SUMS", [sys.executable, "scripts/gqg.py", "build-dist", "--verify"]),
        ("Run automated test suite", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py", "-v"]),
    ]

    for label, cmd in steps:
        if not run_step(label, cmd):
            return 1

    print("\nALL LOCAL GQG CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
