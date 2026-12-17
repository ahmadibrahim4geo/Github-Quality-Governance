#!/usr/bin/env python3
"""
GitHub Quality Governance (GQG) - Smart Release, Plugin, Package & Executable Engine.

Provides platform-agnostic discovery, version parity, binary integrity, freshness
auditing against latest source edits, deterministic checksums, and authorized
GitHub Release creation/update workflows for:
- Plugins & extensions (Claude, Cursor, Gemini, Kimi, QGIS, VS Code, WebExtension, WordPress, GQG editions)
- Desktop executables & installers (.exe, .msi, .msix, .appx, .dmg, .AppImage, .deb, .rpm, .iss, .nsi, .wxs, .csproj, tauri)
- Packages & distribution archives (.zip, .tar.gz, .whl, .nupkg, .vsix, .tgz, pyproject.toml, package.json, Cargo.toml)
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import gqg_github


IGNORED_DIRS = {
    ".git",
    ".gqg",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "target",
    "obj",
}

SOURCE_EXTS = {
    ".py",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".jsx",
    ".cs",
    ".rs",
    ".go",
    ".c",
    ".cpp",
    ".h",
    ".hpp",
    ".java",
    ".kt",
    ".swift",
    ".php",
    ".rb",
    ".iss",
    ".nsi",
    ".wxs",
    ".csproj",
}

BINARY_ARTIFACT_EXTS = {
    ".exe",
    ".msi",
    ".msix",
    ".appx",
    ".dmg",
    ".appimage",
    ".deb",
    ".rpm",
}

ARCHIVE_ARTIFACT_EXTS = {
    ".zip",
    ".whl",
    ".nupkg",
    ".vsix",
    ".tgz",
}

SEMVER_RE = re.compile(r"\b(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)\b")
FILENAME_VER_RE = re.compile(r"(?:[-_v])(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)(?:\.|[-_]|$)")


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_ignored(rel_parts: Tuple[str, ...]) -> bool:
    return any(part in IGNORED_DIRS for part in rel_parts)


def _extract_version_from_text(path: Path) -> Optional[str]:
    """Extract declared version from manifest, plugin metadata, installer script, or project file."""
    name = path.name.lower()
    suffix = path.suffix.lower()
    text = _read_text(path)

    if suffix == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        if isinstance(data, dict) and isinstance(data.get("version"), str):
            return data["version"].strip()
        return None

    if name == "pyproject.toml" or name == "cargo.toml":
        m = re.search(r'(?m)^\s*version\s*=\s*["\']([^"\']+)["\']', text)
        return m.group(1).strip() if m else None

    if name == "metadata.txt":
        m = re.search(r"(?m)^\s*version\s*=\s*([^\s#]+)", text)
        return m.group(1).strip() if m else None

    if name == "skill.md":
        m = re.search(r'(?m)^\s*version:\s*["\']?([0-9]+\.[0-9]+\.[0-9]+[^"\'\s]*)["\']?', text)
        return m.group(1).strip() if m else None

    if suffix == ".csproj":
        for tag in ("Version", "AssemblyVersion", "FileVersion"):
            m = re.search(rf"<{tag}>\s*([^<\s]+)\s*</{tag}>", text)
            if m:
                return m.group(1).strip()
        return None

    if suffix == ".iss":
        for pat in (
            r'(?mi)#define\s+\w*Version\w*\s+"([^"]+)"',
            r"(?mi)^\s*AppVersion\s*=\s*([^\s;#]+)",
        ):
            m = re.search(pat, text)
            if m:
                val = m.group(1).strip()
                if not val.startswith("{#"):
                    return val
        return None

    if suffix == ".nsi":
        for pat in (
            r'(?mi)!define\s+\w*VERSION\w*\s+"([^"]+)"',
            r'(?mi)VIProductVersion\s+"([^"]+)"',
        ):
            m = re.search(pat, text)
            if m:
                return m.group(1).strip()
        return None

    if suffix == ".wxs":
        m = re.search(r'\bVersion\s*=\s*"([^"]+)"', text)
        return m.group(1).strip() if m else None

    if suffix == ".php" and "Plugin Name:" in text:
        m = re.search(r"(?mi)^\s*\*?\s*Version:\s*([0-9]+\.[0-9]+(?:\.[0-9]+)?[^\s*]*)", text)
        return m.group(1).strip() if m else None

    return None


def _normalize_version(raw: str) -> str:
    cleaned = raw.strip().lstrip("vV")
    parts = cleaned.split(".")
    if len(parts) == 4 and parts[3] == "0" and all(p.isdigit() for p in parts):
        return ".".join(parts[:3])
    return cleaned


def detect_canonical_version(repo_path: Path) -> Tuple[Optional[str], Optional[str]]:
    """Detect the project's canonical latest version and the source file declaring it."""
    repo_path = repo_path.resolve()
    version_file = repo_path / "VERSION"
    if version_file.is_file():
        v = _read_text(version_file).strip()
        if v:
            return _normalize_version(v), "VERSION"

    for rel in ("SKILL.md", "pyproject.toml", "package.json", "Cargo.toml", "metadata.txt"):
        candidate = repo_path / rel
        if candidate.is_file():
            v = _extract_version_from_text(candidate)
            if v:
                return _normalize_version(v), rel

    for csproj in sorted(repo_path.glob("*.csproj")):
        v = _extract_version_from_text(csproj)
        if v:
            return _normalize_version(v), csproj.name

    return None, None


def _verify_binary_integrity(path: Path) -> Tuple[bool, str]:
    """Validate non-empty binary size and file header magic bytes for executables and archives."""
    size = path.stat().st_size
    if size == 0:
        return False, "Artifact file is empty (0 bytes)."
    with path.open("rb") as fh:
        head = fh.read(8)
    ext = path.suffix.lower()
    if ext == ".exe" and not head.startswith(b"MZ"):
        return False, "Invalid Windows executable header (missing PE/DOS 'MZ' signature)."
    if ext == ".msi" and not head.startswith(b"\xd0\xcf\x11\xe0"):
        return False, "Invalid Windows installer header (missing MSI OLE/CFBF signature)."
    if ext in {".zip", ".vsix", ".whl", ".nupkg", ".msix", ".appx"} and not head.startswith(b"PK"):
        return False, f"Invalid ZIP-based package header for '{ext}' (missing 'PK' signature)."
    return True, "Binary header and size verified."


def _extract_filename_version(filename: str) -> Optional[str]:
    stem = filename[:-7] if filename.lower().endswith(".tar.gz") else Path(filename).stem
    m = FILENAME_VER_RE.search(stem)
    return m.group(1) if m else None


def _latest_source_mtime(repo_path: Path) -> Tuple[float, Optional[str]]:
    """Find the most recent modification timestamp among repository source/config files."""
    latest_ts = 0.0
    latest_rel: Optional[str] = None
    for path in repo_path.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(repo_path)
        if _is_ignored(rel.parts) or "tests" in rel.parts or "dist" in rel.parts:
            continue
        if path.suffix.lower() in SOURCE_EXTS or path.name in {"VERSION", "SKILL.md"}:
            mtime = path.stat().st_mtime
            if mtime > latest_ts:
                latest_ts = mtime
                latest_rel = rel.as_posix()
    return latest_ts, latest_rel


def discover_releaseables(repo_path: Path) -> Dict[str, Any]:
    """Discover all releaseable plugins, executables (.exe/installers), packages, and archives."""
    repo_path = repo_path.resolve()
    canonical_version, version_source = detect_canonical_version(repo_path)
    targets: List[Dict[str, Any]] = []
    seen_paths: set[str] = set()

    def _add(category: str, kind: str, rel: str, version: Optional[str] = None, is_artifact: bool = False) -> None:
        if rel in seen_paths:
            return
        seen_paths.add(rel)
        entry: Dict[str, Any] = {
            "category": category,
            "kind": kind,
            "path": rel,
            "version": _normalize_version(version) if version else None,
            "is_artifact": is_artifact,
        }
        if is_artifact:
            fpath = repo_path / rel
            entry["size"] = fpath.stat().st_size
            entry["sha256"] = _sha256_file(fpath)
            entry["mtime"] = fpath.stat().st_mtime
        targets.append(entry)

    # 1. Known Agent/Skill plugin manifests
    plugin_manifests = [
        (".claude-plugin/plugin.json", "claude_plugin"),
        (".claude-plugin/marketplace.json", "claude_marketplace"),
        (".cursor-plugin/plugin.json", "cursor_plugin"),
        ("gemini-extension.json", "gemini_extension"),
        ("adapters/kimi/plugin.json", "kimi_plugin"),
    ]
    for rel, kind in plugin_manifests:
        p = repo_path / rel
        if p.is_file():
            _add("plugin", kind, rel, _extract_version_from_text(p))

    # 2. Standalone editions (e.g. editions/gqg-light/SKILL.md)
    editions_dir = repo_path / "editions"
    if editions_dir.is_dir():
        for skill_md in sorted(editions_dir.glob("*/SKILL.md")):
            rel = skill_md.relative_to(repo_path).as_posix()
            _add("plugin", "skill_edition", rel, _extract_version_from_text(skill_md))

    # 3. Walk repository for general plugins, packages, installer scripts, and compiled binaries/archives
    for path in sorted(repo_path.rglob("*")):
        if not path.is_file():
            continue
        rel_obj = path.relative_to(repo_path)
        if _is_ignored(rel_obj.parts):
            continue
        rel = rel_obj.as_posix()
        name_l = path.name.lower()
        suffix_l = path.suffix.lower()

        if name_l == "metadata.txt":
            v = _extract_version_from_text(path)
            if v:
                _add("plugin", "qgis_plugin", rel, v)
        elif name_l == "manifest.json" and rel_obj.parts[0] != "dist":
            try:
                mdata = json.loads(_read_text(path))
            except json.JSONDecodeError:
                mdata = {}
            if isinstance(mdata, dict) and "manifest_version" in mdata:
                _add("plugin", "web_extension", rel, str(mdata.get("version") or "") or None)
        elif name_l == "tauri.conf.json":
            _add("executable", "tauri_config", rel, _extract_version_from_text(path))
        elif suffix_l in {".iss", ".nsi", ".wxs"}:
            _add("executable", f"installer_script_{suffix_l.lstrip('.')}", rel, _extract_version_from_text(path))
        elif suffix_l == ".csproj":
            txt = _read_text(path)
            cat = "executable" if re.search(r"<OutputType>\s*(?:Win)?Exe\s*</OutputType>", txt, re.IGNORECASE) else "package"
            _add(cat, "dotnet_project", rel, _extract_version_from_text(path))
        elif suffix_l == ".php" and "Plugin Name:" in _read_text(path):
            _add("plugin", "wordpress_plugin", rel, _extract_version_from_text(path))
        elif name_l == "package.json" and len(rel_obj.parts) <= 2:
            try:
                pdata = json.loads(_read_text(path))
            except json.JSONDecodeError:
                pdata = {}
            if isinstance(pdata, dict):
                cat = "plugin" if isinstance(pdata.get("engines"), dict) and "vscode" in pdata["engines"] else "package"
                kind = "vscode_extension" if cat == "plugin" else "npm_package"
                _add(cat, kind, rel, str(pdata.get("version") or "") or None)
        elif name_l in {"pyproject.toml", "cargo.toml"} and len(rel_obj.parts) <= 2:
            _add("package", name_l.replace(".", "_"), rel, _extract_version_from_text(path))
        elif suffix_l in BINARY_ARTIFACT_EXTS:
            _add("executable", suffix_l.lstrip("."), rel, _extract_filename_version(path.name), is_artifact=True)
        elif suffix_l in ARCHIVE_ARTIFACT_EXTS or name_l.endswith(".tar.gz"):
            if rel_obj.parts[0] in {"dist", "release", "releases", "build", "out"} or suffix_l == ".vsix":
                kind = "tar_gz" if name_l.endswith(".tar.gz") else suffix_l.lstrip(".")
                cat = "plugin" if suffix_l == ".vsix" else "archive"
                _add(cat, kind, rel, _extract_filename_version(path.name), is_artifact=True)

    checksum_files = [
        rel
        for rel in ("dist/SHA256SUMS", "SHA256SUMS")
        if (repo_path / rel).is_file()
    ]

    return {
        "canonical_version": canonical_version,
        "version_source": version_source,
        "targets": targets,
        "checksum_files": checksum_files,
        "has_changelog": (repo_path / "CHANGELOG.md").is_file(),
    }


def audit_releaseables(
    repo_path: Path,
    expected_version: Optional[str] = None,
    check_freshness: bool = True,
) -> Dict[str, Any]:
    """Audit all discovered plugins, executables (.exe), installers, and packages against latest version & edits."""
    repo_path = repo_path.resolve()
    discovery = discover_releaseables(repo_path)
    targets = discovery["targets"]
    version = _normalize_version(expected_version) if expected_version else discovery["canonical_version"]

    if not targets:
        return {
            "status": "NOT APPLICABLE",
            "ok": True,
            "canonical_version": version,
            "version_source": discovery["version_source"],
            "targets": [],
            "stale_artifacts": [],
            "checksums": {},
            "errors": [],
            "warnings": [],
        }

    errors: List[str] = []
    warnings: List[str] = []
    stale_artifacts: List[Dict[str, Any]] = []
    checksums: Dict[str, str] = {}

    if not version:
        warnings.append("Releaseable targets found, but no canonical project version could be detected.")

    # 1. Check CHANGELOG entry for latest version when CHANGELOG.md exists
    if version and discovery["has_changelog"]:
        cl_text = _read_text(repo_path / "CHANGELOG.md")
        if f"## [{version}]" not in cl_text:
            errors.append(f"CHANGELOG.md missing section header '## [{version}]'.")

    # 2. Check latest source mtime for freshness comparison
    latest_src_mtime, latest_src_file = _latest_source_mtime(repo_path) if check_freshness else (0.0, None)

    # 3. Validate each target (version parity, binary integrity, nested marketplace plugins, freshness)
    for target in targets:
        rel = target["path"]
        t_ver = target.get("version")
        if version and t_ver and t_ver != version:
            errors.append(f"Version mismatch in {rel} ({target['kind']}): found {t_ver}, expected {version}.")

        # Extra nested version check for Claude marketplace.json
        if target["kind"] == "claude_marketplace" and version:
            try:
                mdata = json.loads(_read_text(repo_path / rel))
                for idx, item in enumerate(mdata.get("plugins") or []):
                    pver = _normalize_version(str(item.get("version", "")))
                    if pver and pver != version:
                        errors.append(f"Version mismatch in {rel} plugins[{idx}]: found {pver}, expected {version}.")
            except json.JSONDecodeError:
                errors.append(f"Invalid JSON in {rel}.")

        if target["is_artifact"]:
            fpath = repo_path / rel
            ok_bin, bin_msg = _verify_binary_integrity(fpath)
            target["integrity_ok"] = ok_bin
            target["integrity_detail"] = bin_msg
            if not ok_bin:
                errors.append(f"Artifact integrity failure in {rel}: {bin_msg}")
            checksums[rel] = target["sha256"]

            if check_freshness and latest_src_mtime > 0 and (latest_src_mtime - target["mtime"]) > 2.0:
                stale_info = {
                    "artifact": rel,
                    "newer_source": latest_src_file,
                }
                stale_artifacts.append(stale_info)
                errors.append(
                    f"Stale release artifact {rel}: source file '{latest_src_file}' was modified after this artifact was built."
                )

    # 4. Verify SHA256SUMS files when present
    for sum_rel in discovery["checksum_files"]:
        sum_path = repo_path / sum_rel
        base_dir = sum_path.parent
        recorded: Dict[str, str] = {}
        for line in _read_text(sum_path).splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            parts = stripped.split()
            if len(parts) < 2 or not re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
                errors.append(f"Malformed checksum line in {sum_rel}: {stripped}")
                continue
            recorded[parts[-1].lstrip("*")] = parts[0].lower()

        if not recorded:
            errors.append(f"Checksum file {sum_rel} contains no valid SHA-256 entries.")
        for fname, expected_sha in recorded.items():
            cand = base_dir / fname
            if not cand.is_file():
                errors.append(f"Checksum file {sum_rel} references missing artifact: {fname}")
            else:
                actual = _sha256_file(cand)
                if actual != expected_sha:
                    errors.append(f"Checksum mismatch in {sum_rel} for {fname}: {actual} != {expected_sha}")

        # Ensure every binary/archive in the same directory is covered by SHA256SUMS
        for target in targets:
            if target["is_artifact"] and (repo_path / target["path"]).parent == base_dir:
                fname = Path(target["path"]).name
                if fname not in recorded:
                    errors.append(f"Release artifact {target['path']} is missing from {sum_rel}.")

    return {
        "status": "PASS" if not errors else "FAIL",
        "ok": len(errors) == 0,
        "canonical_version": version,
        "version_source": discovery["version_source"],
        "targets": targets,
        "stale_artifacts": stale_artifacts,
        "checksums": checksums,
        "errors": errors,
        "warnings": warnings,
    }


def write_checksums(artifact_paths: List[Path], output_path: Path) -> Dict[str, str]:
    """Generate deterministic SHA256SUMS for verified release assets."""
    checksums: Dict[str, str] = {}
    lines: List[str] = []
    for path in sorted(artifact_paths, key=lambda p: p.name):
        digest = _sha256_file(path)
        checksums[path.name] = digest
        lines.append(f"{digest}  {path.name}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8", newline="\n")
    return checksums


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
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def publish_github_release(
    repo_path: Path,
    tag: str,
    *,
    title: Optional[str] = None,
    notes_file: Optional[Path] = None,
    assets: Optional[List[Path]] = None,
    authorized: bool = False,
    execute: bool = False,
    verify_after: bool = True,
    repository: Optional[str] = None,
) -> Dict[str, Any]:
    """Plan, create, or update a GitHub Release with verified assets and G12 post-release check."""
    repo_path = repo_path.resolve()
    version = _normalize_version(tag)
    audit = audit_releaseables(repo_path, expected_version=version)
    if audit["status"] == "FAIL":
        return {
            "status": "FAIL",
            "executed": False,
            "tag": tag,
            "audit": audit,
            "errors": ["Releaseable artifact audit failed; fix errors before publishing."] + audit["errors"],
        }

    resolved_assets: List[Path] = []
    if assets:
        for a in assets:
            p = a if a.is_absolute() else (repo_path / a)
            if not p.is_file():
                return {"status": "FAIL", "executed": False, "tag": tag, "errors": [f"Release asset not found: {a}"]}
            resolved_assets.append(p.resolve())
    else:
        for target in audit["targets"]:
            if target["is_artifact"]:
                resolved_assets.append((repo_path / target["path"]).resolve())
        for sum_rel in ("dist/SHA256SUMS", "SHA256SUMS"):
            sp = repo_path / sum_rel
            if sp.is_file() and sp.resolve() not in resolved_assets:
                resolved_assets.append(sp.resolve())

    asset_digests = {p.name: _sha256_file(p) for p in resolved_assets}
    release_title = title or f"Release {tag}"
    notes_path = notes_file or (repo_path / "CHANGELOG.md" if (repo_path / "CHANGELOG.md").is_file() else None)

    if not authorized:
        return {
            "status": "BLOCKED",
            "executed": False,
            "tag": tag,
            "title": release_title,
            "assets": sorted(asset_digests.keys()),
            "checksums": asset_digests,
            "errors": ["Explicit user release authorization (--authorized) is required."],
        }

    planned_commands = [
        ["gh", "release", "view", tag],
        [
            "gh",
            "release",
            "create",
            tag,
            *[str(p) for p in resolved_assets],
            "--title",
            release_title,
            *(["--notes-file", str(notes_path)] if notes_path else ["--generate-notes"]),
        ],
    ]
    if not execute:
        return {
            "status": "DRY_RUN_READY",
            "executed": False,
            "tag": tag,
            "title": release_title,
            "assets": sorted(asset_digests.keys()),
            "checksums": asset_digests,
            "planned_commands": planned_commands,
            "errors": [],
        }

    gh = shutil.which("gh")
    if not gh:
        return {"status": "BLOCKED", "executed": False, "tag": tag, "errors": ["GitHub CLI ('gh') is required to publish releases."]}

    repo_args = ["--repo", repository] if repository else []
    rc_view, _, _ = _run_cmd([gh, "release", "view", tag, *repo_args], repo_path)
    action = "updated" if rc_view == 0 else "created"

    if rc_view == 0:
        edit_cmd = [gh, "release", "edit", tag, *repo_args, "--title", release_title]
        if notes_path:
            edit_cmd.extend(["--notes-file", str(notes_path)])
        rc_ed, _, err_ed = _run_cmd(edit_cmd, repo_path)
        if rc_ed != 0:
            return {"status": "FAIL", "executed": False, "tag": tag, "errors": [f"gh release edit failed: {err_ed.strip()}"]}
        if resolved_assets:
            up_cmd = [gh, "release", "upload", tag, *repo_args, *[str(p) for p in resolved_assets], "--clobber"]
            rc_up, _, err_up = _run_cmd(up_cmd, repo_path)
            if rc_up != 0:
                return {"status": "FAIL", "executed": False, "tag": tag, "errors": [f"gh release upload failed: {err_up.strip()}"]}
    else:
        create_cmd = [gh, "release", "create", tag, *repo_args, *[str(p) for p in resolved_assets], "--title", release_title]
        if notes_path:
            create_cmd.extend(["--notes-file", str(notes_path)])
        else:
            create_cmd.append("--generate-notes")
        rc_cr, _, err_cr = _run_cmd(create_cmd, repo_path)
        if rc_cr != 0:
            return {"status": "FAIL", "executed": False, "tag": tag, "errors": [f"gh release create failed: {err_cr.strip()}"]}

    post_release: Optional[Dict[str, Any]] = None
    if verify_after and asset_digests:
        slug = repository or gqg_github.parse_github_slug(repo_path)
        if slug:
            post_release = gqg_github.verify_release_downloads(slug, tag, asset_digests)
            if post_release.get("status") != "PASS":
                return {
                    "status": "FAIL",
                    "executed": True,
                    "action": action,
                    "tag": tag,
                    "assets": sorted(asset_digests.keys()),
                    "checksums": asset_digests,
                    "post_release": post_release,
                    "errors": post_release.get("errors", ["Post-release verification failed."]),
                }

    return {
        "status": "PASS",
        "executed": True,
        "action": action,
        "tag": tag,
        "title": release_title,
        "assets": sorted(asset_digests.keys()),
        "checksums": asset_digests,
        "post_release": post_release,
        "errors": [],
    }
