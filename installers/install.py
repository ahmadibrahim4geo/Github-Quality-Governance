#!/usr/bin/env python3
"""
GitHub Quality Governance (GQG) — Cross-Platform Installer, Upgrader, Uninstaller & Rollback Tool.

Supports:
- Native Agent Skills directories (user-level and project-level)
- Platform adapters
- Offline ZIP archive installation
- Backup, upgrade, rollback, uninstall, and post-install verification
- Zero admin privileges required
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Dict, List, Optional


SKILL_NAME = "github-quality-governance"
DEFAULT_SOURCE = Path(__file__).resolve().parent.parent

PLATFORM_PATHS: Dict[str, Dict[str, str]] = {
    "agents": {"project": ".agents/skills", "user": "~/.agents/skills"},
    "codex": {"project": ".agents/skills", "user": "~/.agents/skills"},
    "claude": {"project": ".claude/skills", "user": "~/.claude/skills"},
    "cursor": {"project": ".cursor/skills", "user": "~/.cursor/skills"},
    "gemini": {"project": ".gemini/skills", "user": "~/.gemini/skills"},
    "antigravity": {"project": ".agents/skills", "user": "~/.gemini/config/skills"},
    "copilot": {"project": ".github/skills", "user": "~/.copilot/skills"},
    "windsurf": {"project": ".windsurf/skills", "user": "~/.codeium/windsurf/skills"},
    "opencode": {"project": ".opencode/skills", "user": "~/.config/opencode/skills"},
    "cline": {"project": ".cline/skills", "user": "~/.cline/skills"},
    "roo": {"project": ".roo/skills", "user": "~/.roo/skills"},
    "kilo": {"project": ".kilocode/skills", "user": "~/.kilocode/skills"},
    "goose": {"project": ".goose/skills", "user": "~/.config/goose/skills"},
    "qwen": {"project": ".qwen/skills", "user": "~/.qwen/skills"},
    "kimi": {"project": ".kimi/skills", "user": "~/.kimi/skills"},
    "devin": {"project": ".devin/skills", "user": "~/.devin/skills"},
    "deepseek": {"project": ".agents/skills", "user": "~/.agents/skills"},
}

INSTALL_ITEMS = [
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
    "docs",
]


def resolve_target_dir(
    platform: str,
    scope: str,
    project_root: Optional[Path] = None,
    custom_dir: Optional[Path] = None,
    home_override: Optional[Path] = None,
) -> Path:
    if custom_dir is not None:
        return custom_dir.resolve() / SKILL_NAME

    if platform not in PLATFORM_PATHS:
        raise ValueError(f"Unsupported platform '{platform}'. Valid options: {', '.join(sorted(PLATFORM_PATHS))}")

    template = PLATFORM_PATHS[platform][scope]
    if scope == "user":
        home = home_override.resolve() if home_override else Path.home()
        rel = template.replace("~/", "", 1)
        return home / rel / SKILL_NAME

    base = project_root.resolve() if project_root else Path.cwd()
    return base / template / SKILL_NAME


def _backup_existing(target: Path, backup_root: Path) -> Path:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_root.mkdir(parents=True, exist_ok=True)
    counter = 0
    while True:
        suffix = f".{counter}" if counter else ""
        backup_dir = backup_root / f"{target.name}.backup.{stamp}{suffix}"
        if not backup_dir.exists():
            break
        counter += 1
    target.rename(backup_dir)
    return backup_dir


def _latest_backup(target: Path, backup_root: Path) -> Optional[Path]:
    if not backup_root.is_dir():
        return None
    candidates = sorted(
        [p for p in backup_root.iterdir() if p.is_dir() and p.name.startswith(f"{target.name}.backup.")],
        reverse=True,
    )
    return candidates[0] if candidates else None


def _copy_from_source(source: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for item in INSTALL_ITEMS:
        src = source / item
        if not src.exists():
            continue
        dst = dest / item
        if src.is_file():
            shutil.copy2(src, dst)
        else:
            shutil.copytree(
                src,
                dst,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".git"),
            )


def _extract_from_zip(zip_path: Path, dest: Path, expected_sha256: Optional[str] = None) -> None:
    if not zip_path.is_file():
        raise FileNotFoundError(f"Offline archive not found: {zip_path}")

    if expected_sha256:
        actual = hashlib.sha256(zip_path.read_bytes()).hexdigest()
        if actual.lower() != expected_sha256.lower():
            raise ValueError(f"Archive SHA-256 mismatch: {actual} != {expected_sha256}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        with zipfile.ZipFile(zip_path, "r") as zf:
            seen = set()
            for info in zf.infolist():
                relative = PurePosixPath(info.filename)
                windows = PureWindowsPath(info.filename)
                normalized = relative.as_posix().casefold()
                if (relative.is_absolute() or windows.anchor or "\\" in info.filename
                        or ".." in relative.parts or any(":" in part for part in relative.parts)):
                    raise ValueError(f"Unsafe path in archive: {info.filename}")
                if normalized in seen:
                    raise ValueError(f"Duplicate path in archive: {info.filename}")
                seen.add(normalized)
            zf.extractall(tmp_path)

        extracted_root = tmp_path / SKILL_NAME
        if not extracted_root.is_dir():
            extracted_root = tmp_path
        _copy_from_source(extracted_root, dest)


def verify_installation(dest: Path) -> Dict[str, object]:
    required = [
        "SKILL.md",
        "VERSION",
        "quality-gates/gates.json",
        "profiles/profiles.json",
        "scripts/gqg.py",
    ]
    version = (dest / "VERSION").read_text(encoding="utf-8").strip() if (dest / "VERSION").is_file() else None
    if version not in {"1.0.0", "1.0.1"}:
        required.extend(["scripts/gqg_docs.py", "scripts/gqg_github.py", "scripts/gqg_profiles.py", "scripts/gqg_self_verifier.py"])
    missing = [r for r in required if not (dest / r).is_file()]
    return {
        "verified": len(missing) == 0,
        "path": str(dest),
        "version": version,
        "missing": missing,
    }


def _rename_with_retry(src: Path, dest: Path, attempts: int = 8) -> None:
    for idx in range(attempts):
        try:
            src.rename(dest)
            return
        except PermissionError:
            if idx == attempts - 1:
                raise
            time.sleep(0.05 * (idx + 1))


def _swap_installation(staged: Path, dest: Path, *, force: bool) -> Optional[Path]:
    backup = None
    if dest.exists():
        if not force:
            raise FileExistsError(f"Destination already exists: {dest}")
        backup = _backup_existing(dest, dest.parent / ".gqg-backups")
    try:
        _rename_with_retry(staged, dest)
    except OSError:
        if backup and not dest.exists():
            _rename_with_retry(backup, dest)
        raise
    return backup


def install_skill(
    platform: str = "agents",
    scope: str = "project",
    project_root: Optional[Path] = None,
    custom_dir: Optional[Path] = None,
    home_override: Optional[Path] = None,
    source_dir: Path = DEFAULT_SOURCE,
    from_zip: Optional[Path] = None,
    expected_sha256: Optional[str] = None,
    force: bool = False,
) -> Dict[str, object]:
    dest = resolve_target_dir(platform, scope, project_root, custom_dir, home_override)
    if dest.exists() and not force:
        raise FileExistsError(
            f"Destination already exists: {dest}. Re-run with --force (creates backup) or use uninstall."
        )

    dest.parent.mkdir(parents=True, exist_ok=True)
    stage_parent = Path(tempfile.mkdtemp(prefix=".gqg-stage-", dir=str(dest.parent)))
    staged_dest = stage_parent / SKILL_NAME

    try:
        # 1. Stage and verify new version BEFORE touching any existing installation
        if from_zip:
            _extract_from_zip(from_zip.resolve(), staged_dest, expected_sha256=expected_sha256)
        else:
            _copy_from_source(source_dir.resolve(), staged_dest)

        staged_check = verify_installation(staged_dest)
        if not staged_check["verified"]:
            raise RuntimeError(f"Staged installation failed verification: missing {staged_check['missing']}")

        # 2. Backup existing install and perform swap with automatic rollback on failure
        backup_created = _swap_installation(staged_dest, dest, force=force)
    finally:
        if stage_parent.exists():
            shutil.rmtree(stage_parent, ignore_errors=True)

    check = verify_installation(dest)
    check["backup_path"] = str(backup_created) if backup_created else None
    check["platform"] = platform
    check["scope"] = scope
    return check


def uninstall_skill(
    platform: str = "agents",
    scope: str = "project",
    project_root: Optional[Path] = None,
    custom_dir: Optional[Path] = None,
    home_override: Optional[Path] = None,
) -> Dict[str, object]:
    dest = resolve_target_dir(platform, scope, project_root, custom_dir, home_override)
    if not dest.exists():
        return {"removed": False, "reason": f"Not installed at {dest}"}
    shutil.rmtree(dest)
    return {"removed": True, "path": str(dest)}


def rollback_skill(
    platform: str = "agents",
    scope: str = "project",
    project_root: Optional[Path] = None,
    custom_dir: Optional[Path] = None,
    home_override: Optional[Path] = None,
) -> Dict[str, object]:
    dest = resolve_target_dir(platform, scope, project_root, custom_dir, home_override)
    backup_root = dest.parent / ".gqg-backups"
    backup = _latest_backup(dest, backup_root)
    if backup is None:
        return {"rolled_back": False, "reason": "No backup found."}

    with tempfile.TemporaryDirectory(prefix=".gqg-restore-", dir=dest.parent) as stage_dir:
        staged = Path(stage_dir) / SKILL_NAME
        shutil.copytree(backup, staged, symlinks=True)
        verify = verify_installation(staged)
        if not verify["verified"]:
            return {"rolled_back": False, "reason": "Backup failed verification", "missing": verify["missing"]}
        _swap_installation(staged, dest, force=True)
    check = verify_installation(dest)
    return {"rolled_back": True, "restored_from": str(backup), **check}


def detect_platforms(project_root: Optional[Path] = None, home_override: Optional[Path] = None) -> List[str]:
    root = project_root.resolve() if project_root else Path.cwd()
    home = home_override.resolve() if home_override else Path.home()
    found: List[str] = []
    checks = {
        "claude": [root / ".claude", home / ".claude"],
        "cursor": [root / ".cursor", home / ".cursor"],
        "gemini": [root / ".gemini", home / ".gemini"],
        "antigravity": [home / ".gemini" / "config"],
        "copilot": [root / ".github"],
        "windsurf": [root / ".windsurf", home / ".codeium" / "windsurf"],
        "agents": [root / ".agents", home / ".agents"],
    }
    for name, paths in checks.items():
        if any(p.exists() for p in paths):
            found.append(name)
    return found or ["agents"]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="gqg-install", description="GQG Safe Installer")
    sub = parser.add_subparsers(dest="action", required=True)

    for act in ["install", "uninstall", "rollback", "verify"]:
        p = sub.add_parser(act)
        p.add_argument("--platform", default="agents", choices=sorted(PLATFORM_PATHS))
        p.add_argument("--scope", default="project", choices=["project", "user"])
        p.add_argument("--project-root", type=Path, default=None)
        p.add_argument("--custom-dir", type=Path, default=None)
        if act == "install":
            p.add_argument("--from-zip", type=Path, default=None)
            p.add_argument("--sha256", default=None)
            p.add_argument("--force", action="store_true")

    sub.add_parser("detect").add_argument("--project-root", type=Path, default=None)

    args = parser.parse_args(argv)

    if args.action == "detect":
        print(json.dumps({"detected_platforms": detect_platforms(args.project_root)}, indent=2))
        return 0

    if args.action == "install":
        res = install_skill(
            platform=args.platform,
            scope=args.scope,
            project_root=args.project_root,
            custom_dir=args.custom_dir,
            from_zip=args.from_zip,
            expected_sha256=args.sha256,
            force=args.force,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("verified") else 1

    if args.action == "uninstall":
        res = uninstall_skill(
            platform=args.platform,
            scope=args.scope,
            project_root=args.project_root,
            custom_dir=args.custom_dir,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("removed") else 1

    if args.action == "rollback":
        res = rollback_skill(
            platform=args.platform,
            scope=args.scope,
            project_root=args.project_root,
            custom_dir=args.custom_dir,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("rolled_back") else 1

    if args.action == "verify":
        dest = resolve_target_dir(args.platform, args.scope, args.project_root, args.custom_dir)
        res = verify_installation(dest)
        print(json.dumps(res, indent=2))
        return 0 if res.get("verified") else 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
