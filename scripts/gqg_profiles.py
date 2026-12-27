#!/usr/bin/env python3
"""
GitHub Quality Governance (GQG) - Stack Profile & Execution Capability Engine.

Implements:
- Tool availability probing across all 35 GQG profiles
- Per-profile G04 test execution & G06 build/runtime validation
- Multi-module monorepo test aggregation (never masking submodule failures)
- Structured test output parsing (unittest, pytest, node --test, cargo test, go test, dotnet test)
- Honest separation of detected, executed, verified, blocked, and not-applicable profiles
"""

from __future__ import annotations

import json
import importlib.util
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


PROFILE_TOOL_PROBES: Dict[str, List[str]] = {
    "generic": [],
    "python": ["python", "pytest", "ruff", "mypy", "pip-audit"],
    "javascript": ["node", "npm"],
    "typescript": ["node", "npm", "tsc"],
    "nodejs": ["node", "npm"],
    "c": ["gcc", "clang", "cmake", "make"],
    "cpp": ["g++", "clang++", "cmake"],
    "csharp": ["dotnet"],
    "dotnet": ["dotnet"],
    "java": ["java", "javac", "mvn", "gradle"],
    "kotlin": ["kotlinc", "gradle"],
    "rust": ["cargo", "rustc"],
    "go": ["go"],
    "php": ["php", "composer"],
    "ruby": ["ruby", "bundle"],
    "swift": ["swift"],
    "dart": ["dart"],
    "flutter": ["flutter", "dart"],
    "r": ["Rscript"],
    "julia": ["julia"],
    "web": ["node", "npm"],
    "desktop": ["dotnet", "cargo", "npm"],
    "mobile": ["flutter", "dart", "xcodebuild", "adb"],
    "ai-skill": ["python"],
    "ai-agent": ["python"],
    "ai-model": ["python", "ollama"],
    "browser-extension": ["node"],
    "gis": ["gdalinfo", "ogrinfo", "qgis", "python"],
    "geospatial": ["gdalinfo", "ogrinfo", "qgis", "python"],
    "scientific-software": ["python", "pytest"],
    "documentation": ["mkdocs", "hugo", "jekyll"],
    "data-pipeline": ["dbt", "python"],
    "database": ["alembic", "psql", "sqlite3"],
    "infrastructure": ["terraform", "docker", "helm", "hadolint"],
    "multi-platform-plugin": ["python", "node"],
}


def _resolve_cmd(cmd: List[str]) -> List[str]:
    """Resolve executable via shutil.which so Windows .cmd wrappers (npm.cmd) run cleanly."""
    exe = shutil.which(cmd[0])
    if exe:
        return [exe, *cmd[1:]]
    return cmd


def _run_tool(cmd: List[str], cwd: Path, timeout: int = 120) -> Tuple[int, str, str]:
    resolved = _resolve_cmd(cmd)
    try:
        proc = subprocess.run(
            resolved,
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


def probe_profile_tools(profiles: List[str]) -> Dict[str, Dict[str, bool]]:
    """Probe PATH availability of native tools per detected profile."""
    result: Dict[str, Dict[str, bool]] = {}
    for prof in profiles:
        tools = PROFILE_TOOL_PROBES.get(prof, [])
        result[prof] = {t: (shutil.which(t) is not None) for t in tools}
    return result


def detect_dependency_manifests(repo_path: Path, is_self: bool) -> List[str]:
    """Detect non-empty third-party dependency manifests requiring CVE audit."""
    if is_self:
        return []
    found: List[str] = [
        path.name for path in repo_path.glob("requirements*.txt")
        if path.is_file() and any(
            line.strip() and not line.lstrip().startswith("#")
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
        )
    ]
    for req in [
        "Pipfile.lock",
        "poetry.lock",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "Cargo.lock",
        "go.sum",
        "Gemfile.lock",
        "composer.lock",
    ]:
        p = repo_path / req
        if p.is_file() and p.read_text(encoding="utf-8", errors="replace").strip():
            found.append(req)
    pkg = repo_path / "package.json"
    if pkg.is_file():
        txt = pkg.read_text(encoding="utf-8", errors="replace")
        if re.search(r'"(?:dependencies|devDependencies)"\s*:\s*\{[^}]+\}', txt):
            found.append("package.json")
    pyp = repo_path / "pyproject.toml"
    if pyp.is_file():
        txt = pyp.read_text(encoding="utf-8", errors="replace")
        if re.search(r"dependencies\s*=\s*\[[^\]]+\]", txt):
            found.append("pyproject.toml")
    return sorted(set(found))


def _audit_python_requirements(repo_path: Path, manifests: List[str]) -> Dict[str, Any]:
    pins: set[tuple[str, str]] = set()
    unresolved: set[str] = set()
    root = repo_path.resolve()
    for name in manifests:
        path = repo_path / name
        if not path.resolve().is_relative_to(root):
            unresolved.add(name)
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            include = re.fullmatch(r"(?:-r|--requirement)\s+(\S+)", line)
            if include and include.group(1) in manifests:
                continue
            pin = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9][A-Za-z0-9.!+_-]*)", line)
            if pin:
                pins.add((re.sub(r"[-_.]+", "-", pin.group(1)).lower(), pin.group(2)))
            else:
                unresolved.add(name)

    result: Dict[str, Any] = {"status": "BLOCKED", "manifests": manifests, "audited_pins": 0, "unresolved_manifests": sorted(unresolved)}
    if not pins:
        return {**result, "note": "Requirements have no auditable exact pins."}
    osv = shutil.which("osv-scanner")
    pip_audit = None if osv else shutil.which("pip-audit")
    if not (osv or pip_audit):
        return {**result, "note": "Pinned requirements require osv-scanner or pip-audit."}

    with tempfile.TemporaryDirectory(prefix="gqg-requirements-") as tmp:
        snapshot = Path(tmp) / "requirements.txt"
        snapshot.write_text("".join(f"{name}=={version}\n" for name, version in sorted(pins)), encoding="utf-8")
        if osv:
            command = [osv, "scan", "source", "--lockfile", str(snapshot), "--no-resolve", "--all-packages", "--format", "json"]
        else:
            command = [pip_audit, "--no-deps", "--disable-pip", "-r", str(snapshot), "--format", "json"]
        rc, output, _ = _run_tool(command, Path(tmp), timeout=90)

    try:
        data = json.loads(output)
        if osv:
            packages = [row for source in data["results"] for row in source["packages"]]
            scanned = [(row["package"]["name"], row["package"]["version"]) for row in packages]
            findings = [advisory["id"] for row in packages for advisory in row.get("vulnerabilities", [])]
        else:
            packages = data["dependencies"]
            scanned = [(row["name"], row["version"]) for row in packages if not row.get("skip_reason")]
            findings = [advisory["id"] for row in packages for advisory in row.get("vulns", [])]
        observed = {(re.sub(r"[-_.]+", "-", name).lower(), version) for name, version in scanned}
    except (AttributeError, KeyError, TypeError, ValueError):
        return {**result, "note": f"Dependency scanner produced no verifiable report (exit {rc})."}
    advisories = sorted(set(findings))
    result.update(audited_pins=len(observed & pins), advisory_ids=advisories)
    if advisories:
        return {**result, "status": "FAIL", "note": f"Known dependency advisories: {', '.join(advisories)}."}
    if rc != 0 or not pins.issubset(observed) or unresolved:
        missing = f" Unresolved requirements: {', '.join(sorted(unresolved))}." if unresolved else ""
        return {**result, "note": f"Audited {result['audited_pins']}/{len(pins)} exact pins; dependency coverage incomplete.{missing}"}
    return {**result, "status": "PASS", "note": f"Audited {len(pins)} declared Python dependency pins."}


def audit_dependencies(repo_path: Path, manifests: List[str], is_self: bool) -> Dict[str, Any]:
    """Verify dependency vulnerabilities or report BLOCKED if manifest exists without active scanner."""
    if is_self:
        return {"status": "PASS", "note": "Zero third-party dependencies (self)", "manifests": []}
    if not manifests:
        return {"status": "PASS", "note": "No third-party dependency manifests detected", "manifests": []}

    requirements = [name for name in manifests if name.startswith("requirements") and name.endswith(".txt")]
    if requirements:
        result = _audit_python_requirements(repo_path, requirements)
        other = sorted(set(manifests) - set(requirements))
        if other and result["status"] == "PASS":
            result.update(status="BLOCKED", note=f"{result['note']} Additional manifests require audit: {', '.join(other)}.")
        return {**result, "manifests": manifests}

    if any(m in manifests for m in ["pyproject.toml", "poetry.lock", "Pipfile.lock"]):
        if shutil.which("pip-audit"):
            rc, _, _ = _run_tool(["pip-audit", "--local"], repo_path, timeout=60)
            if rc == 0:
                return {"status": "PASS", "note": "pip-audit passed", "manifests": manifests}
            return {"status": "FAIL", "note": f"pip-audit reported findings/error (exit {rc})", "manifests": manifests}
        return {
            "status": "BLOCKED",
            "note": f"Dependency manifest(s) present ({', '.join(manifests)}) but required scanner 'pip-audit' is unavailable.",
            "manifests": manifests,
        }

    if any(m in manifests for m in ["package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock"]):
        if shutil.which("npm"):
            return {
                "status": "BLOCKED",
                "note": f"Node dependency manifest(s) present ({', '.join(manifests)}); live 'npm audit' requires registry connectivity or offline advisory DB.",
                "manifests": manifests,
            }
        return {
            "status": "BLOCKED",
            "note": f"Node dependency manifest(s) present ({', '.join(manifests)}) but 'npm' is unavailable.",
            "manifests": manifests,
        }

    return {
        "status": "BLOCKED",
        "note": f"Dependency manifest(s) present ({', '.join(manifests)}) without a configured offline CVE scanner.",
        "manifests": manifests,
    }


MODULE_MARKERS = {
    "pyproject.toml", "setup.py", "setup.cfg", "package.json", "Cargo.toml", "go.mod",
    "pom.xml", "build.gradle", "build.gradle.kts", "CMakeLists.txt", "meson.build", "Makefile",
    "composer.json", "Gemfile", "Package.swift", "pubspec.yaml", "DESCRIPTION", "Project.toml",
    "mkdocs.yml", "mkdocs.yaml", "hugo.toml", "hugo.yaml", "dbt_project.yml", "alembic.ini",
    "main.tf", "Chart.yaml",
}
MODULE_SUFFIXES = {".csproj", ".fsproj", ".sln", ".slnx", ".gemspec"}
SCAN_EXCLUDES = {".git", ".gqg", ".agents", ".claude", ".cursor", "node_modules", "vendor", ".venv", "__pycache__", "dist", "build", "target"}


def _walk_scope(root: Path, ignore_dirs: List[str], boundaries: List[Path] = ()):
    ignored = SCAN_EXCLUDES | set(ignore_dirs)
    excluded = set(boundaries)
    for folder, dirs, files in os.walk(root):
        path = Path(folder)
        dirs[:] = sorted(name for name in dirs if name not in ignored and path / name not in excluded)
        yield path, files


def discover_submodules(repo_path: Path, ignore_dirs: List[str]) -> List[Path]:
    """Discover nested manifest roots and conventional standalone application directories."""
    return [path for path, files in _walk_scope(repo_path, ignore_dirs) if path != repo_path and (
        MODULE_MARKERS.intersection(files)
        or any(Path(name).suffix.lower() in MODULE_SUFFIXES for name in files)
        or (path.parent.name in {"packages", "services", "modules", "apps", "integrations"} and (path / "tests").is_dir())
    )]


def parse_test_output(combined: str, rc: int, runner: str = "auto") -> Dict[str, int]:
    """Parse unittest, pytest, node --test, cargo test, go test, or dotnet test counts accurately."""
    if runner == "project-quality":
        summaries = []
        if re.search(r"^[ℹ#]\s+tests\s+\d+", combined, re.MULTILINE):
            summaries.append(parse_test_output(combined, 0, runner="node"))
        for match in re.finditer(r"^Ran \d+ tests?[^\n]*\n(?:\s*\n)?(?:OK|FAILED)[^\n]*", combined, re.MULTILINE):
            summaries.append(parse_test_output(match.group(), 0, runner="unittest"))
        if not summaries:
            return parse_test_output(combined, rc)
        totals = {key: sum(row[key] for row in summaries) for key in ("total", "passed", "failed", "skipped")}
        if rc != 0 and totals["failed"] == 0:
            totals["failed"] = 1
            totals["total"] += 1
        return totals

    if runner == "cargo" or "test result:" in combined:
        matches = re.findall(r"test result:\s*\w+\.\s*(\d+)\s+passed;\s*(\d+)\s+failed;\s*(\d+)\s+ignored", combined)
        if matches:
            p, f, s = (sum(map(int, column)) for column in zip(*matches))
            if rc != 0 and f == 0:
                f = 1
            return {"total": p + f + s, "passed": p, "failed": f, "skipped": s}

    if runner == "node" or re.search(r"(?:^|\n)[ℹ#]\s+tests\s+\d+", combined):
        t_m = re.search(r"(?:^|\n)[ℹ#]\s+tests\s+(\d+)", combined)
        p_m = re.search(r"(?:^|\n)[ℹ#]\s+pass\s+(\d+)", combined)
        f_m = re.search(r"(?:^|\n)[ℹ#]\s+fail\s+(\d+)", combined)
        s_m = re.search(r"(?:^|\n)[ℹ#]\s+skipped\s+(\d+)", combined)
        if t_m or p_m:
            total = int(t_m.group(1)) if t_m else 0
            passed = int(p_m.group(1)) if p_m else 0
            failed = int(f_m.group(1)) if f_m else 0
            skipped = int(s_m.group(1)) if s_m else 0
            if rc != 0 and failed == 0:
                failed = max(1, total - passed - skipped)
            return {"total": max(total, passed + failed + skipped), "passed": passed, "failed": failed, "skipped": skipped}

    if runner == "go":
        passed = len(re.findall(r"^---\s+PASS:", combined, re.MULTILINE))
        failed = len(re.findall(r"^---\s+FAIL:", combined, re.MULTILINE))
        skipped = len(re.findall(r"^---\s+SKIP:", combined, re.MULTILINE))
        if passed + failed + skipped > 0:
            if rc != 0 and failed == 0:
                failed = 1
            return {"total": passed + failed + skipped, "passed": passed, "failed": failed, "skipped": skipped}

    if runner == "dotnet":
        matches = re.findall(r"Failed:\s*(\d+),\s*Passed:\s*(\d+),\s*Skipped:\s*(\d+),\s*Total:\s*(\d+)", combined)
        if matches:
            f, p, s, t = (sum(map(int, column)) for column in zip(*matches))
            return {"total": t, "passed": p, "failed": max(f, int(rc != 0)), "skipped": s}
    if runner == "dotnet" or "Total tests:" in combined:
        t_m = re.search(r"Total tests:\s*(\d+)", combined)
        p_m = re.search(r"Passed:\s*(\d+)", combined)
        f_m = re.search(r"Failed:\s*(\d+)", combined)
        s_m = re.search(r"Skipped:\s*(\d+)", combined)
        if t_m:
            t, p, f, s = int(t_m.group(1)), int(p_m.group(1)) if p_m else 0, int(f_m.group(1)) if f_m else 0, int(s_m.group(1)) if s_m else 0
            if rc != 0 and f == 0:
                f = 1
            return {"total": t, "passed": p, "failed": f, "skipped": s}

    if runner in {"maven", "gradle", "ctest", "phpunit", "rspec", "swift", "dart", "flutter", "dbt", "r", "julia", "meson"}:
        result = _parse_native_suite(combined, runner)
        if result is not None:
            p, f, s = result
            f = max(f, int(rc != 0))
            return {"total": p + f + s, "passed": p, "failed": f, "skipped": s}

    if runner in {"pytest", "node"} or "pytest" in combined:
        p_m = re.search(r"(\d+)\s+passed", combined)
        f_m = re.search(r"(\d+)\s+failed", combined)
        e_m = re.search(r"(\d+)\s+errors?", combined)
        s_m = re.search(r"(\d+)\s+skipped", combined)
        if p_m or f_m or e_m or s_m:
            passed = int(p_m.group(1)) if p_m else 0
            failed = (int(f_m.group(1)) if f_m else 0) + (int(e_m.group(1)) if e_m else 0)
            skipped = (int(s_m.group(1)) if s_m else 0) + sum(int(n) for n in re.findall(r"(\d+)\s+xfailed", combined))
            if rc != 0 and failed == 0:
                failed = 1
            return {"total": passed + failed + skipped, "passed": passed, "failed": failed, "skipped": skipped}

    ran_m = re.search(r"Ran\s+(\d+)\s+test", combined)
    total = int(ran_m.group(1)) if ran_m else 0
    fail_m = re.search(r"(?<!expected )failures=(\d+)", combined)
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
    return {"total": total, "passed": passed, "failed": failed_total, "skipped": skipped + xfail}


def _parse_native_suite(output: str, runner: str) -> Optional[Tuple[int, int, int]]:
    patterns = {
        "maven": r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)",
        "gradle": r"(\d+) tests? completed(?:, (\d+) failed)?(?:, (\d+) skipped)?",
        "ctest": r"(\d+) tests? failed out of (\d+)",
        "phpunit": r"(?:OK \(|Tests: )(\d+)(?: tests?)?[,)]",
        "rspec": r"(\d+) examples?, (\d+) failures?(?:, (\d+) pending)?",
        "swift": r"Executed (\d+) tests?, with (\d+) failures?",
        "dart": r"\+(\d+)(?:\s+~(\d+))?(?:\s+-(\d+))?: (?:All tests passed|Some tests failed)",
        "flutter": r"\+(\d+)(?:\s+~(\d+))?(?:\s+-(\d+))?: (?:All tests passed|Some tests failed)",
        "dbt": r"PASS=(\d+) WARN=\d+ ERROR=(\d+) SKIP=(\d+)",
        "r": r"\[\s*FAIL\s+(\d+)\s*\|\s*WARN\s+\d+\s*\|\s*SKIP\s+(\d+)\s*\|\s*PASS\s+(\d+)\s*\]",
        "julia": r"Test Summary:[^\n]*\n[^\n]*\|\s*(\d+)\s+(\d+)?\s*(\d+)?",
        "meson": r"Ok:\s*(\d+)\s+Expected Fail:\s*\d+\s+Fail:\s*(\d+)\s+Unexpected Pass:\s*\d+\s+Skipped:\s*(\d+)",
    }
    matches = re.findall(patterns[runner], output)
    if not matches:
        return None
    groups = matches[-1]
    counts = tuple(int(value or 0) for value in (groups if isinstance(groups, tuple) else (groups,)))
    if runner == "maven":
        total, failed, errors, skipped = counts
        return total - failed - errors - skipped, failed + errors, skipped
    if runner == "ctest":
        failed, total = counts
        skipped = len(re.findall(r"\*\*\*Skipped", output))
        return max(0, total - failed - skipped), failed, skipped
    if runner == "phpunit":
        skipped = re.search(r"Skipped: (\d+)", output)
        return max(0, counts[0] - (int(skipped[1]) if skipped else 0)), 0, int(skipped[1]) if skipped else 0
    if runner in {"dart", "flutter"}:
        passed, skipped, failed = counts
        return passed, failed, skipped
    if runner == "r":
        failed, skipped, passed = counts
        return passed, failed, skipped
    if runner == "julia":
        passed, failed, skipped = counts[0], counts[1] if len(counts) > 1 else 0, 0
        return passed, failed, skipped
    if runner in {"dbt", "meson"}:
        return counts
    total, failed, *skipped_counts = counts
    skipped = skipped_counts[0] if skipped_counts else 0
    return max(0, total - failed - skipped), failed, skipped


# Backwards-compatible alias for existing callers/tests
parse_pytest_or_unittest_output = parse_test_output


def check_gis_runtime_requirements(repo_path: Path, profiles: List[str], ignore_dirs: List[str]) -> Optional[str]:
    """Return a BLOCKED reason if repo code explicitly requires missing GIS runtime (e.g. arcpy/qgis)."""
    if "gis" not in profiles and "geospatial" not in profiles:
        return None
    ignore_set = set(ignore_dirs)
    for pf in repo_path.rglob("*.py"):
        if any(part in ignore_set for part in pf.parts):
            continue
        txt = pf.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^\s*(?:import|from)\s+arcpy\b", txt, re.MULTILINE):
            try:
                __import__("arcpy")
            except ImportError:
                return "GIS module imports 'arcpy' which is not available in this Python runtime."
        if re.search(r"^\s*(?:import|from)\s+qgis\b", txt, re.MULTILINE):
            try:
                __import__("qgis")
            except ImportError:
                return "GIS module imports 'qgis' (PyQGIS) which is not available in this Python runtime."
    return None


def _validate_domain_checks(repo_path: Path, profiles: List[str], ignore_dirs: List[str]) -> Optional[Tuple[str, str, int, int]]:
    """Run deterministic structural/domain checks for specialized non-compiled profiles."""
    ignore_set = set(ignore_dirs)

    # Browser extension manifest V2/V3 audit
    if "browser-extension" in profiles and (repo_path / "manifest.json").is_file():
        try:
            m = json.loads((repo_path / "manifest.json").read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            return "FAIL", f"Invalid browser-extension manifest.json: {exc}", 0, 1
        mv = m.get("manifest_version")
        if mv not in {2, 3} or not m.get("name") or not m.get("version"):
            return "FAIL", "Browser extension manifest.json missing valid manifest_version (2/3), name, or version.", 0, 1
        if not (repo_path / "tests").is_dir():
            return "PASS", f"Browser extension manifest_version={mv} validated.", 1, 0

    # GIS / Geospatial GeoJSON, ASCII Grid (.asc), and GeoTIFF (.tif/.tiff) integrity checks
    if ("gis" in profiles or "geospatial" in profiles) and not (repo_path / "tests").is_dir():
        gis_res = _validate_gis_fixtures(repo_path, ignore_set)
        if gis_res is not None:
            return gis_res

    # Scientific Software numerical tolerance & units verification
    if ({"scientific-software", "r", "julia"} & set(profiles)) and not (repo_path / "tests").is_dir():
        sci_res = _validate_scientific_spec(repo_path)
        if sci_res is not None:
            return sci_res

    # Desktop & Mobile package manifest validation
    if ({"desktop", "mobile"} & set(profiles)) and not (repo_path / "tests").is_dir():
        dm_res = _validate_desktop_mobile_manifests(repo_path, ignore_set)
        if dm_res is not None:
            return dm_res

    # AI-Model metadata check
    if "ai-model" in profiles and not (repo_path / "tests").is_dir():
        if (repo_path / "Modelfile").is_file() or (repo_path / "model_card.md").is_file() or (repo_path / "config.json").is_file():
            if (repo_path / "config.json").is_file():
                try:
                    json.loads((repo_path / "config.json").read_text(encoding="utf-8"))
                except Exception as exc:  # noqa: BLE001
                    return "FAIL", f"Invalid AI model config.json: {exc}", 0, 1
            return "PASS", "AI model metadata/config validated.", 1, 0

    # Multi-platform plugin manifest check
    if "multi-platform-plugin" in profiles and not (repo_path / "tests").is_dir():
        for mp in ["plugin.json", ".claude-plugin/plugin.json", "marketplace.json"]:
            if (repo_path / mp).is_file():
                try:
                    json.loads((repo_path / mp).read_text(encoding="utf-8"))
                    return "PASS", f"Plugin manifest {mp} validated.", 1, 0
                except Exception as exc:  # noqa: BLE001
                    return "FAIL", f"Invalid plugin manifest {mp}: {exc}", 0, 1

    # Database / SQL migration syntax & idempotency check in isolated in-memory SQLite
    if ("database" in profiles or "data-pipeline" in profiles) and not (repo_path / "tests").is_dir():
        sql_files = sorted(f for f in repo_path.rglob("*.sql") if not any(p in ignore_set for p in f.parts))
        if sql_files:
            checked = 0
            conn = sqlite3.connect(":memory:")
            try:
                for sf in sql_files:
                    sql_txt = sf.read_text(encoding="utf-8", errors="replace")
                    conn.executescript(sql_txt)
                    conn.executescript(sql_txt)  # Idempotency check
                    checked += 1
            except sqlite3.Error as exc:
                return "FAIL", f"SQL migration validation failed in {sf.name}: {exc}", checked, 1
            finally:
                conn.close()
            return "PASS", f"Validated {checked} SQL migration script(s) for syntax and idempotency.", checked, 0

    return None


def evaluate_build_gate(
    repo_path: Path,
    profiles: List[str],
    is_self: bool,
    run_builds: bool,
    g03_status: str,
    ignore_dirs: List[str],
    python_compile_status: Optional[str] = None,
) -> Tuple[str, str, List[Dict[str, Any]]]:
    """Validate the repository and each independent nested build root."""
    if not run_builds and not is_self:
        return "NOT RUN", "Build and runtime smoke validation not executed.", []
    modules = discover_submodules(repo_path, ignore_dirs) if not is_self else []
    results = []
    evidence = []
    for path in [repo_path, *modules]:
        label = "." if path == repo_path else path.relative_to(repo_path).as_posix()
        files = [folder / name for folder, names in _walk_scope(path, ignore_dirs, modules) for name in names]
        families = _build_families(path, files) if not is_self else []
        for family in families or [None]:
            status, detail, commands = _evaluate_build_target(
                path, profiles, is_self, python_compile_status or g03_status, files, bool(modules), family,
            )
            results.append((status, f"[{label}] {detail}"))
            evidence.extend({**cmd, "module": label, "family": family} for cmd in commands)
    status = next((candidate for candidate in ("FAIL", "BLOCKED", "PASS") if any(result[0] == candidate for result in results)), "NOT APPLICABLE")
    return status, " ".join(result[1] for result in results), evidence


def _build_families(root: Path, files: List[Path]) -> List[str]:
    names = {path.name for path in files if path.parent == root}
    exts = {path.suffix.lower() for path in files}
    return [family for family, applicable in (
        ("rust", "Cargo.toml" in names), ("go", "go.mod" in names),
        ("dotnet", any(path.parent == root and path.suffix in {".csproj", ".fsproj", ".sln", ".slnx"} for path in files)),
        ("jvm", bool(names & {"pom.xml", "build.gradle", "build.gradle.kts"}) or ".java" in exts),
        ("native", bool(names & {"CMakeLists.txt", "Makefile", "meson.build"}) or bool(exts & {".c", ".cpp", ".cc", ".cxx"})),
        ("swift", "Package.swift" in names), ("dart", "pubspec.yaml" in names),
        ("node", "package.json" in names or "tsconfig.json" in names),
        ("site", bool(names & {"mkdocs.yml", "mkdocs.yaml", "hugo.toml", "hugo.yaml", "_config.yml"})),
        ("infra", bool(names & {"Dockerfile", "main.tf", "Chart.yaml", "compose.yaml", "docker-compose.yml"})),
        ("php", "composer.json" in names), ("ruby", "Gemfile" in names),
        ("r", "DESCRIPTION" in names), ("julia", "Project.toml" in names),
        ("python", ".py" in exts or "pyproject.toml" in names),
    ) if applicable]


def _run_cmake(root: Path, *, test: bool) -> Tuple[int, str, str]:
    with tempfile.TemporaryDirectory(prefix="gqg-cmake-") as build:
        steps = [["cmake", "-S", ".", "-B", build], ["cmake", "--build", build, "--config", "Release"]]
        if test:
            steps.append(["ctest", "--test-dir", build, "-C", "Release", "--output-on-failure", "--no-tests=error"])
        for cmd in steps:
            rc, out, err = _run_tool(cmd, root, timeout=180)
            if rc:
                return rc, out, err
        return rc, out, err


def _evaluate_native_cc_build(repo_path: Path, files: List[Path]) -> Tuple[str, str, List[Dict[str, Any]]]:
    cmds: List[Dict[str, Any]] = []
    if (repo_path / "CMakeLists.txt").is_file():
        if not shutil.which("cmake"):
            return "BLOCKED", "CMakeLists.txt detected but 'cmake' is unavailable.", cmds
        rc, _, err = _run_cmake(repo_path, test=False)
        cmds.append({"command": "cmake configure and build (isolated)", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("CMake build succeeded." if rc == 0 else f"CMake build failed: {err.strip()[:200]}"), cmds
    if (repo_path / "Makefile").is_file():
        if not shutil.which("make"):
            return "BLOCKED", "Makefile detected but 'make' is unavailable.", cmds
        rc, _, err = _run_tool(["make"], repo_path, timeout=180)
        cmds.append({"command": "make", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("Make build succeeded." if rc == 0 else f"Make build failed: {err.strip()[:200]}"), cmds
    if (repo_path / "meson.build").is_file():
        if not shutil.which("meson"):
            return "BLOCKED", "meson.build detected but 'meson' is unavailable.", cmds
        with tempfile.TemporaryDirectory(prefix="gqg-meson-") as bdir:
            rc, _, err = _run_tool(["meson", "setup", bdir], repo_path, timeout=120)
            if rc == 0:
                rc, _, err = _run_tool(["meson", "compile", "-C", bdir], repo_path, timeout=180)
        cmds.append({"command": "meson setup && compile", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("Meson build succeeded." if rc == 0 else f"Meson build failed: {err.strip()[:200]}"), cmds
    cpp_files = [str(f) for f in files if f.suffix.lower() in {".cpp", ".cc", ".cxx"}]
    c_files = [str(f) for f in files if f.suffix.lower() == ".c"]
    compiler = (shutil.which("g++") or shutil.which("clang++")) if cpp_files else (shutil.which("gcc") or shutil.which("clang"))
    if not compiler:
        return "BLOCKED", "Standalone C/C++ sources detected but no C/C++ compiler is available.", cmds
    target_files = cpp_files or c_files
    rc, _, err = _run_tool([compiler, "-fsyntax-only", *target_files], repo_path, timeout=120)
    cmds.append({"command": f"{Path(compiler).name} -fsyntax-only ({len(target_files)} file(s))", "exit_code": rc})
    return ("PASS" if rc == 0 else "FAIL"), ("C/C++ syntax check succeeded." if rc == 0 else f"C/C++ compile failed: {err.strip()[:200]}"), cmds


def _evaluate_infra_build(repo_path: Path) -> Tuple[str, str, List[Dict[str, Any]]]:
    cmds: List[Dict[str, Any]] = []
    checks = [
        (bool(list(repo_path.glob("*.tf"))), "terraform", ["terraform", "validate"]),
        ((repo_path / "Chart.yaml").is_file(), "helm", ["helm", "lint", "."]),
        ((repo_path / "Dockerfile").is_file(), "hadolint", ["hadolint", "Dockerfile"]),
        ((repo_path / "compose.yaml").is_file() or (repo_path / "docker-compose.yml").is_file(), "docker", ["docker", "compose", "config", "-q"]),
    ]
    for present, tool, cmd in checks:
        if not present:
            continue
        if not shutil.which(tool):
            return "BLOCKED", f"Infrastructure manifest detected but '{tool}' is unavailable.", cmds
        rc, out, err = _run_tool(cmd, repo_path, timeout=120)
        cmds.append({"command": " ".join(cmd), "exit_code": rc})
        if rc != 0:
            return "FAIL", f"{tool} validation failed: {(err or out).strip()[:200]}", cmds
    return ("PASS", "Infrastructure validation succeeded.", cmds) if cmds else ("BLOCKED", "No supported infrastructure validator available.", cmds)


def _evaluate_build_target(
    repo_path: Path, profiles: List[str], is_self: bool, g03_status: str, files: List[Path],
    has_modules: bool, family: Optional[str],
) -> Tuple[str, str, List[Dict[str, Any]]]:
    """Evaluate G06 build/runtime checks across all 35 profiles without passing on mere discovery (Q07)."""
    cmds: List[Dict[str, Any]] = []
    if is_self:
        rc, _, _ = _run_tool([sys.executable, str(repo_path / "scripts" / "gqg.py"), "--help"], repo_path, timeout=30)
        cmds.append({"command": "python scripts/gqg.py --help", "exit_code": rc})
        if rc == 0:
            return "PASS", "Pure-Python CLI smoke check passed.", cmds
        return "FAIL", "CLI smoke check failed.", cmds

    # Rust
    if family == "rust":
        if not shutil.which("cargo"):
            return "BLOCKED", "Rust project detected (Cargo.toml) but 'cargo' is unavailable; discovery alone cannot pass G06.", cmds
        rc, _, err = _run_tool(["cargo", "build"], repo_path, timeout=180)
        cmds.append({"command": "cargo build", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("cargo build succeeded." if rc == 0 else f"cargo build failed: {err.strip()[:200]}"), cmds

    # Go
    if family == "go":
        if not shutil.which("go"):
            return "BLOCKED", "Go project detected (go.mod) but 'go' toolchain is unavailable; discovery alone cannot pass G06.", cmds
        rc, _, err = _run_tool(["go", "build", "./..."], repo_path, timeout=120)
        cmds.append({"command": "go build ./...", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("go build ./... succeeded." if rc == 0 else f"go build failed: {err.strip()[:200]}"), cmds

    # .NET / C# / Desktop (.csproj/.sln)
    if family == "dotnet":
        if not shutil.which("dotnet"):
            return "BLOCKED", ".NET project detected but 'dotnet' CLI is unavailable; discovery alone cannot pass G06.", cmds
        rc, out, err = _run_tool(["dotnet", "build", "--nologo"], repo_path, timeout=180)
        cmds.append({"command": "dotnet build --nologo", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("dotnet build succeeded." if rc == 0 else f"dotnet build failed: {(err or out).strip()[:200]}"), cmds

    # Java / Kotlin
    if family == "jvm":
        if (repo_path / "pom.xml").is_file():
            if not shutil.which("mvn"):
                return "BLOCKED", "Maven project detected (pom.xml) but 'mvn' is unavailable.", cmds
            rc, _, err = _run_tool(["mvn", "-B", "compile"], repo_path, timeout=180)
            cmds.append({"command": "mvn -B compile", "exit_code": rc})
            return ("PASS" if rc == 0 else "FAIL"), ("mvn compile succeeded." if rc == 0 else f"mvn compile failed: {err.strip()[:200]}"), cmds
        if (repo_path / "build.gradle").is_file() or (repo_path / "build.gradle.kts").is_file():
            if not shutil.which("gradle"):
                return "BLOCKED", "Gradle project detected but 'gradle' is unavailable.", cmds
            rc, _, err = _run_tool(["gradle", "classes"], repo_path, timeout=180)
            cmds.append({"command": "gradle classes", "exit_code": rc})
            return ("PASS" if rc == 0 else "FAIL"), ("gradle classes succeeded." if rc == 0 else f"gradle classes failed: {err.strip()[:200]}"), cmds
        java_files = [str(f) for f in files if f.suffix == ".java"]
        if java_files:
            if not shutil.which("javac"):
                return "BLOCKED", "Java sources detected but 'javac' is unavailable.", cmds
            rc, _, err = _run_tool(["javac", "-d", str(repo_path / "build"), *java_files], repo_path, timeout=120)
            cmds.append({"command": f"javac ({len(java_files)} file(s))", "exit_code": rc})
            return ("PASS" if rc == 0 else "FAIL"), ("javac compilation succeeded." if rc == 0 else f"javac failed: {err.strip()[:200]}"), cmds

    # C / C++
    if family == "native":
        return _evaluate_native_cc_build(repo_path, files)

    # Swift / Dart / Flutter
    if family == "swift":
        if not shutil.which("swift"):
            return "BLOCKED", "Swift project detected (Package.swift) but 'swift' toolchain is unavailable.", cmds
        rc, _, _ = _run_tool(["swift", "build"], repo_path, timeout=180)
        cmds.append({"command": "swift build", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("swift build succeeded." if rc == 0 else "swift build failed."), cmds

    if family == "dart" and (_uses_flutter(repo_path) or "dart" not in profiles and "flutter" in profiles):
        if not shutil.which("flutter"):
            return "BLOCKED", "Flutter project detected but 'flutter' SDK is unavailable.", cmds
        rc, _, _ = _run_tool(["flutter", "analyze"], repo_path, timeout=180)
        cmds.append({"command": "flutter analyze", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("flutter analyze succeeded." if rc == 0 else "flutter analyze failed."), cmds

    if family == "dart":
        if not shutil.which("dart"):
            return "BLOCKED", "Dart project detected (pubspec.yaml) but 'dart' SDK is unavailable.", cmds
        rc, _, _ = _run_tool(["dart", "analyze"], repo_path, timeout=120)
        cmds.append({"command": "dart analyze", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("dart analyze succeeded." if rc == 0 else "dart analyze failed."), cmds

    # Node / TypeScript / Web build script
    pkg_json = repo_path / "package.json"
    if family == "node" and pkg_json.is_file():
        if "build" in _package_scripts(repo_path):
            if not shutil.which("npm"):
                return "BLOCKED", "Node/TS build script detected in package.json but 'npm' is unavailable.", cmds
            rc, _, err = _run_tool(["npm", "run", "build"], repo_path, timeout=180)
            cmds.append({"command": "npm run build", "exit_code": rc})
            return ("PASS" if rc == 0 else "FAIL"), ("npm run build succeeded." if rc == 0 else f"npm run build failed: {err.strip()[:200]}"), cmds
        if not (repo_path / "tsconfig.json").is_file() and shutil.which("node"):
            all_js = [f for f in files if f.suffix in {".js", ".mjs", ".cjs"}]
            if all_js:
                for jf in all_js:
                    rc, _, err = _run_tool(["node", "--check", str(jf)], repo_path, timeout=30)
                    if rc != 0:
                        cmds.append({"command": f"node --check {jf.name}", "exit_code": rc})
                        return "FAIL", f"JavaScript syntax check failed in {jf.name}: {err.strip()[:160]}", cmds
                cmds.append({"command": f"node --check ({len(all_js)} files)", "exit_code": 0})
                return "PASS", f"Node syntax check succeeded ({len(all_js)} JS/MJS file(s)).", cmds
            return "NOT APPLICABLE", "Node package without build script or JS source files.", cmds
    if family == "node" and (repo_path / "tsconfig.json").is_file():
        local_tsc = repo_path / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
        tool = str(local_tsc) if local_tsc.is_file() else shutil.which("tsc")
        if not tool:
            return "BLOCKED", "TypeScript project detected but 'tsc' is unavailable.", cmds
        rc, out, err = _run_tool([tool, "--noEmit", "--project", "tsconfig.json"], repo_path, timeout=120)
        cmds.append({"command": "tsc --noEmit --project tsconfig.json", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("TypeScript compilation succeeded." if rc == 0 else (err or out).strip()[:200]), cmds

    # Static Site Generators (MkDocs / Hugo / Jekyll)
    if family == "site" and ((repo_path / "mkdocs.yml").is_file() or (repo_path / "mkdocs.yaml").is_file()):
        mk = shutil.which("mkdocs") or (str(Path(sys.executable).parent / ("mkdocs.exe" if os.name == "nt" else "mkdocs")) if (Path(sys.executable).parent / ("mkdocs.exe" if os.name == "nt" else "mkdocs")).exists() else None)
        if mk:
            generator = [mk]
        elif importlib.util.find_spec("mkdocs") is not None:
            generator = [sys.executable, "-m", "mkdocs"]
        else:
            return "BLOCKED", "MkDocs config detected but 'mkdocs' is unavailable.", cmds
        rc, _, err = _run_tool([*generator, "build", "--strict"], repo_path, timeout=120)
        cmds.append({"command": "mkdocs build --strict", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("mkdocs build --strict succeeded." if rc == 0 else f"mkdocs build failed: {err.strip()[:200]}"), cmds

    if family == "site" and ((repo_path / "hugo.toml").is_file() or (repo_path / "hugo.yaml").is_file()):
        if not shutil.which("hugo"):
            return "BLOCKED", "Hugo site config detected but 'hugo' binary is unavailable.", cmds
        rc, _, err = _run_tool(["hugo"], repo_path, timeout=120)
        cmds.append({"command": "hugo", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("hugo build succeeded." if rc == 0 else f"hugo build failed: {err.strip()[:200]}"), cmds

    if family == "site" and (repo_path / "_config.yml").is_file():
        if not shutil.which("jekyll"):
            return "BLOCKED", "Jekyll _config.yml detected but 'jekyll' binary is unavailable.", cmds
        rc, _, err = _run_tool(["jekyll", "build"], repo_path, timeout=120)
        cmds.append({"command": "jekyll build", "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), ("jekyll build succeeded." if rc == 0 else f"jekyll build failed: {err.strip()[:200]}"), cmds

    # Infrastructure checks
    if family == "infra":
        return _evaluate_infra_build(repo_path)

    native_builds = {
        "php": ["composer", "validate", "--strict"],
        "ruby": ["bundle", "check"],
        "r": ["R", "CMD", "build", "--no-build-vignettes", "."],
        "julia": ["julia", "--project=.", "-e", "using Pkg; Pkg.precompile()"],
    }
    if family in native_builds:
        cmd = native_builds[family]
        if not shutil.which(cmd[0]):
            return "BLOCKED", f"Required {family} tool '{cmd[0]}' is unavailable.", cmds
        rc, out, err = _run_tool(cmd, repo_path, timeout=180)
        cmds.append({"command": " ".join(cmd), "exit_code": rc})
        return ("PASS" if rc == 0 else "FAIL"), (f"{family} validation succeeded." if rc == 0 else (err or out).strip()[:200]), cmds

    # Python / Scripted / GIS / Scientific
    if family == "python":
        return ("PASS" if g03_status == "PASS" else "FAIL"), ("Python bytecode compilation succeeded." if g03_status == "PASS" else "Python compilation failed."), cmds

    if family is not None:
        return "BLOCKED", f"Required {family} build target has no verified runner.", cmds
    if has_modules and not any(path.parent == repo_path and (path.name in MODULE_MARKERS or path.suffix in MODULE_SUFFIXES) for path in files):
        return "NOT APPLICABLE", "No standalone build manifest at this scope.", cmds

    if set(profiles).issubset({"generic", "documentation", "web", "ai-agent", "ai-skill", "ai-model", "browser-extension", "gis", "geospatial", "multi-platform-plugin"}):
        return "NOT APPLICABLE", "No compiled or bundled build target detected.", cmds

    return "BLOCKED", f"Build runner for profile(s) {', '.join(profiles)} not configured or unavailable.", cmds


def _package_scripts(root: Path) -> Dict[str, str]:
    try:
        data = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    scripts = data.get("scripts") if isinstance(data, dict) else None
    return {key: val for key, val in scripts.items() if isinstance(val, str) and val.strip()} if isinstance(scripts, dict) else {}


def _uses_flutter(root: Path) -> bool:
    pubspec = root / "pubspec.yaml"
    return pubspec.is_file() and bool(re.search(r"^\s+sdk:\s*flutter\b", pubspec.read_text(encoding="utf-8"), re.MULTILINE))


def _native_test_commands(root: Path, ignore_dirs: List[str], submodules: List[Path], self_check: bool):
    commands: List[Tuple[str, List[str]]] = []
    missing: List[str] = []
    files = [path / name for path, names in _walk_scope(root, ignore_dirs, submodules) for name in names]
    python_tests = [path for path in files if path.suffix == ".py" and (path.stem.startswith("test_") or path.stem.endswith("_test"))]
    pyproject = root / "pyproject.toml"
    project_settings = {}
    if pyproject.is_file():
        try:
            project_settings = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError:
            missing.append("Invalid pyproject.toml prevents Python test runner selection.")
    pytest_configured = any((root / name).is_file() for name in ("pytest.ini", "conftest.py")) or "pytest" in project_settings.get("tool", {})
    if not self_check and (pytest_configured or any(path.parent != root / "tests" for path in python_tests)):
        commands.append(("pytest", [sys.executable, "-m", "pytest", "-q", *[path.relative_to(root).as_posix() for path in sorted(python_tests)]]))
    elif self_check or python_tests:
        commands.append(("unittest", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"]))
    elif pyproject.is_file() or (root / "setup.py").is_file():
        missing.append("Python package has no configured or discovered test suite.")

    for marker, runner, cmd in (
        ("Cargo.toml", "cargo", ["cargo", "test"]),
        ("go.mod", "go", ["go", "test", "-v", "./..."]),
        ("pom.xml", "maven", ["mvn", "-B", "test"]),
        ("Package.swift", "swift", ["swift", "test"]),
        ("dbt_project.yml", "dbt", ["dbt", "test"]),
    ):
        if (root / marker).is_file():
            commands.append((runner, cmd))
    if (root / "build.gradle").is_file() or (root / "build.gradle.kts").is_file():
        commands.append(("gradle", ["gradle", "test", "--console=plain"]))
    if (root / "CMakeLists.txt").is_file():
        commands.append(("ctest", ["ctest"]))
    elif (root / "meson.build").is_file():
        commands.append(("meson", ["meson", "test"]))
    elif (root / "Makefile").is_file():
        missing.append("A native C/C++ test target must be configured for this build layout.")
    if (root / "pubspec.yaml").is_file():
        runner = "flutter" if _uses_flutter(root) else "dart"
        commands.append((runner, [runner, "test", "--reporter", "expanded"]))
    if (root / "composer.json").is_file():
        commands.append(("phpunit", ["composer", "exec", "phpunit"]))
    if (root / "Gemfile").is_file():
        commands.append(("rspec", ["bundle", "exec", "rspec"]))

    dotnet_projects = sorted(path for path in files if path.parent == root and path.suffix.lower() in {".csproj", ".fsproj"})
    solutions = sorted(root.glob("*.sln")) + sorted(root.glob("*.slnx"))
    if dotnet_projects or solutions:
        is_test = re.compile(r"Microsoft\.NET\.Test\.Sdk|xunit|nunit|mstest", re.IGNORECASE)
        test_projects = [path for path in dotnet_projects if is_test.search(path.read_text(encoding="utf-8", errors="replace"))]
        if solutions:
            commands.extend(("dotnet", ["dotnet", "test", path.name, "--nologo"]) for path in solutions)
        elif test_projects:
            commands.extend(("dotnet", ["dotnet", "test", path.name, "--nologo"]) for path in test_projects)
        else:
            missing.append(".NET project has no Microsoft.NET.Test.Sdk test suite configured.")

    node_tests = [path.relative_to(root).as_posix() for path in files
                  if path.suffix in {".js", ".mjs", ".cjs"} and (".test." in path.name or path.stem.startswith("test-"))]
    script = _package_scripts(root).get("test", "")
    if script and "no test specified" not in script.lower():
        commands.append(("node", ["npm", "test"]))
    elif node_tests:
        commands.append(("node", ["node", "--test", *sorted(node_tests)]))
    elif any(path.suffix in {".js", ".mjs", ".cjs", ".ts", ".tsx"} for path in files) and (root / "package.json").is_file():
        missing.append("Node package has executable sources without a configured test suite.")

    if (root / "DESCRIPTION").is_file():
        commands.append(("r", ["Rscript", "-e", "testthat::test_local()"]))
    if (root / "Project.toml").is_file():
        commands.append(("julia", ["julia", "--project=.", "-e", "using Pkg; Pkg.test()"]))
    return commands, missing


def evaluate_test_gate(
    repo_path: Path,
    profiles: List[str],
    is_self: bool,
    ignore_dirs: List[str],
    *,
    native_quality_entry: bool = False,
) -> Dict[str, Any]:
    """Execute G04 tests across root and submodules using stack-native runners."""
    quality_script = repo_path / "scripts" / "quality-check.py"
    use_quality_entry = native_quality_entry and quality_script.is_file() and quality_script.resolve().is_relative_to(repo_path.resolve())
    # A native suite exercises its actual prerequisites. The GIS import probe remains
    # the fallback for repositories with only inferred runners.
    gis_blocker = None if use_quality_entry else check_gis_runtime_requirements(repo_path, profiles, ignore_dirs)
    if gis_blocker:
        return {
            "status": "BLOCKED",
            "summary": gis_blocker,
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "blocked": 1,
            "commands": [],
            "modules": [],
        }

    targets: List[Tuple[str, Path]] = []
    submods = discover_submodules(repo_path, ignore_dirs)
    targets.append(("root", repo_path))
    for sm in submods:
        targets.append((sm.relative_to(repo_path).as_posix(), sm))

    total_passed = 0
    total_failed = 0
    total_skipped = 0
    total_count = 0
    commands: List[Dict[str, Any]] = []
    module_results: List[Dict[str, Any]] = []
    blockers: List[str] = []

    for mod_name, mod_dir in targets:
        if use_quality_entry and mod_name == "root":
            test_commands, missing = [("project-quality", [sys.executable, "scripts/quality-check.py"])], []
        else:
            test_commands, missing = _native_test_commands(mod_dir, ignore_dirs, submods, is_self and mod_name == "root")
        blockers.extend(f"[{mod_name}] {reason}" for reason in missing)
        for runner, cmd in test_commands:
            if cmd[0] != sys.executable and not shutil.which(cmd[0]):
                blockers.append(f"[{mod_name}] Required test tool '{cmd[0]}' is unavailable.")
                continue
            if runner == "pytest" and importlib.util.find_spec("pytest") is None:
                blockers.append(f"[{mod_name}] Required Python test module 'pytest' is unavailable.")
                continue
            if runner == "ctest":
                rc, out, err = _run_cmake(mod_dir, test=True)
                cmd = ["cmake", "configure", "build", "and", "ctest", "(isolated)"]
            else:
                rc, out, err = _run_tool(cmd, mod_dir, timeout=360 if runner == "project-quality" else 180)
            commands.append({"command": f"[{mod_name}] {Path(cmd[0]).name} {' '.join(cmd[1:])}", "exit_code": rc})
            parsed = parse_test_output(out + "\n" + err, rc, runner=runner)
            module_results.append({"module": mod_name, "runner": runner, **parsed, "exit_code": rc})
            if rc in {124, 127} or (rc == 0 and parsed["total"] == 0):
                blockers.append(f"[{mod_name}] {runner} did not produce confirmed test results (exit {rc}).")
                continue
            total_passed += parsed["passed"]
            total_failed += parsed["failed"]
            total_skipped += parsed["skipped"]
            total_count += parsed["total"]

    if not module_results and not blockers:
        dom = _validate_domain_checks(repo_path, profiles, ignore_dirs)
        if dom is not None:
            st, msg, p_cnt, f_cnt = dom
            return {
                "status": st,
                "summary": msg,
                "passed": p_cnt,
                "failed": f_cnt,
                "skipped": 0,
                "blocked": 0,
                "commands": commands,
                "modules": module_results,
            }
        if (
            set(profiles).issubset({"documentation", "generic", "web"})
            and not (repo_path / "package.json").is_file()
            and not any(f for f in repo_path.rglob("*.py") if not any(p in set(ignore_dirs) for p in f.parts))
            and not any(f for f in repo_path.rglob("*.js") if not any(p in set(ignore_dirs) for p in f.parts))
        ):
            return {
                "status": "NOT APPLICABLE",
                "summary": "Pure documentation/generic repository without executable code tests.",
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "blocked": 0,
                "commands": commands,
                "modules": module_results,
            }

    if total_failed > 0:
        return {
            "status": "FAIL",
            "summary": f"{total_failed} test(s) failed ({total_passed} passed, {total_skipped} skipped).",
            "passed": total_passed,
            "failed": total_failed,
            "skipped": total_skipped,
            "blocked": len(blockers),
            "commands": commands,
            "modules": module_results,
        }
    if blockers:
        return {
            "status": "BLOCKED",
            "summary": "; ".join(blockers),
            "passed": total_passed,
            "failed": 0,
            "skipped": total_skipped,
            "blocked": len(blockers),
            "commands": commands,
            "modules": module_results,
        }
    if total_passed == 0 and total_skipped > 0:
        return {
            "status": "BLOCKED",
            "summary": f"All {total_skipped} test(s) were skipped; skipped tests cannot pass G04.",
            "passed": 0,
            "failed": 0,
            "skipped": total_skipped,
            "blocked": 1,
            "commands": commands,
            "modules": module_results,
        }
    if total_count == 0 or not module_results:
        return {
            "status": "BLOCKED",
            "summary": "No automated test runner detected or configured.",
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "blocked": 1,
            "commands": commands,
            "modules": module_results,
        }
    if total_skipped > 0:
        return {
            "status": "WARNING",
            "summary": f"{total_passed} test(s) passed, {total_skipped} skipped.",
            "passed": total_passed,
            "failed": 0,
            "skipped": total_skipped,
            "blocked": 0,
            "commands": commands,
            "modules": module_results,
        }
    return {
        "status": "PASS",
        "summary": f"All {total_passed} automated test(s) passed.",
        "passed": total_passed,
        "failed": 0,
        "skipped": 0,
        "blocked": 0,
        "commands": commands,
        "modules": module_results,
    }


def _check_wgs84_coords(coords: Any) -> bool:
    if isinstance(coords, list) and coords and isinstance(coords[0], (int, float)):
        lon, lat = float(coords[0]), float(coords[1]) if len(coords) > 1 else 0.0
        return -180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0
    if isinstance(coords, list):
        return all(_check_wgs84_coords(item) for item in coords)
    return False


def _validate_gis_fixtures(repo_path: Path, ignore_set: set[str]) -> Optional[Tuple[str, str, int, int]]:
    geojsons = sorted(f for f in repo_path.rglob("*.geojson") if not any(p in ignore_set for p in f.parts))
    ascs = sorted(f for f in repo_path.rglob("*.asc") if not any(p in ignore_set for p in f.parts))
    tifs = sorted(f for f in repo_path.rglob("*.tif*") if f.suffix.lower() in {".tif", ".tiff"} and not any(p in ignore_set for p in f.parts))
    if not (geojsons or ascs or tifs):
        return None
    checked = 0
    for gf in geojsons:
        try:
            data = json.loads(gf.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            return "FAIL", f"Invalid GeoJSON in {gf.name}: {exc}", checked, 1
        if data.get("type") not in {"FeatureCollection", "Feature", "Point", "Polygon", "LineString", "MultiPolygon"}:
            return "FAIL", f"Invalid GeoJSON root type in {gf.name}.", checked, 1
        geoms = [f.get("geometry") for f in data.get("features", [])] if data.get("type") == "FeatureCollection" else ([data.get("geometry")] if data.get("type") == "Feature" else [data])
        for geom in geoms:
            if not isinstance(geom, dict) or not geom.get("coordinates"):
                continue
            if not _check_wgs84_coords(geom["coordinates"]):
                return "FAIL", f"Out-of-range WGS84 coordinates in {gf.name}.", checked, 1
            if geom.get("type") == "Polygon":
                for ring in geom["coordinates"]:
                    if len(ring) < 4 or ring[0] != ring[-1]:
                        return "FAIL", f"Unclosed or degenerate Polygon ring in {gf.name}.", checked, 1
        checked += 1
    for af in ascs:
        lines = [ln.strip() for ln in af.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        headers: Dict[str, float] = {}
        row_start = 0
        for idx, ln in enumerate(lines):
            parts = ln.split()
            if len(parts) == 2 and parts[0].lower() in {"ncols", "nrows", "xllcorner", "yllcorner", "xllcenter", "yllcenter", "cellsize", "nodata_value"}:
                headers[parts[0].lower()] = float(parts[1])
                row_start = idx + 1
            else:
                break
        ncols, nrows, cellsize = int(headers.get("ncols", 0)), int(headers.get("nrows", 0)), headers.get("cellsize", 0.0)
        if ncols <= 0 or nrows <= 0 or cellsize <= 0:
            return "FAIL", f"Invalid ASCII Grid header in {af.name}.", checked, 1
        data_rows = lines[row_start:]
        if len(data_rows) != nrows or any(len(r.split()) != ncols for r in data_rows):
            return "FAIL", f"ASCII Grid cell count mismatch in {af.name} (expected {nrows}x{ncols}).", checked, 1
        checked += 1
    for tf in tifs:
        raw = tf.read_bytes()
        if len(raw) < 16 or raw[:2] not in {b"II", b"MM"}:
            return "FAIL", f"Invalid TIFF/GeoTIFF header in {tf.name}.", checked, 1
        endian = "<" if raw[:2] == b"II" else ">"
        magic = struct.unpack(endian + "H", raw[2:4])[0]
        if magic not in {42, 43}:
            return "FAIL", f"Invalid TIFF magic number in {tf.name}.", checked, 1
        if magic == 42:
            ifd_off = struct.unpack(endian + "I", raw[4:8])[0]
            if ifd_off + 2 > len(raw):
                return "FAIL", f"Truncated TIFF IFD in {tf.name}.", checked, 1
            count = struct.unpack(endian + "H", raw[ifd_off : ifd_off + 2])[0]
            tags = {struct.unpack(endian + "H", raw[ifd_off + 2 + i * 12 : ifd_off + 4 + i * 12])[0] for i in range(count) if ifd_off + 2 + (i + 1) * 12 <= len(raw)}
            if not (tags & {33550, 33922, 34735}):
                return "FAIL", f"TIFF {tf.name} is missing GeoTIFF georeferencing tags (33550/33922/34735).", checked, 1
        checked += 1
    return "PASS", f"Validated {checked} geospatial fixture(s) (GeoJSON/ASCII Grid/GeoTIFF).", checked, 0


def _validate_scientific_spec(repo_path: Path) -> Optional[Tuple[str, str, int, int]]:
    spec_path = next((repo_path / name for name in ("scientific-spec.json", "reference_results.json") if (repo_path / name).is_file()), None)
    if not spec_path:
        return None
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return "FAIL", f"Invalid scientific spec {spec_path.name}: {exc}", 0, 1
    samples = spec.get("samples", [])
    if not samples:
        return "FAIL", f"Scientific spec {spec_path.name} defines no reference samples.", 0, 1
    checked = 0
    for s in samples:
        if s.get("expected_unit") != s.get("observed_unit"):
            return "FAIL", f"Unit mismatch in sample {s.get('name', checked)}: {s.get('observed_unit')} != {s.get('expected_unit')}.", checked, 1
        exp, obs = float(s["expected"]), float(s["observed"])
        atol = float(s.get("atol", 1e-6))
        rtol = float(s.get("rtol", 1e-4))
        if abs(obs - exp) > atol + rtol * abs(exp):
            return "FAIL", f"Numerical tolerance exceeded in sample {s.get('name', checked)}: |{obs} - {exp}| > {atol + rtol * abs(exp)}.", checked, 1
        checked += 1
    return "PASS", f"Validated {checked} scientific numerical sample(s) within declared units and tolerances.", checked, 0


def _validate_desktop_mobile_manifests(repo_path: Path, ignore_set: set[str]) -> Optional[Tuple[str, str, int, int]]:
    checked = 0
    for appx in sorted(f for f in repo_path.rglob("Package.appxmanifest") if not any(p in ignore_set for p in f.parts)):
        try:
            root = ET.fromstring(appx.read_text(encoding="utf-8"))
        except ET.ParseError as exc:
            return "FAIL", f"Malformed MSIX manifest {appx.name}: {exc}", checked, 1
        if not any(el.tag.endswith("Identity") and el.attrib.get("Name") for el in root.iter()):
            return "FAIL", f"MSIX manifest {appx.name} missing Identity Name.", checked, 1
        checked += 1
    for am in sorted(f for f in repo_path.rglob("AndroidManifest.xml") if not any(p in ignore_set for p in f.parts)):
        try:
            root = ET.fromstring(am.read_text(encoding="utf-8"))
        except ET.ParseError as exc:
            return "FAIL", f"Malformed AndroidManifest.xml: {exc}", checked, 1
        if not root.attrib.get("package") and not any(el.tag.endswith("application") for el in root.iter()):
            return "FAIL", "AndroidManifest.xml missing package or application node.", checked, 1
        checked += 1
    for tc in sorted(f for f in repo_path.rglob("tauri.conf.json") if not any(p in ignore_set for p in f.parts)):
        try:
            data = json.loads(tc.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            return "FAIL", f"Invalid tauri.conf.json: {exc}", checked, 1
        if not (data.get("identifier") or (data.get("tauri") or {}).get("bundle", {}).get("identifier")):
            return "FAIL", "tauri.conf.json missing bundle identifier.", checked, 1
        checked += 1
    if checked:
        return "PASS", f"Validated {checked} desktop/mobile package manifest(s).", checked, 0
    return None


def audit_licenses_and_provenance(repo_path: Path) -> Dict[str, Any]:
    """Audit project & dependency licenses, SBOM files, and pinned build provenance attestations."""
    repo_path = repo_path.resolve()
    project_license = "UNKNOWN"
    lic_file = repo_path / "LICENSE"
    if lic_file.is_file():
        txt = lic_file.read_text(encoding="utf-8", errors="replace")
        for needle, spdx in (("MIT License", "MIT"), ("Apache License", "Apache-2.0"), ("GNU GENERAL PUBLIC LICENSE", "GPL"), ("BSD 3-Clause", "BSD-3-Clause")):
            if needle in txt:
                project_license = spdx
                break
    dep_licenses: Dict[str, str] = {}
    warnings: List[str] = []
    lock = repo_path / "package-lock.json"
    if lock.is_file():
        try:
            ldata = json.loads(lock.read_text(encoding="utf-8"))
            for pkg_path, meta in (ldata.get("packages") or {}).items():
                if not pkg_path or not isinstance(meta, dict):
                    continue
                lic = str(meta.get("license") or "UNKNOWN")
                dep_licenses[pkg_path] = lic
                if lic.upper().startswith(("GPL", "AGPL")):
                    warnings.append(f"Strong copyleft dependency license in {pkg_path}: {lic}")
                elif lic == "UNKNOWN":
                    warnings.append(f"Unknown dependency license in {pkg_path}")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Could not parse package-lock.json licenses: {exc}")
    sbom_files = [f.relative_to(repo_path).as_posix() for f in sorted(repo_path.glob("*")) if f.is_file() and (f.name in {"sbom.json", "bom.json"} or f.name.endswith(".spdx.json"))]
    for sf in sbom_files:
        try:
            sdata = json.loads((repo_path / sf).read_text(encoding="utf-8"))
            for comp in sdata.get("components", sdata.get("packages", [])):
                name = str(comp.get("name", "component"))
                lic = str(comp.get("licenseConcluded") or (comp.get("licenses") or [{}])[0].get("license", {}).get("id", "UNKNOWN"))
                dep_licenses[name] = lic
                if lic.upper().startswith(("GPL", "AGPL")):
                    warnings.append(f"Copyleft license in SBOM {sf} for {name}: {lic}")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Invalid SBOM file {sf}: {exc}")
    attestation_workflows: List[str] = []
    wf_dir = repo_path / ".github" / "workflows"
    if wf_dir.is_dir():
        for wf in sorted(wf_dir.glob("*.yml")):
            wtxt = wf.read_text(encoding="utf-8", errors="replace")
            if re.search(r"actions/attest-build-provenance@[0-9a-f]{40}", wtxt) and "attestations: write" in wtxt and "id-token: write" in wtxt:
                attestation_workflows.append(wf.relative_to(repo_path).as_posix())
    checksums_present = (repo_path / "dist" / "SHA256SUMS").is_file() and (repo_path / "dist" / "manifest.json").is_file()
    status = "WARNING" if warnings else ("PASS" if project_license != "UNKNOWN" else "WARNING")
    return {
        "status": status,
        "project_license": project_license,
        "dependency_licenses": dep_licenses,
        "sbom_files": sbom_files,
        "provenance": {
            "pinned_attestation_workflows": attestation_workflows,
            "dist_checksums_present": checksums_present,
            "attested_release_pipeline": len(attestation_workflows) > 0,
        },
        "warnings": warnings,
    }
