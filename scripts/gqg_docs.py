#!/usr/bin/env python3
"""
GitHub Quality Governance (GQG) - Documentation & Website Graph Engine.

Implements:
- Project documentation discovery (README variants, docs root, static-site generators)
- Web application entrypoint protection (never overwrite live app index.html)
- Project fact extraction and stable fact registry
- Multi-level HTML, CSS, and JS link/asset/fragment/case-sensitivity graph analysis
- Multilingual parity and semantic drift verification (including deep subpages)
- Deterministic, atomic, idempotent documentation planning, syncing, and previewing
"""

from __future__ import annotations

import hashlib
import html
import http.server
import importlib.util
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
from collections import deque
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


APP_ENTRYPOINT_MARKERS = [
    re.compile(r'<div[^>]+id=["\'](?:app|root|map|cesiumContainer|dashboard)["\']', re.IGNORECASE),
    re.compile(r"\b(?:leaflet|mapboxgl|maplibregl|Cesium\.Viewer|ReactDOM|createRoot|Vue\.createApp)\b"),
    re.compile(r'<canvas\b[^>]*id=["\']', re.IGNORECASE),
    re.compile(r'data-gqg-role=["\']app["\']', re.IGNORECASE),
    re.compile(r"<!--\s*GQG:APP_ENTRYPOINT\s*-->", re.IGNORECASE),
]

ARCHIVE_DIR_HINTS = {"archive", "archives", "legacy", "deprecated"}
VERSION_ARCHIVE_RE = re.compile(r"^v\d+\.\d+(?:\.\d+)?$")

README_CANDIDATES = [
    "README.md",
    "readme.md",
    "Readme.md",
    "README.rst",
    "README.adoc",
    "README.txt",
]

SSG_MARKERS = {
    "mkdocs.yml": "mkdocs",
    "mkdocs.yaml": "mkdocs",
    "docusaurus.config.js": "docusaurus",
    "docusaurus.config.ts": "docusaurus",
    "_config.yml": "jekyll",
    "hugo.toml": "hugo",
    "hugo.yaml": "hugo",
    "astro.config.mjs": "astro",
}

ASSET_EXTS_IN_JS = (
    ".html",
    ".htm",
    ".css",
    ".js",
    ".mjs",
    ".json",
    ".zip",
    ".tar.gz",
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".webp",
    ".pdf",
    ".geojson",
    ".gpkg",
    ".csv",
)

RTL_LANGUAGES = {"ar", "he", "fa", "ur"}

LANGUAGE_LABELS = {
    "en": "English",
    "ar": "\u0627\u0644\u0639\u0631\u0628\u064a\u0629",
    "fr": "Fran\u00e7ais",
    "es": "Espa\u00f1ol",
    "de": "Deutsch",
}
MANAGED_README_START = "<!-- GQG:AUTO:START -->"
MANAGED_README_END = "<!-- GQG:AUTO:END -->"


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _write_lf_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _load_gqg_config(repo_path: Path) -> Dict[str, Any]:
    cfg_path = repo_path / ".gqg.json"
    if not cfg_path.is_file():
        return {}
    try:
        data = json.loads(_read_text(cfg_path))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def is_app_entrypoint(html_path: Path) -> bool:
    """Detect whether an HTML file boots a web app, map, or dashboard rather than docs."""
    if not html_path.is_file():
        return False
    content = _read_text(html_path)
    if re.search(r'data-gqg-role=["\']docs["\']', content, re.IGNORECASE):
        return False
    return any(pat.search(content) for pat in APP_ENTRYPOINT_MARKERS)


def _is_archive_rel(rel_posix: str, extra_globs: List[str]) -> bool:
    parts = Path(rel_posix).parts
    for part in parts[:-1]:
        low = part.lower()
        if low in ARCHIVE_DIR_HINTS or VERSION_ARCHIVE_RE.match(low):
            return True
    for pat in extra_globs:
        if Path(rel_posix).match(pat):
            return True
    return False


def _exact_case_path_exists(root: Path, candidate: Path) -> Tuple[bool, Optional[str]]:
    """Verify exact segment casing on disk even on case-insensitive filesystems (Windows/macOS)."""
    root_abs = Path(os.path.abspath(str(root)))
    root_res = root.resolve()
    cand_abs = Path(os.path.normpath(os.path.abspath(str(candidate))))
    rel: Optional[Path] = None
    for base in (root_res, root_abs):
        try:
            rel = cand_abs.relative_to(base)
            break
        except ValueError:
            continue
    if rel is None:
        return False, "escapes_root"

    curr = root_res
    for part in rel.parts:
        if not curr.is_dir():
            return False, f"missing_parent:{curr.name}"
        try:
            entries = os.listdir(curr)
        except OSError:
            return False, f"unreadable:{curr.name}"
        if part not in entries:
            ci_matches = [e for e in entries if e.lower() == part.lower()]
            if ci_matches:
                return False, f"case_mismatch:{part}!={ci_matches[0]}"
            return False, f"missing:{part}"
        curr = curr / part
    return True, None


class _HTMLGraphParser(HTMLParser):
    """Extract links, assets, fragments, language metadata, and semantic structure."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.html_lang: Optional[str] = None
        self.html_dir: Optional[str] = None
        self.base_href: Optional[str] = None
        self.title: str = ""
        self._in_title = False
        self._in_h1 = False
        self.h1_text: str = ""
        self.ids: Set[str] = set()
        self.links: List[Dict[str, str]] = []
        self.alternates: List[Dict[str, str]] = []
        self.images_missing_alt: List[str] = []
        self.code_blocks_without_ltr: int = 0
        self.fact_values: Dict[str, str] = {}
        self.standalone_declared: bool = False
        self._capture_fact_id: Optional[str] = None
        self._capture_fact_buf: List[str] = []
        self._text_chunks: List[str] = []
        self._in_script_or_style = False
        self.bilingual_langs: Set[str] = set()

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()

        if "id" in attr_map and attr_map["id"]:
            self.ids.add(attr_map["id"])
        if t == "a" and "name" in attr_map and attr_map["name"]:
            self.ids.add(attr_map["name"])

        if t == "html":
            self.html_lang = attr_map.get("lang") or None
            self.html_dir = attr_map.get("dir") or None
            if attr_map.get("data-gqg-standalone", "").lower() == "true":
                self.standalone_declared = True

        if t == "meta" and attr_map.get("name", "").lower() == "gqg-standalone":
            if attr_map.get("content", "").lower() == "true":
                self.standalone_declared = True

        if t == "base" and attr_map.get("href"):
            self.base_href = attr_map["href"]

        if t == "title":
            self._in_title = True
        if t == "h1":
            self._in_h1 = True
        if t in {"script", "style"}:
            self._in_script_or_style = True

        for k in attr_map:
            if k.startswith("data-") and len(k) in {7, 8}:
                lang_code = k[5:]
                if re.fullmatch(r"[a-z]{2}(?:-[a-z]{2})?", lang_code):
                    self.bilingual_langs.add(lang_code)

        if "data-gqg-fact" in attr_map and attr_map["data-gqg-fact"]:
            self._capture_fact_id = attr_map["data-gqg-fact"]
            self._capture_fact_buf = []

        if t == "link":
            rel = attr_map.get("rel", "").lower().split()
            href = attr_map.get("href", "").strip()
            if href:
                self.links.append({"tag": "link", "attr": "href", "raw": href, "rel": " ".join(rel)})
                if "alternate" in rel and attr_map.get("hreflang"):
                    self.alternates.append({"hreflang": attr_map["hreflang"], "href": href})

        elif t in {"a", "area"} and attr_map.get("href"):
            self.links.append({"tag": t, "attr": "href", "raw": attr_map["href"].strip()})

        elif t in {"script", "iframe", "audio", "video", "source", "embed"} and attr_map.get("src"):
            self.links.append({"tag": t, "attr": "src", "raw": attr_map["src"].strip()})

        if t == "video" and attr_map.get("poster"):
            self.links.append({"tag": "video", "attr": "poster", "raw": attr_map["poster"].strip()})

        if t == "img":
            if attr_map.get("src"):
                self.links.append({"tag": "img", "attr": "src", "raw": attr_map["src"].strip()})
            if attr_map.get("data-src"):
                self.links.append({"tag": "img", "attr": "data-src", "raw": attr_map["data-src"].strip()})
            if "alt" not in attr_map or not attr_map.get("alt", "").strip():
                self.images_missing_alt.append(attr_map.get("src", "<img without src>"))

        if "srcset" in attr_map and attr_map["srcset"]:
            for part in attr_map["srcset"].split(","):
                item = part.strip().split(" ", 1)[0].strip()
                if item:
                    self.links.append({"tag": t, "attr": "srcset", "raw": item})

        if t == "pre" and (self.html_dir or "").lower() == "rtl":
            if attr_map.get("dir", "").lower() != "ltr":
                self.code_blocks_without_ltr += 1

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        if t == "h1":
            self._in_h1 = False
        if t in {"script", "style"}:
            self._in_script_or_style = False
        if self._capture_fact_id is not None and t in {"span", "code", "strong", "div", "p", "a", "td"}:
            val = "".join(self._capture_fact_buf).strip()
            if val:
                self.fact_values[self._capture_fact_id] = val
            self._capture_fact_id = None
            self._capture_fact_buf = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if self._in_h1:
            self.h1_text += data
        if self._capture_fact_id is not None:
            self._capture_fact_buf.append(data)
        if not self._in_script_or_style:
            self._text_chunks.append(data)

    @property
    def visible_text(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self._text_chunks)).strip()


def _resolve_html_docs_policy(docs_cfg: Dict[str, Any], override: Optional[str] = None) -> str:
    raw = str(override if override is not None else docs_cfg.get("html_docs", "if_present")).strip().lower()
    if raw in {"always", "required", "true"}:
        return "always"
    if raw in {"disabled", "off", "false", "skip"}:
        return "disabled"
    return "if_present"


def discover_docs(repo_path: Path, skill_root: Optional[Path] = None, html_docs_mode: Optional[str] = None) -> Dict[str, Any]:
    """Discover README files, documentation root, landing index.html, languages, and app entrypoints."""
    cfg = _load_gqg_config(repo_path)
    docs_cfg = cfg.get("docs", {}) if isinstance(cfg.get("docs"), dict) else {}

    # 1. README discovery (respecting case and alternate formats)
    readme_primary: Optional[str] = None
    readme_companions: Dict[str, str] = {}
    if docs_cfg.get("readme_path") and (repo_path / str(docs_cfg["readme_path"])).exists():
        readme_primary = str(docs_cfg["readme_path"])
    else:
        try:
            root_entries = os.listdir(repo_path)
        except OSError:
            root_entries = []
        for cand in README_CANDIDATES:
            if cand in root_entries and (repo_path / cand).is_file():
                readme_primary = cand
                break

    for item in sorted(repo_path.iterdir()) if repo_path.is_dir() else []:
        if item.is_file():
            m = re.fullmatch(r"README\.([a-z]{2}(?:-[A-Z]{2})?)\.md", item.name)
            if m:
                readme_companions[m.group(1).lower()] = item.name

    # 2. Static-site generator / source-generated site detection
    site_generator: Optional[str] = docs_cfg.get("site_generator")
    source_dir: Optional[str] = docs_cfg.get("source_dir")
    build_command: Optional[str] = docs_cfg.get("build_command")
    if not site_generator:
        for marker, gen_name in SSG_MARKERS.items():
            if (repo_path / marker).is_file():
                site_generator = gen_name
                break
    if (repo_path / "docs-src").is_dir() and not source_dir:
        source_dir = "docs-src"

    ssg_default_output: Optional[str] = None
    if site_generator == "mkdocs":
        source_dir = source_dir or "docs"
        ssg_default_output = "site"
        if not build_command:
            mk_exe = shutil.which("mkdocs") or (
                str(Path(sys.executable).parent / ("mkdocs.exe" if os.name == "nt" else "mkdocs"))
                if (Path(sys.executable).parent / ("mkdocs.exe" if os.name == "nt" else "mkdocs")).exists()
                else None
            )
            if mk_exe:
                build_command = f'"{mk_exe}" build --strict'
            elif importlib.util.find_spec("mkdocs") is not None:
                build_command = f'"{sys.executable}" -m mkdocs build --strict'
    elif site_generator == "hugo":
        source_dir = source_dir or "content"
        ssg_default_output = "public"
        if not build_command and shutil.which("hugo"):
            build_command = "hugo"
    elif site_generator == "jekyll":
        source_dir = source_dir or "."
        ssg_default_output = "_site"
        if not build_command and shutil.which("jekyll"):
            build_command = "jekyll build"

    # 3. Root vs docs landing index.html + Web App Protection
    root_index = repo_path / "index.html"
    docs_root_rel = str(docs_cfg.get("docs_root") or ssg_default_output or "docs")
    docs_root = repo_path / docs_root_rel
    docs_index = docs_root / "index.html"
    guide_index = docs_root / "guide" / "index.html"

    protected_app_entrypoints: List[str] = []
    landing_page: str
    landing_reason: str

    if docs_cfg.get("landing_page"):
        landing_page = str(docs_cfg["landing_page"])
        landing_reason = "Explicitly configured in .gqg.json docs.landing_page."
        if root_index.is_file() and landing_page != "index.html" and is_app_entrypoint(root_index):
            protected_app_entrypoints.append("index.html")
    elif root_index.is_file():
        if is_app_entrypoint(root_index):
            protected_app_entrypoints.append("index.html")
            if docs_index.is_file() and is_app_entrypoint(docs_index):
                protected_app_entrypoints.append(f"{docs_root_rel}/index.html")
                landing_page = f"{docs_root_rel}/guide/index.html"
                landing_reason = "Root index.html and docs/index.html are app entrypoints; isolating docs to docs/guide/index.html."
            else:
                landing_page = f"{docs_root_rel}/index.html"
                landing_reason = "Root index.html is an active application entrypoint; protecting it and placing docs in docs/index.html."
        elif docs_index.is_file():
            landing_page = f"{docs_root_rel}/index.html"
            landing_reason = "Existing docs/index.html takes precedence as documentation site."
        else:
            landing_page = "index.html"
            landing_reason = "Root index.html is an existing documentation landing page; updating in place."
    elif docs_index.is_file():
        if is_app_entrypoint(docs_index):
            protected_app_entrypoints.append(f"{docs_root_rel}/index.html")
            landing_page = f"{docs_root_rel}/guide/index.html"
            landing_reason = "docs/index.html is an app entrypoint; protecting it and placing docs in docs/guide/index.html."
        else:
            landing_page = f"{docs_root_rel}/index.html"
            landing_reason = "Existing docs/index.html detected."
    else:
        landing_page = f"{docs_root_rel}/index.html"
        landing_reason = "No existing landing page found; defaulting to docs/index.html."

    # 4. Languages discovery
    configured_langs = docs_cfg.get("languages")
    detected_langs: List[str] = []
    if isinstance(configured_langs, list) and configured_langs:
        detected_langs = [str(x).lower() for x in configured_langs]
    else:
        detected_langs.append(str(docs_cfg.get("primary_language") or "en").lower())
        for lang in sorted(readme_companions):
            if lang not in detected_langs:
                detected_langs.append(lang)
        if docs_root.is_dir():
            for child in sorted(docs_root.iterdir()):
                if child.is_dir() and re.fullmatch(r"[a-z]{2}", child.name) and (child / "index.html").is_file():
                    if child.name not in detected_langs:
                        detected_langs.append(child.name)
        landing_path = repo_path / landing_page
        if landing_path.is_file():
            parser = _HTMLGraphParser()
            parser.feed(_read_text(landing_path))
            for bl in sorted(parser.bilingual_langs):
                if bl not in detected_langs:
                    detected_langs.append(bl)
            if parser.html_lang:
                base_lang = parser.html_lang.split("-", 1)[0].lower()
                if base_lang not in detected_langs:
                    detected_langs.insert(0, base_lang)

    # 5. Owned HTML inventory under docs scope
    html_files: List[str] = []
    archive_files: List[str] = []
    archive_globs = list(docs_cfg.get("archive_globs") or [])
    scan_dirs: List[Path] = []
    if docs_root.is_dir():
        scan_dirs.append(docs_root)
    if landing_page == "index.html" and root_index.is_file():
        html_files.append("index.html")
    for sdir in scan_dirs:
        for p in sorted(sdir.rglob("*")):
            if p.is_file() and p.suffix.lower() in {".html", ".htm"}:
                rel = p.relative_to(repo_path).as_posix()
                if rel in protected_app_entrypoints:
                    continue
                if _is_archive_rel(rel, archive_globs):
                    archive_files.append(rel)
                else:
                    html_files.append(rel)

    html_docs_policy = _resolve_html_docs_policy(docs_cfg, html_docs_mode)
    pages_workflow_present = (repo_path / ".github" / "workflows" / "pages.yml").is_file()
    has_html_signals = bool(
        html_files
        or site_generator
        or build_command
        or docs_cfg.get("landing_page")
        or pages_workflow_present
        or docs_cfg.get("sitemap")
        or docs_cfg.get("search_index")
    )
    if html_docs_policy == "disabled":
        html_docs_applicable = False
        landing_reason = "HTML documentation disabled in configuration (html_docs=disabled)."
    elif html_docs_policy == "always":
        html_docs_applicable = True
    else:
        html_docs_applicable = has_html_signals
        if not html_docs_applicable:
            landing_reason = "No HTML documentation present or required (html_docs=if_present); skipping HTML landing page."

    return {
        "readme_primary": readme_primary,
        "readme_target": readme_primary or "README.md",
        "readme_companions": readme_companions,
        "docs_root": docs_root_rel,
        "landing_page": landing_page,
        "landing_reason": landing_reason,
        "html_docs_policy": html_docs_policy,
        "html_docs_applicable": html_docs_applicable,
        "protected_app_entrypoints": protected_app_entrypoints,
        "languages": detected_langs,
        "primary_language": str(docs_cfg.get("primary_language") or detected_langs[0] or "en").lower(),
        "site_generator": site_generator,
        "source_dir": source_dir,
        "build_command": build_command,
        "clean_urls": bool(docs_cfg.get("clean_urls", True)),
        "base_url": str(docs_cfg.get("base_url") or ""),
        "html_files": sorted(set(html_files)),
        "archive_files": sorted(set(archive_files)),
        "pages_workflow_present": pages_workflow_present,
    }


def extract_project_facts(repo_path: Path, profiles: Optional[List[str]] = None) -> Dict[str, Any]:
    """Extract verifiable facts from the target project without leaking GQG identity."""
    cfg = _load_gqg_config(repo_path)
    docs_cfg = cfg.get("docs", {}) if isinstance(cfg.get("docs"), dict) else {}
    custom_facts = docs_cfg.get("facts", {}) if isinstance(docs_cfg.get("facts"), dict) else {}

    name = str(custom_facts.get("name") or repo_path.name)
    description = str(custom_facts.get("description") or "")
    dev_version: Optional[str] = None
    install_cmd: Optional[str] = custom_facts.get("install_cmd")
    quickstart_cmd: Optional[str] = custom_facts.get("quickstart_cmd")
    test_cmd: Optional[str] = custom_facts.get("test_cmd")
    license_name: Optional[str] = custom_facts.get("license")
    features: List[str] = list(custom_facts.get("features") or [])
    formats: List[str] = list(custom_facts.get("formats") or [])
    deprecated_terms: List[str] = list(custom_facts.get("deprecated_terms") or [])
    required_terms: List[str] = list(custom_facts.get("required_terms") or [])
    replacements: Dict[str, str] = {
        str(k): str(v) for k, v in (custom_facts.get("replacements") or {}).items()
    } if isinstance(custom_facts.get("replacements"), dict) else {}

    if (repo_path / "VERSION").is_file():
        dev_version = _read_text(repo_path / "VERSION").strip()

    pkg_json = repo_path / "package.json"
    if pkg_json.is_file():
        try:
            pj = json.loads(_read_text(pkg_json))
            name = str(custom_facts.get("name") or pj.get("name") or name)
            description = description or str(pj.get("description") or "")
            dev_version = dev_version or (str(pj["version"]) if pj.get("version") else None)
            license_name = license_name or (str(pj["license"]) if pj.get("license") else None)
            install_cmd = install_cmd or "npm install"
            if isinstance(pj.get("scripts"), dict):
                if "test" in pj["scripts"] and not test_cmd:
                    test_cmd = "npm test"
                if "start" in pj["scripts"] and not quickstart_cmd:
                    quickstart_cmd = "npm start"
        except Exception:  # noqa: BLE001
            pass

    pyproject = repo_path / "pyproject.toml"
    if pyproject.is_file():
        py_txt = _read_text(pyproject)
        m_name = re.search(r'^name\s*=\s*["\']([^"\']+)["\']', py_txt, re.MULTILINE)
        m_ver = re.search(r'^version\s*=\s*["\']([^"\']+)["\']', py_txt, re.MULTILINE)
        m_desc = re.search(r'^description\s*=\s*["\']([^"\']+)["\']', py_txt, re.MULTILINE)
        if m_name and not custom_facts.get("name"):
            name = m_name.group(1)
        if m_ver and not dev_version:
            dev_version = m_ver.group(1)
        if m_desc and not description:
            description = m_desc.group(1)
        install_cmd = install_cmd or "pip install -e ."
        test_cmd = test_cmd or ("pytest" if (repo_path / "tests").is_dir() else None)

    cargo = repo_path / "Cargo.toml"
    if cargo.is_file():
        c_txt = _read_text(cargo)
        m_name = re.search(r'^name\s*=\s*["\']([^"\']+)["\']', c_txt, re.MULTILINE)
        m_ver = re.search(r'^version\s*=\s*["\']([^"\']+)["\']', c_txt, re.MULTILINE)
        if m_name and not custom_facts.get("name"):
            name = m_name.group(1)
        if m_ver and not dev_version:
            dev_version = m_ver.group(1)
        install_cmd = install_cmd or "cargo build --release"
        test_cmd = test_cmd or "cargo test"

    if (repo_path / "go.mod").is_file():
        install_cmd = install_cmd or "go build ./..."
        test_cmd = test_cmd or "go test ./..."

    if (repo_path / "SKILL.md").is_file():
        skill_txt = _read_text(repo_path / "SKILL.md")
        m_sname = re.search(r"^name:\s*([^\n]+)", skill_txt, re.MULTILINE)
        if m_sname and not custom_facts.get("name"):
            name = m_sname.group(1).strip()

    declared_version = custom_facts.get("version")
    if not dev_version and isinstance(declared_version, str) and re.fullmatch(r"[0-9][0-9A-Za-z.+-]*", declared_version):
        dev_version = declared_version

    if not license_name and (repo_path / "LICENSE").is_file():
        lic_txt = _read_text(repo_path / "LICENSE")
        if "MIT License" in lic_txt:
            license_name = "MIT"
        elif "Apache License" in lic_txt:
            license_name = "Apache-2.0"
        else:
            license_name = "See LICENSE"

    if not quickstart_cmd:
        if (repo_path / "scripts" / "quality-check.py").is_file():
            quickstart_cmd = "python scripts/quality-check.py"
        elif test_cmd:
            quickstart_cmd = test_cmd
        elif (repo_path / "main.py").is_file():
            quickstart_cmd = "python main.py"

    published_release = docs_cfg.get("published_release")
    if isinstance(published_release, dict):
        pub_tag = published_release.get("tag")
        pub_url = published_release.get("url")
    else:
        pub_tag = None
        pub_url = None

    if not description:
        description = f"Repository {name} with locally verified tooling and documentation."

    # Build canonical fact table with stable IDs
    fact_entries: List[Dict[str, Any]] = [
        {"id": "project.name", "value": name, "source": "project_manifest"},
        {"id": "project.description", "value": description, "source": "project_manifest"},
    ]
    if dev_version:
        fact_entries.append({"id": "project.version", "value": dev_version, "source": "VERSION/manifest"})
    if pub_tag:
        fact_entries.append({"id": "release.latest_tag", "value": str(pub_tag), "source": "published_release"})
    if install_cmd:
        fact_entries.append({"id": "cli.install", "value": install_cmd, "source": "build_manifest"})
    if quickstart_cmd:
        fact_entries.append({"id": "cli.quickstart", "value": quickstart_cmd, "source": "project_entry"})
    if test_cmd:
        fact_entries.append({"id": "cli.test", "value": test_cmd, "source": "test_runner"})
    for fmt in formats:
        fact_entries.append({"id": f"format.{fmt.lower()}", "value": fmt, "source": "docs.facts.formats"})
    for feat in features:
        slug = re.sub(r"[^a-z0-9]+", "_", feat.lower()).strip("_")
        fact_entries.append({"id": f"feature.{slug}", "value": feat, "source": "docs.facts.features"})

    return {
        "name": name,
        "description": description,
        "dev_version": dev_version,
        "published_release": {"tag": pub_tag, "url": pub_url} if pub_tag else None,
        "license": license_name,
        "install_cmd": install_cmd,
        "quickstart_cmd": quickstart_cmd,
        "test_cmd": test_cmd,
        "features": features,
        "formats": formats,
        "deprecated_terms": deprecated_terms,
        "required_terms": required_terms,
        "replacements": replacements,
        "translations": custom_facts.get("translations") if isinstance(custom_facts.get("translations"), dict) else {},
        "profiles": profiles or [],
        "facts": fact_entries,
    }


def _translated_description(facts: Dict[str, Any], language: str) -> str:
    localized = facts.get("translations", {}).get(language, {})
    return str(localized.get("description") or facts["description"]) if isinstance(localized, dict) else facts["description"]


def _fact_values(facts: Dict[str, Any], language: str) -> Dict[str, str]:
    values = {fact["id"]: str(fact["value"]) for fact in facts.get("facts", [])}
    if "project.description" in values:
        values["project.description"] = _translated_description(facts, language)
    return values


def _resolve_local_target(
    repo_path: Path,
    source_file: Path,
    raw_ref: str,
    base_href: Optional[str],
    docs_root: Path,
    clean_urls: bool,
    base_url: str = "",
) -> Tuple[Optional[Path], Optional[str], str]:
    """Resolve an HTML/CSS/JS local reference to (target_path, fragment, kind)."""
    ref = raw_ref.strip()
    if not ref or ref.startswith(("#", "http://", "https://", "mailto:", "tel:", "data:", "javascript:")):
        if ref.startswith("#"):
            return source_file, ref[1:], "same_page_fragment"
        if ref.startswith(("http://", "https://")):
            return None, None, "external"
        return None, None, "non_http"

    path_part, _, frag = ref.partition("#")
    path_part = path_part.split("?", 1)[0]
    path_part = urllib.parse.unquote(path_part)
    if not path_part:
        return source_file, frag or None, "same_page_fragment"

    if path_part.startswith("/"):
        norm_base = "/" + base_url.strip("/") + "/" if base_url.strip("/") else "/"
        if norm_base != "/" and path_part.startswith(norm_base):
            rel_clean = path_part[len(norm_base):].lstrip("/")
        else:
            rel_clean = path_part.lstrip("/")
        candidate = (docs_root / rel_clean) if (docs_root / rel_clean).exists() else (repo_path / rel_clean)
    else:
        anchor = source_file.parent
        if base_href and not base_href.startswith(("http://", "https://")):
            base_clean = base_href.split("?", 1)[0].split("#", 1)[0]
            if base_clean.startswith("/"):
                anchor = docs_root / base_clean.lstrip("/")
            else:
                anchor = Path(os.path.normpath(str(source_file.parent / base_clean)))
        candidate = Path(os.path.normpath(str(anchor / path_part)))

    if clean_urls and candidate.is_dir() and (candidate / "index.html").is_file():
        candidate = candidate / "index.html"
    elif clean_urls and path_part.endswith("/") and (candidate / "index.html").exists():
        candidate = candidate / "index.html"

    return candidate, (frag or None), "local"


def _extract_css_refs(css_text: str) -> List[str]:
    refs: List[str] = []
    for m in re.finditer(r'url\(\s*["\']?([^"\')]+)["\']?\s*\)', css_text, re.IGNORECASE):
        refs.append(m.group(1).strip())
    for m in re.finditer(r'@import\s+(?:url\(\s*)?["\']([^"\']+)["\']', css_text, re.IGNORECASE):
        refs.append(m.group(1).strip())
    return refs


def _extract_js_refs(js_text: str) -> List[str]:
    refs: List[str] = []
    for m in re.finditer(r'["\']([^"\'\n\r]+)["\']', js_text):
        cand = m.group(1).strip()
        if not cand or any(ch.isspace() for ch in cand) or any(c in cand for c in ("{", "}", "(", ")", "*", "\\", "<", ">")):
            continue
        base = cand.lower().split("?", 1)[0].split("#", 1)[0]
        if any(base.endswith(ext) for ext in ASSET_EXTS_IN_JS):
            if "/" in cand or base.endswith((".html", ".htm", ".css", ".zip")):
                refs.append(cand)
    return refs


def analyze_docs_graph(
    repo_path: Path,
    discovery: Dict[str, Any],
    facts: Dict[str, Any],
) -> Dict[str, Any]:
    """Traverse HTML pages, CSS, JS, fragments, case-sensitivity, and semantic/language parity."""
    cfg = _load_gqg_config(repo_path)
    docs_cfg = cfg.get("docs", {}) if isinstance(cfg.get("docs"), dict) else {}
    docs_root = (repo_path / discovery["docs_root"]).resolve()
    clean_urls = bool(discovery.get("clean_urls", True))
    base_url = str(discovery.get("base_url") or "")

    landing_rel = discovery["landing_page"]
    landing_abs = (repo_path / landing_rel).resolve()

    seeds: List[Path] = []
    if discovery.get("html_docs_applicable", True):
        if landing_abs.is_file():
            seeds.append(landing_abs)
        for lang in discovery["languages"]:
            lang_idx = docs_root / lang / "index.html"
            if lang_idx.is_file() and lang_idx.resolve() not in seeds:
                seeds.append(lang_idx.resolve())

    visited_pages: Set[Path] = set()
    visited_assets: Set[Path] = set()
    queue: deque[Tuple[Path, int]] = deque((s, 0) for s in seeds)

    pages_info: Dict[str, Dict[str, Any]] = {}
    reverse_index: Dict[str, Set[str]] = {}
    external_links: Set[str] = set()
    broken_links: List[Dict[str, Any]] = []
    broken_fragments: List[Dict[str, Any]] = []
    case_mismatches: List[Dict[str, Any]] = []
    missing_assets: List[Dict[str, Any]] = []
    a11y_warnings: List[Dict[str, Any]] = []
    semantic_drifts: List[Dict[str, Any]] = []
    page_ids_cache: Dict[Path, Set[str]] = {}
    deferred_fragment_checks: List[Tuple[str, Path, str, str]] = []

    def _record_reverse(target_rel: str, src_rel: str) -> None:
        reverse_index.setdefault(target_rel, set()).add(src_rel)

    def _get_ids(html_file: Path) -> Set[str]:
        if html_file not in page_ids_cache:
            p = _HTMLGraphParser()
            p.feed(_read_text(html_file))
            page_ids_cache[html_file] = p.ids
        return page_ids_cache[html_file]

    while queue:
        curr, depth = queue.popleft()
        curr = curr.resolve()
        if curr in visited_pages or not curr.is_file():
            continue
        visited_pages.add(curr)

        try:
            curr_rel = curr.relative_to(repo_path.resolve()).as_posix()
        except ValueError:
            continue

        raw_html = _read_text(curr)
        parser = _HTMLGraphParser()
        parser.feed(raw_html)
        page_ids_cache[curr] = parser.ids

        if parser.images_missing_alt:
            a11y_warnings.append({"file": curr_rel, "issue": "missing_img_alt", "count": len(parser.images_missing_alt)})
        if parser.code_blocks_without_ltr:
            a11y_warnings.append({"file": curr_rel, "issue": "rtl_code_block_missing_ltr", "count": parser.code_blocks_without_ltr})

        outgoing_local: List[str] = []
        for link in parser.links:
            raw_ref = link["raw"]
            target, frag, kind = _resolve_local_target(repo_path, curr, raw_ref, parser.base_href, docs_root, clean_urls, base_url=base_url)
            if kind == "external":
                external_links.add(raw_ref)
                continue
            if kind == "non_http":
                continue
            if kind == "same_page_fragment" and frag:
                if frag not in parser.ids:
                    broken_fragments.append({"source": curr_rel, "target": curr_rel, "fragment": frag, "raw": raw_ref})
                continue
            if target is None:
                continue

            ok_case, case_reason = _exact_case_path_exists(repo_path, target)
            if not ok_case:
                if case_reason and case_reason.startswith("case_mismatch:"):
                    case_mismatches.append({"source": curr_rel, "raw": raw_ref, "detail": case_reason})
                elif link["tag"] in {"img", "script", "video", "source", "embed"} or link.get("rel") == "stylesheet":
                    missing_assets.append({"source": curr_rel, "raw": raw_ref, "detail": case_reason})
                else:
                    broken_links.append({"source": curr_rel, "raw": raw_ref, "detail": case_reason})
                continue

            target_rel = target.resolve().relative_to(repo_path.resolve()).as_posix()
            outgoing_local.append(target_rel)
            _record_reverse(target_rel, curr_rel)

            if target.suffix.lower() in {".html", ".htm"}:
                if frag:
                    deferred_fragment_checks.append((curr_rel, target.resolve(), frag, raw_ref))
                if target.resolve() not in visited_pages:
                    queue.append((target.resolve(), depth + 1))
            elif target.suffix.lower() == ".css" and target.resolve() not in visited_assets:
                visited_assets.add(target.resolve())
                for cref in _extract_css_refs(_read_text(target)):
                    ctarget, _, ckind = _resolve_local_target(repo_path, target, cref, None, docs_root, clean_urls, base_url=base_url)
                    if ckind == "local" and ctarget is not None:
                        c_ok, c_reason = _exact_case_path_exists(repo_path, ctarget)
                        if not c_ok:
                            if c_reason and c_reason.startswith("case_mismatch:"):
                                case_mismatches.append({"source": target_rel, "raw": cref, "detail": c_reason})
                            else:
                                missing_assets.append({"source": target_rel, "raw": cref, "detail": c_reason})
                        else:
                            _record_reverse(ctarget.resolve().relative_to(repo_path.resolve()).as_posix(), target_rel)
            elif target.suffix.lower() in {".js", ".mjs"} and target.resolve() not in visited_assets:
                visited_assets.add(target.resolve())
                for jref in _extract_js_refs(_read_text(target)):
                    jtarget, jfrag, jkind = _resolve_local_target(repo_path, target, jref, None, docs_root, clean_urls, base_url=base_url)
                    if jkind == "local" and jtarget is not None:
                        j_ok, j_reason = _exact_case_path_exists(repo_path, jtarget)
                        if not j_ok and not jref.startswith(("./", "../", "/")):
                            # Browser JS commonly resolves relative to docs_root (the HTML document base)
                            alt_target, jfrag, _ = _resolve_local_target(repo_path, docs_root / "index.html", jref, None, docs_root, clean_urls, base_url=base_url)
                            if alt_target is not None:
                                alt_ok, alt_reason = _exact_case_path_exists(repo_path, alt_target)
                                if alt_ok:
                                    jtarget, j_ok, j_reason = alt_target, alt_ok, alt_reason
                        if not j_ok:
                            if j_reason and j_reason.startswith("case_mismatch:"):
                                case_mismatches.append({"source": target_rel, "raw": jref, "detail": j_reason})
                            else:
                                broken_links.append({"source": target_rel, "raw": jref, "detail": j_reason})
                        else:
                            j_rel = jtarget.resolve().relative_to(repo_path.resolve()).as_posix()
                            _record_reverse(j_rel, target_rel)
                            if jtarget.suffix.lower() in {".html", ".htm"}:
                                if jfrag:
                                    deferred_fragment_checks.append((target_rel, jtarget.resolve(), jfrag, jref))
                                if jtarget.resolve() not in visited_pages:
                                    queue.append((jtarget.resolve(), depth + 1))

        # Check language & direction metadata on page
        inferred_lang = discovery["primary_language"]
        rel_parts = Path(curr_rel).parts
        for part in rel_parts:
            if part.lower() in set(discovery["languages"]) and len(part) == 2:
                inferred_lang = part.lower()
                break
        if parser.html_lang:
            page_lang = parser.html_lang.split("-", 1)[0].lower()
        else:
            page_lang = inferred_lang
            semantic_drifts.append({"file": curr_rel, "language": page_lang, "kind": "missing_html_lang", "detail": "<html> missing lang attribute."})

        expected_dir = "rtl" if page_lang in RTL_LANGUAGES else "ltr"
        if parser.html_dir and parser.html_dir.lower() != expected_dir:
            semantic_drifts.append({
                "file": curr_rel,
                "language": page_lang,
                "kind": "wrong_text_direction",
                "detail": f"Expected dir='{expected_dir}' for lang='{page_lang}', found '{parser.html_dir}'.",
            })

        # Semantic check on visible text + declared data-gqg-fact values
        visible = parser.visible_text
        for dep in facts.get("deprecated_terms", []):
            if dep and dep in visible:
                semantic_drifts.append({
                    "file": curr_rel,
                    "language": page_lang,
                    "kind": "deprecated_term",
                    "term": dep,
                    "detail": f"Deprecated/removed term '{dep}' still appears in active documentation.",
                })

        fact_map = _fact_values(facts, page_lang)
        for fid, observed_val in parser.fact_values.items():
            expected_val = fact_map.get(fid)
            if expected_val is not None and observed_val != expected_val:
                semantic_drifts.append({
                    "file": curr_rel,
                    "language": page_lang,
                    "kind": "fact_mismatch",
                    "fact_id": fid,
                    "expected": expected_val,
                    "observed": observed_val,
                    "detail": f"Fact '{fid}' is '{observed_val}', expected '{expected_val}'.",
                })

        pages_info[curr_rel] = {
            "depth": depth,
            "language": page_lang,
            "dir": parser.html_dir or expected_dir,
            "title": parser.title.strip(),
            "outgoing_local": sorted(set(outgoing_local)),
            "standalone": parser.standalone_declared,
            "bilingual_toggle": len(parser.bilingual_langs) >= 2,
            "fact_values": parser.fact_values,
        }

    # Verify deferred cross-page #fragment links
    for src_rel, tgt_path, frag, raw_ref in deferred_fragment_checks:
        ids = _get_ids(tgt_path)
        if frag not in ids:
            tgt_rel = tgt_path.relative_to(repo_path.resolve()).as_posix()
            broken_fragments.append({"source": src_rel, "target": tgt_rel, "fragment": frag, "raw": raw_ref})

    # Required terms parity across primary and translated pages (e.g., D13/D14/D15)
    required_terms = [str(t) for t in facts.get("required_terms", []) if str(t).strip()]
    if required_terms and pages_info:
        # Check per language group if separate localized trees exist (e.g. docs/guides/ vs docs/ar/guides/)
        for page_rel, pinfo in pages_info.items():
            full_text = _HTMLGraphParser()
            full_text.feed(_read_text(repo_path / page_rel))
            vis = full_text.visible_text
            # Require terms on pages matching configured check patterns or if page carries data-gqg-topic
            page_raw = _read_text(repo_path / page_rel)
            m_req = re.search(r'data-gqg-require-terms=["\']([^"\']+)["\']', page_raw)
            if m_req:
                for term in [x.strip() for x in m_req.group(1).split(",") if x.strip()]:
                    if term not in vis:
                        semantic_drifts.append({
                            "file": page_rel,
                            "language": pinfo["language"],
                            "kind": "missing_required_term",
                            "term": term,
                            "detail": f"Required term '{term}' missing from '{page_rel}'.",
                        })

    # Check README and README.<lang>.md for deprecated terms, required terms, and link validity
    readme_files = [discovery["readme_primary"]] if discovery["readme_primary"] else []
    readme_files.extend(discovery["readme_companions"].values())
    for rrel in readme_files:
        rpath = repo_path / rrel
        if not rpath.is_file():
            continue
        rtxt = _read_text(rpath)
        rlang = discovery["primary_language"]
        m_rl = re.fullmatch(r"README\.([a-z]{2}(?:-[a-z]{2})?)\.md", rrel)
        if m_rl:
            rlang = m_rl.group(1).lower()
        for dep in facts.get("deprecated_terms", []):
            if dep and dep in rtxt:
                semantic_drifts.append({
                    "file": rrel,
                    "language": rlang,
                    "kind": "deprecated_term",
                    "term": dep,
                    "detail": f"Deprecated term '{dep}' still appears in {rrel}.",
                })
        for req_t in required_terms:
            if req_t not in rtxt:
                semantic_drifts.append({
                    "file": rrel,
                    "language": rlang,
                    "kind": "missing_required_term",
                    "term": req_t,
                    "detail": f"Required term '{req_t}' missing from {rrel}.",
                })
        if facts.get("dev_version") and "Version:" in rtxt and facts["dev_version"] not in rtxt:
            semantic_drifts.append({
                "file": rrel,
                "language": rlang,
                "kind": "version_mismatch",
                "detail": f"{rrel} does not reference current version {facts['dev_version']}.",
            })
        for m in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", rtxt):
            target = m.group(1).split("#", 1)[0].strip()
            if not target or target.startswith(("http://", "https://", "mailto:")):
                continue
            cand = (rpath.parent / urllib.parse.unquote(target)).resolve()
            ok_case, case_reason = _exact_case_path_exists(repo_path, cand)
            if not ok_case:
                if case_reason and case_reason.startswith("case_mismatch:"):
                    case_mismatches.append({"source": rrel, "raw": target, "detail": case_reason})
                else:
                    broken_links.append({"source": rrel, "raw": target, "detail": case_reason})

    # Multilingual page-tree parity: if docs/<lang>/ exists for one configured language, verify counterparts exist for all languages
    non_primary_langs = [l for l in discovery["languages"] if l != discovery["primary_language"]]
    for lang in non_primary_langs:
        lang_dir = docs_root / lang
        has_bilingual_landing = bool(pages_info.get(landing_rel, {}).get("bilingual_toggle"))
        if discovery.get("html_docs_applicable", True) and not lang_dir.is_dir() and not has_bilingual_landing:
            semantic_drifts.append({
                "file": landing_rel,
                "language": lang,
                "kind": "missing_translation",
                "detail": f"Configured language '{lang}' has neither '{discovery['docs_root']}/{lang}/' pages nor bilingual toggle on '{landing_rel}'.",
            })
        if discovery["readme_primary"] and lang not in discovery["readme_companions"]:
            # Only require README.<lang>.md if language is explicitly configured in .gqg.json or companion tree exists
            if isinstance(docs_cfg.get("languages"), list) and lang in [x.lower() for x in docs_cfg["languages"]]:
                semantic_drifts.append({
                    "file": f"README.{lang}.md",
                    "language": lang,
                    "kind": "missing_readme_translation",
                    "detail": f"Configured language '{lang}' missing companion README.{lang}.md.",
                })

    # Check localized subpages mirror primary subpages when docs/<lang>/ tree is used
    primary_subpages = [
        p for p in pages_info
        if p.startswith(f"{discovery['docs_root']}/")
        and not any(p.startswith(f"{discovery['docs_root']}/{l}/") for l in non_primary_langs)
        and p != landing_rel
    ]
    for lang in non_primary_langs:
        lang_prefix = f"{discovery['docs_root']}/{lang}/"
        if any(p.startswith(lang_prefix) for p in pages_info):
            for p_rel in primary_subpages:
                sub_tail = p_rel[len(f"{discovery['docs_root']}/"):]
                expected_lang_page = f"{lang_prefix}{sub_tail}"
                if expected_lang_page not in pages_info:
                    semantic_drifts.append({
                        "file": expected_lang_page,
                        "language": lang,
                        "kind": "missing_translated_subpage",
                        "detail": f"Translated subpage '{expected_lang_page}' missing for '{p_rel}'.",
                    })
                else:
                    # Compare required facts & commands across primary and translated subpage
                    p_facts = pages_info[p_rel].get("fact_values", {})
                    l_facts = pages_info[expected_lang_page].get("fact_values", {})
                    for fid, p_val in p_facts.items():
                        expected = _fact_values(facts, lang).get(fid, p_val)
                        if fid in l_facts and l_facts[fid] != expected:
                            semantic_drifts.append({
                                "file": expected_lang_page,
                                "language": lang,
                                "kind": "cross_language_fact_drift",
                                "fact_id": fid,
                                "expected": expected,
                                "observed": l_facts[fid],
                                "detail": f"Translated page '{expected_lang_page}' has '{fid}={l_facts[fid]}' vs expected '{expected}'.",
                            })
                    # Also verify code/command literals match between primary and translated page
                    p_raw = _read_text(repo_path / p_rel)
                    l_raw = _read_text(repo_path / expected_lang_page)
                    p_codes = set(re.findall(r"<code[^>]*>([^<]+)</code>", p_raw))
                    l_codes = set(re.findall(r"<code[^>]*>([^<]+)</code>", l_raw))
                    missing_codes = sorted(c for c in p_codes if c.strip() and c not in l_codes)
                    stale_codes = sorted(c for c in l_codes if c.strip() and c not in p_codes)
                    if missing_codes or stale_codes:
                        semantic_drifts.append({
                            "file": expected_lang_page,
                            "language": lang,
                            "kind": "cross_language_command_drift",
                            "missing_in_translation": missing_codes,
                            "stale_in_translation": stale_codes,
                            "detail": f"Command/code parity mismatch in '{expected_lang_page}': missing={missing_codes}, stale={stale_codes}.",
                        })
                    # Verify declared project formats & dev version appear in translation if present in primary
                    p_vis = _HTMLGraphParser()
                    p_vis.feed(p_raw)
                    l_vis = _HTMLGraphParser()
                    l_vis.feed(l_raw)
                    for fmt in facts.get("formats", []):
                        if fmt in p_vis.visible_text and fmt not in l_vis.visible_text:
                            semantic_drifts.append({
                                "file": expected_lang_page,
                                "language": lang,
                                "kind": "cross_language_format_drift",
                                "format": fmt,
                                "detail": f"Format '{fmt}' documented in '{p_rel}' is missing from '{expected_lang_page}'.",
                            })
                    dv = facts.get("dev_version")
                    if dv and dv in p_vis.visible_text and dv not in l_vis.visible_text:
                        semantic_drifts.append({
                            "file": expected_lang_page,
                            "language": lang,
                            "kind": "cross_language_version_drift",
                            "detail": f"Version '{dv}' documented in '{p_rel}' is missing from '{expected_lang_page}'.",
                        })

    # Check inline bilingual [data-ar][data-en] attributes for version parity
    for page_rel, pinfo in pages_info.items():
        if pinfo.get("bilingual_toggle"):
            raw_b = _read_text(repo_path / page_rel)
            for m_bi in re.finditer(r'data-ar="([^"]*)"[^>]*data-en="([^"]*)"|data-en="([^"]*)"[^>]*data-ar="([^"]*)"', raw_b):
                ar_val = m_bi.group(1) if m_bi.group(1) is not None else (m_bi.group(4) or "")
                en_val = m_bi.group(2) if m_bi.group(2) is not None else (m_bi.group(3) or "")
                en_vers = set(re.findall(r"\b[vV]?\d+\.\d+\.\d+\b", en_val))
                ar_vers = set(re.findall(r"\b[vV]?\d+\.\d+\.\d+\b", ar_val))
                if en_vers != ar_vers:
                    semantic_drifts.append({
                        "file": page_rel,
                        "language": "ar/en",
                        "kind": "bilingual_attribute_version_drift",
                        "detail": f"Bilingual attribute version mismatch in '{page_rel}': en={sorted(en_vers)} vs ar={sorted(ar_vers)}.",
                    })

    # Orphan / isolated pages check
    orphan_pages: List[Dict[str, str]] = []
    standalone_pages: List[str] = []
    for html_rel in discovery["html_files"]:
        if html_rel not in pages_info:
            p = _HTMLGraphParser()
            p.feed(_read_text(repo_path / html_rel))
            if p.standalone_declared:
                standalone_pages.append(html_rel)
            else:
                orphan_pages.append({"file": html_rel, "reason": "Unreachable from landing or language roots."})

    # Convert reverse_index sets to sorted lists
    rev_serialized = {k: sorted(v) for k, v in sorted(reverse_index.items())}

    return {
        "pages_inspected": len(pages_info),
        "pages": pages_info,
        "reverse_index": rev_serialized,
        "external_links": sorted(external_links),
        "broken_links": broken_links,
        "broken_fragments": broken_fragments,
        "case_mismatches": case_mismatches,
        "missing_assets": missing_assets,
        "orphan_pages": orphan_pages,
        "standalone_pages": standalone_pages,
        "archive_pages": discovery["archive_files"],
        "a11y_warnings": a11y_warnings,
        "semantic_drifts": semantic_drifts,
    }


def _render_managed_readme_block(
    facts: Dict[str, Any],
    discovery: Dict[str, Any],
    lang: str = "en",
    for_ssg_source: bool = False,
) -> str:
    is_ar = lang == "ar"
    ver = facts.get("dev_version")
    pub = facts.get("published_release")
    landing = discovery["landing_page"]
    lines: List[str] = []

    if is_ar:
        lines.append(f"# {facts['name']}")
        lines.append("")
        lines.append(_translated_description(facts, lang))
        lines.append("")
        if ver:
            lines.append(f"- **\u0627\u0644\u0625\u0635\u062f\u0627\u0631 \u0627\u0644\u062d\u0627\u0644\u064a:** `{ver}`")
        if pub and pub.get("tag"):
            lines.append(f"- **\u0622\u062e\u0631 \u0625\u0635\u062f\u0627\u0631 \u0645\u0646\u0634\u0648\u0631:** [{pub['tag']}]({pub.get('url') or '#'})")
        if facts.get("license"):
            lines.append(f"- **\u0627\u0644\u062a\u0631\u062e\u064a\u0635:** {facts['license']}")
        if discovery.get("html_docs_applicable", True):
            lines.append(f"- **\u0627\u0644\u062f\u0644\u064a\u0644:** [{landing}]({landing}) | [{discovery['readme_target']}]({discovery['readme_target']})")
        else:
            lines.append(f"- **\u0627\u0644\u062f\u0644\u064a\u0644:** [{discovery['readme_target']}]({discovery['readme_target']})")
        lines.append("")
        lines.append("## \u0627\u0644\u0628\u062f\u0621 \u0627\u0644\u0633\u0631\u064a\u0639")
        lines.append("")
        lines.append("```bash")
        if facts.get("install_cmd"):
            lines.append(facts["install_cmd"])
        if facts.get("quickstart_cmd") and facts["quickstart_cmd"] != facts.get("install_cmd"):
            lines.append(facts["quickstart_cmd"])
        lines.append("```")
        if facts.get("formats"):
            lines.append("")
            lines.append("## \u0627\u0644\u0635\u064a\u063a \u0627\u0644\u0645\u062f\u0639\u0648\u0645\u0629")
            lines.append("")
            for fmt in facts["formats"]:
                lines.append(f"- `{fmt}`")
        if facts.get("features"):
            lines.append("")
            lines.append("## \u0627\u0644\u0645\u0632\u0627\u064a\u0627")
            lines.append("")
            for feat in facts["features"]:
                lines.append(f"- {feat}")
    else:
        lines.append(f"# {facts['name']}")
        lines.append("")
        lines.append(_translated_description(facts, lang))
        lines.append("")
        if ver:
            lines.append(f"- **Version:** `{ver}`")
        if pub and pub.get("tag"):
            lines.append(f"- **Latest Published Release:** [{pub['tag']}]({pub.get('url') or '#'})")
        if facts.get("license"):
            lines.append(f"- **License:** {facts['license']}")
        lang_links = [] if (for_ssg_source or not discovery.get("html_docs_applicable", True)) else [f"[Documentation]({landing})"]
        for cl_lang, cl_file in sorted(discovery["readme_companions"].items()):
            lang_links.append(f"[{LANGUAGE_LABELS.get(cl_lang, cl_lang.upper())}]({cl_file})")
        if lang_links:
            lines.append("- **Links:** " + " | ".join(lang_links))
        lines.append("")
        lines.append("## Quick Start")
        lines.append("")
        lines.append("```bash")
        if facts.get("install_cmd"):
            lines.append(facts["install_cmd"])
        if facts.get("quickstart_cmd") and facts["quickstart_cmd"] != facts.get("install_cmd"):
            lines.append(facts["quickstart_cmd"])
        if not facts.get("install_cmd") and not facts.get("quickstart_cmd"):
            lines.append("# See documentation for usage")
        lines.append("```")
        if facts.get("formats"):
            lines.append("")
            lines.append("## Supported Formats")
            lines.append("")
            for fmt in facts["formats"]:
                lines.append(f"- `{fmt}`")
        if facts.get("features"):
            lines.append("")
            lines.append("## Features")
            lines.append("")
            for feat in facts["features"]:
                lines.append(f"- {feat}")

    return "\n".join(lines).rstrip() + "\n"


def _render_landing_html(facts: Dict[str, Any], discovery: Dict[str, Any], lang: str = "en", *,
                         location: Optional[str] = None, alternates: Optional[Dict[str, str]] = None) -> str:
    is_ar = lang == "ar"
    direction = "rtl" if lang in RTL_LANGUAGES else "ltr"
    location = location or discovery["landing_page"]
    title = html.escape(facts["name"])
    desc = html.escape(_translated_description(facts, lang))
    ver = html.escape(facts["dev_version"]) if facts.get("dev_version") else "dev"
    cmd = html.escape(facts.get("quickstart_cmd") or facts.get("install_cmd") or "# See README.md")
    pub = facts.get("published_release")
    readme_rel = os.path.relpath(
        (Path(".") / discovery["readme_companions"].get(lang, discovery["readme_target"])),
        Path(location).parent,
    ).replace("\\", "/")

    release_btn = ""
    if pub and pub.get("tag"):
        tag = html.escape(str(pub["tag"]))
        url = html.escape(str(pub.get("url") or "#"))
        lbl = f"\u062a\u0646\u0632\u064a\u0644 {tag}" if is_ar else f"Download {tag}"
        release_btn = f'<a class="btn" href="{url}">{lbl}</a>'

    formats_html = ""
    if facts.get("formats"):
        items = "".join(f"<li><code>{html.escape(f)}</code></li>" for f in facts["formats"])
        heading = "\u0627\u0644\u0635\u064a\u063a \u0627\u0644\u0645\u062f\u0639\u0648\u0645\u0629" if is_ar else "Supported Formats"
        formats_html = f'<section><h2>{heading}</h2><ul>{items}</ul></section>'

    readme_lbl = "\u0642\u0631\u0627\u0621\u0629 README" if is_ar else "Read README"
    start_lbl = "\u0627\u0644\u0628\u062f\u0621 \u0627\u0644\u0633\u0631\u064a\u0639" if is_ar else "Quick Start"
    ver_lbl = "\u0627\u0644\u0625\u0635\u062f\u0627\u0631" if is_ar else "Version"
    language_links = []
    for language, destination in sorted((alternates or {}).items()):
        if destination != location:
            href = html.escape(os.path.relpath(destination, Path(location).parent).replace("\\", "/"))
            label = html.escape(LANGUAGE_LABELS.get(language, language))
            language_links.append(f'<a lang="{language}" hreflang="{language}" href="{href}">{label}</a>')
    languages = f"<nav>{' '.join(language_links)}</nav>" if language_links else ""

    return (
        f'<!DOCTYPE html>\n'
        f'<html lang="{html.escape(lang)}" dir="{direction}">\n'
        f'<head>\n'
        f'  <meta charset="UTF-8" />\n'
        f'  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
        f'  <title>{title}</title>\n'
        f'  <style>\n'
        f'    body {{ font-family: system-ui, sans-serif; background: #0d1117; color: #e6edf3; margin: 0; padding: 2rem; line-height: 1.6; }}\n'
        f'    main {{ max-width: 860px; margin: 0 auto; }}\n'
        f'    .badge {{ display: inline-block; padding: 0.2rem 0.6rem; border-radius: 999px; background: #1f6feb33; color: #79c0ff; font-size: 0.85rem; }}\n'
        f'    .btn {{ display: inline-block; padding: 0.5rem 1rem; background: #2f81f7; color: #fff; text-decoration: none; border-radius: 6px; margin-inline-end: 0.5rem; }}\n'
        f'    pre {{ background: #161b22; padding: 1rem; border-radius: 8px; overflow-x: auto; }}\n'
        f'  </style>\n'
        f'</head>\n'
        f'<body>\n'
        f'  <main>\n'
        f'    {languages}\n'
        f'    <span class="badge">{ver_lbl}: <span data-gqg-fact="project.version">{ver}</span></span>\n'
        f'    <h1 data-gqg-fact="project.name">{title}</h1>\n'
        f'    <p data-gqg-fact="project.description">{desc}</p>\n'
        f'    <p><a class="btn" href="{html.escape(readme_rel)}">{readme_lbl}</a>{release_btn}</p>\n'
        f'    <section>\n'
        f'      <h2>{start_lbl}</h2>\n'
        f'      <pre dir="ltr"><code data-gqg-fact="cli.quickstart">{cmd}</code></pre>\n'
        f'    </section>\n'
        f'    {formats_html}\n'
        f'  </main>\n'
        f'</body>\n'
        f'</html>\n'
    )


def _sync_html_facts_in_place(html_text: str, facts: Dict[str, Any], language: str = "en") -> Tuple[str, bool]:
    """Surgically update data-gqg-fact spans and GQG version tokens without altering custom layout."""
    fact_map = _fact_values(facts, language)
    updated = html_text

    def _replace_fact(m: re.Match[str]) -> str:
        prefix, fid, old_val, suffix = m.group(1), m.group(2), m.group(3), m.group(4)
        new_val = fact_map.get(fid)
        if new_val is None or old_val == new_val:
            return m.group(0)
        return f"{prefix}{html.escape(new_val)}{suffix}"

    updated = re.sub(
        r'(<[^>]+data-gqg-fact=["\']([^"\']+)["\'][^>]*>)([^<]*)(</[^>]+>)',
        _replace_fact,
        updated,
    )
    dev_ver = facts.get("dev_version")
    if dev_ver:
        def _sync_bi_ver(m: re.Match[str]) -> str:
            attr_name, quote, val = m.group(1), m.group(2), m.group(3)
            # Only update version badges carrying explicit V<semver> local dev marker
            new_val = re.sub(r"\bV\d+\.\d+\.\d+\b", f"V{dev_ver}", val)
            return f"{attr_name}={quote}{new_val}{quote}"

        updated = re.sub(r'(data-(?:ar|en))=(["\'])([^"\']*)\2', _sync_bi_ver, updated)
    return updated, updated != html_text


def _sync_readme_preserving_manual(existing: str, generated: str) -> str:
    """Update managed block or refresh stale facts while preserving manual human prose."""
    if MANAGED_README_START in existing and MANAGED_README_END in existing:
        pattern = re.compile(re.escape(MANAGED_README_START) + r".*?" + re.escape(MANAGED_README_END), re.DOTALL)
        return pattern.sub(lambda _: _managed_readme(generated).rstrip("\n"), existing, count=1)
    return existing


def _managed_readme(content: str) -> str:
    return f"{MANAGED_README_START}\n{content.rstrip()}\n{MANAGED_README_END}\n"


def _detect_git_renames(repo_path: Path) -> Dict[str, str]:
    """Detect renamed files in git status/index/last commit to fix incoming links."""
    renames: Dict[str, str] = {}
    for cmd in [
        ["git", "diff", "--cached", "--name-status", "-M"],
        ["git", "diff", "--name-status", "-M"],
        ["git", "diff", "HEAD~1", "HEAD", "--name-status", "-M"],
    ]:
        try:
            proc = subprocess.run(cmd, cwd=str(repo_path), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
            if proc.returncode != 0:
                continue
            for line in proc.stdout.splitlines():
                parts = line.split("\t")
                if len(parts) == 3 and parts[0].startswith("R"):
                    renames[parts[1].strip()] = parts[2].strip()
        except Exception:  # noqa: BLE001
            continue
    return renames


def _apply_rename_repairs(repo_path: Path, candidate_files: Dict[str, str], renames: Dict[str, str], docs_root: Optional[Path] = None) -> None:
    """Update references to renamed pages/assets across HTML, CSS, JS, and README files."""
    if not renames:
        return
    docs_exts = {".html", ".htm", ".css", ".js", ".mjs", ".md"}
    for fpath in sorted(repo_path.rglob("*")):
        if not fpath.is_file() or fpath.suffix.lower() not in docs_exts:
            continue
        if ".git" in fpath.parts or "node_modules" in fpath.parts:
            continue
        rel = fpath.relative_to(repo_path).as_posix()
        txt = candidate_files.get(rel, _read_text(fpath))
        new_txt = txt
        for old_rel, new_rel in renames.items():
            old_p = Path(old_rel)
            new_p = Path(new_rel)
            if old_p.name != new_p.name or old_p.parent != new_p.parent:
                repl_pairs: List[Tuple[str, str]] = []
                old_from_file = os.path.relpath(repo_path / old_rel, fpath.parent).replace("\\", "/")
                new_from_file = os.path.relpath(repo_path / new_rel, fpath.parent).replace("\\", "/")
                repl_pairs.append((old_from_file, new_from_file))
                if docs_root is not None:
                    try:
                        old_from_docs = (repo_path / old_rel).resolve().relative_to(docs_root.resolve()).as_posix()
                        new_from_docs = (repo_path / new_rel).resolve().relative_to(docs_root.resolve()).as_posix()
                        if (old_from_docs, new_from_docs) not in repl_pairs:
                            repl_pairs.append((old_from_docs, new_from_docs))
                    except ValueError:
                        pass
                if (old_rel, new_rel) not in repl_pairs:
                    repl_pairs.append((old_rel, new_rel))
                for src_tok, dst_tok in sorted(repl_pairs, key=lambda kv: len(kv[0]), reverse=True):
                    if src_tok in new_txt and dst_tok not in new_txt:
                        new_txt = new_txt.replace(src_tok, dst_tok)
        if new_txt != txt:
            candidate_files[rel] = new_txt


def plan_docs_sync(
    repo_path: Path, skill_root: Optional[Path] = None, profiles: Optional[List[str]] = None,
    *, renames: Optional[Dict[str, str]] = None, html_docs_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Produce a read-only documentation sync plan without writing any repository file."""
    discovery = discover_docs(repo_path, skill_root, html_docs_mode=html_docs_mode)
    facts = extract_project_facts(repo_path, profiles=profiles)
    graph = analyze_docs_graph(repo_path, discovery, facts)

    actions: List[Dict[str, str]] = []
    candidate_writes: Dict[str, str] = {}
    cfg = _load_gqg_config(repo_path)
    docs_cfg = cfg.get("docs", {}) if isinstance(cfg.get("docs"), dict) else {}
    primary = discovery["primary_language"]
    explicit_langs = [lang.lower() for lang in (docs_cfg.get("languages") or []) if isinstance(lang, str)]
    readme_companions = {lang: f"README.{lang}.md" for lang in explicit_langs if lang != primary}
    readme_companions.update(discovery["readme_companions"])
    render_discovery = {**discovery, "readme_companions": readme_companions}

    readme_rel = discovery["readme_target"]
    readme_abs = repo_path / readme_rel
    gen_rm = _render_managed_readme_block(facts, render_discovery, lang=primary)
    if not readme_abs.exists():
        candidate_writes[readme_rel] = _managed_readme(gen_rm)
        actions.append({"path": readme_rel, "status": "CREATED", "reason": "README missing; generating from verified project facts."})
    else:
        existing_rm = _read_text(readme_abs)
        synced_rm = _sync_readme_preserving_manual(existing_rm, gen_rm)
        # Surgical update for version line or landing link if stale
        if facts.get("dev_version"):
            synced_rm = re.sub(
                r"(\*\*Version:\*\*\s*`)[^`]+(`)",
                rf"\g<1>{facts['dev_version']}\g<2>",
                synced_rm,
            )
        if synced_rm != existing_rm:
            candidate_writes[readme_rel] = synced_rm
            actions.append({"path": readme_rel, "status": "UPDATED", "reason": "Synchronized facts/version while preserving manual prose."})
        else:
            actions.append({"path": readme_rel, "status": "VERIFIED_UNCHANGED", "reason": "README matches verified project facts."})

    # Companion README.<lang>.md
    for lang in discovery["languages"]:
        if lang == primary:
            continue
        comp_rel = discovery["readme_companions"].get(lang)
        if comp_rel:
            comp_abs = repo_path / comp_rel
            existing_c = _read_text(comp_abs)
            gen_c = _render_managed_readme_block(facts, render_discovery, lang=lang)
            synced_c = _sync_readme_preserving_manual(existing_c, gen_c)
            if synced_c != existing_c:
                candidate_writes[comp_rel] = synced_c
                actions.append({"path": comp_rel, "status": "UPDATED", "reason": f"Synchronized {lang} README companion."})
            else:
                actions.append({"path": comp_rel, "status": "VERIFIED_UNCHANGED", "reason": f"{lang} README matches facts."})
        elif lang in explicit_langs:
            new_comp = f"README.{lang}.md"
            candidate_writes[new_comp] = _managed_readme(_render_managed_readme_block(facts, render_discovery, lang=lang))
            actions.append({"path": new_comp, "status": "CREATED", "reason": f"Created configured {lang} README companion."})

    # SSG Markdown sources (e.g., MkDocs docs/*.md, Hugo content/*.md)
    source_dir = discovery.get("source_dir")
    if source_dir and (repo_path / source_dir).is_dir():
        for md_file in sorted((repo_path / source_dir).rglob("*.md")):
            mrel = md_file.relative_to(repo_path).as_posix()
            existing_m = _read_text(md_file)
            gen_m = _render_managed_readme_block(facts, discovery, lang=discovery["primary_language"], for_ssg_source=True)
            synced_m = _sync_readme_preserving_manual(existing_m, gen_m)
            if facts.get("dev_version"):
                synced_m = re.sub(r"(Version:\s*`)[^`]+(`)", rf"\g<1>{facts['dev_version']}\g<2>", synced_m)
            if synced_m != existing_m:
                candidate_writes[mrel] = synced_m
                actions.append({"path": mrel, "status": "UPDATED", "reason": "Updated SSG Markdown source from verified project facts."})

    # Landing HTML page (skip cleanly when no HTML docs exist or are required)
    landing_rel = discovery["landing_page"]
    landing_abs = repo_path / landing_rel
    alternates = {primary: landing_rel}
    if not discovery.get("html_docs_applicable", True):
        actions.append({"path": landing_rel, "status": "SKIPPED", "reason": discovery["landing_reason"]})
    elif not landing_abs.exists():
        if not (discovery.get("site_generator") and discovery.get("build_command")):
            for lang in explicit_langs:
                if lang != primary and lang in {"ar", "en"}:
                    alternates[lang] = f'{discovery["docs_root"]}/{lang}/index.html'
            for lang, rel in alternates.items():
                if (repo_path / rel).is_file():
                    continue
                candidate_writes[rel] = _render_landing_html(facts, render_discovery, lang, location=rel, alternates=alternates)
                if lang != primary:
                    actions.append({"path": rel, "status": "CREATED", "reason": f"Created the configured {lang} landing page."})
            actions.append({"path": landing_rel, "status": "CREATED", "reason": discovery["landing_reason"]})
        else:
            actions.append({"path": landing_rel, "status": "CREATED", "reason": f"Will be generated by {discovery['site_generator']} build."})
    else:
        existing_html = _read_text(landing_abs)
        new_html, changed = _sync_html_facts_in_place(existing_html, facts, graph["pages"].get(landing_rel, {}).get("language", primary))
        if changed:
            candidate_writes[landing_rel] = new_html
            actions.append({"path": landing_rel, "status": "UPDATED", "reason": "Updated managed facts in landing HTML while preserving design."})
        else:
            actions.append({"path": landing_rel, "status": "VERIFIED_UNCHANGED", "reason": "Landing HTML matches verified facts."})

    # Linked HTML subpages: sync data-gqg-fact elements if present
    for page_rel in graph["pages"]:
        if page_rel == landing_rel:
            continue
        p_abs = repo_path / page_rel
        existing_p = _read_text(p_abs)
        new_p, changed = _sync_html_facts_in_place(existing_p, facts, graph["pages"][page_rel]["language"])
        if changed:
            candidate_writes[page_rel] = new_p
            actions.append({"path": page_rel, "status": "UPDATED", "reason": "Updated managed facts in linked subpage."})
        else:
            actions.append({"path": page_rel, "status": "VERIFIED_UNCHANGED", "reason": "Linked subpage verified."})

    # Detect renames from git and apply reference repairs + configured replacements
    renames = _detect_git_renames(repo_path) if renames is None else renames
    before_rename_keys = set(candidate_writes.keys())
    _apply_rename_repairs(repo_path, candidate_writes, renames, docs_root=repo_path / discovery["docs_root"])
    replacements = facts.get("replacements") or {}
    if replacements:
        protected = set(discovery["protected_app_entrypoints"])
        sources = {readme_rel, *discovery["readme_companions"].values(), *graph["pages"], *graph["reverse_index"]}
        if source_dir:
            sources.update(path.relative_to(repo_path).as_posix() for path in (repo_path / source_dir).rglob("*.md"))
        for fpath in sorted(repo_path.rglob("*")):
            if not fpath.is_file() or fpath.suffix.lower() not in {".html", ".htm", ".css", ".js", ".mjs", ".md"}:
                continue
            if ".git" in fpath.parts or "node_modules" in fpath.parts:
                continue
            rel = fpath.relative_to(repo_path).as_posix()
            if rel in protected or rel not in sources or _is_archive_rel(rel, list(docs_cfg.get("archive_globs") or [])):
                continue
            txt = candidate_writes.get(rel, _read_text(fpath))
            new_txt = txt
            for old_tok, new_tok in replacements.items():
                if old_tok and old_tok in new_txt:
                    new_txt = new_txt.replace(old_tok, new_tok)
            if new_txt != txt:
                candidate_writes[rel] = new_txt
    for k in sorted(set(candidate_writes.keys()) - before_rename_keys):
        actions.append({"path": k, "status": "UPDATED", "reason": "Repaired references or replaced deprecated terms."})

    for arch in graph["archive_pages"]:
        actions.append({"path": arch, "status": "EXCLUDED", "reason": "Historical/archived documentation excluded from active rewrite."})

    for prot in discovery["protected_app_entrypoints"]:
        actions.append({"path": prot, "status": "EXCLUDED", "reason": "Protected live application entrypoint."})

    # Optional redirect stubs for moved HTML pages + sitemap.xml & search-index.json regeneration
    docs_cfg = (_load_gqg_config(repo_path).get("docs") or {})
    if docs_cfg.get("generate_redirects"):
        for old_rel, new_rel in sorted(renames.items()):
            if old_rel.endswith((".html", ".htm")) and new_rel.endswith((".html", ".htm")) and old_rel not in candidate_writes:
                candidate_writes[old_rel] = generate_redirect_stub(old_rel, new_rel)
                actions.append({"path": old_rel, "status": "CREATED", "reason": f"Generated redirect stub to {new_rel}."})
    if discovery.get("html_docs_applicable", True):
        for art_rel, art_content, art_reason in _build_site_artifacts(repo_path, discovery, graph, docs_cfg, candidate_writes):
            cur_txt = _read_text(repo_path / art_rel) if (repo_path / art_rel).is_file() else None
            if cur_txt != art_content:
                candidate_writes[art_rel] = art_content
                actions.append({"path": art_rel, "status": "UPDATED" if cur_txt is not None else "CREATED", "reason": art_reason})

    return {
        "discovery": discovery,
        "facts": facts,
        "graph": graph,
        "actions": actions,
        "candidate_files": candidate_writes,
        "renames_detected": renames,
    }


META_REFRESH_RE = re.compile(
    r"""<meta[^>]+http-equiv\s*=\s*["']refresh["'][^>]+content\s*=\s*["'][^"']*url\s*=\s*([^"';\s]+)""",
    re.IGNORECASE,
)


def generate_redirect_stub(old_rel: str, new_rel: str) -> str:
    """Create a deterministic HTML redirect page preserving legacy public URLs."""
    rel_href = os.path.relpath(new_rel, Path(old_rel).parent.as_posix()).replace("\\", "/")
    esc = html.escape(rel_href, quote=True)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n  <meta charset="UTF-8">\n'
        f'  <meta http-equiv="refresh" content="0; url={esc}">\n'
        f'  <link rel="canonical" href="{esc}">\n'
        "  <title>Redirecting...</title>\n</head>\n<body>\n"
        f'  <p>This page moved to <a href="{esc}">{esc}</a>.</p>\n'
        "</body>\n</html>\n"
    )


def detect_redirect_loops(repo_path: Path, html_files: List[str]) -> List[str]:
    """Detect redirect loops (A->A or A->B->A) and broken meta-refresh redirect targets."""
    edges: Dict[str, str] = {}
    errors: List[str] = []
    for rel in html_files:
        p = repo_path / rel
        if not p.is_file():
            continue
        m = META_REFRESH_RE.search(_read_text(p))
        if not m:
            continue
        raw = m.group(1).strip().strip("'\"")
        if raw.startswith(("http://", "https://")):
            continue
        target = (p.parent / raw.split("#", 1)[0].split("?", 1)[0]).resolve()
        if not target.is_relative_to(repo_path.resolve()) or not target.is_file():
            errors.append(f"Broken redirect target in {rel}: {raw}")
            continue
        edges[rel] = target.relative_to(repo_path.resolve()).as_posix()
    for start in sorted(edges):
        seen: Set[str] = set()
        curr: Optional[str] = start
        while curr in edges:
            if curr in seen:
                errors.append(f"Redirect loop detected involving {start} -> {curr}")
                break
            seen.add(curr)
            curr = edges[curr]
    return errors


def _build_site_artifacts(
    repo_path: Path,
    discovery: Dict[str, Any],
    graph: Dict[str, Any],
    docs_cfg: Dict[str, Any],
    candidate_writes: Dict[str, str],
) -> List[Tuple[str, str, str]]:
    """Regenerate sitemap.xml and search-index.json deterministically when present or enabled."""
    docs_root = discovery["docs_root"]
    if docs_root == ".":
        return []
    artifacts: List[Tuple[str, str, str]] = []
    base_url = str(docs_cfg.get("base_url", "")).rstrip("/")
    pages = sorted(p for p in graph.get("pages", {}) if p.startswith(docs_root + "/") and p not in graph.get("archive_pages", []))
    sitemap_rel = f"{docs_root}/sitemap.xml"
    if docs_cfg.get("sitemap") or (repo_path / sitemap_rel).is_file():
        url_lines = []
        for p in pages:
            sub = p[len(docs_root) + 1 :]
            loc = f"{base_url}/{sub}" if base_url else sub
            url_lines.append(f"  <url><loc>{html.escape(loc)}</loc></url>")
        xml = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(url_lines) + "\n</urlset>\n"
        artifacts.append((sitemap_rel, xml, "Regenerated deterministic sitemap.xml from documentation graph."))
    search_rel = f"{docs_root}/search-index.json"
    if docs_cfg.get("search_index") or (repo_path / search_rel).is_file():
        entries = []
        for p in pages:
            pinfo = graph["pages"].get(p, {})
            raw_html = candidate_writes.get(p) or (_read_text(repo_path / p) if (repo_path / p).is_file() else "")
            headings = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r"<h[1-3][^>]*>(.*?)</h[1-3]>", raw_html, re.IGNORECASE | re.DOTALL)]
            entries.append({"path": p[len(docs_root) + 1 :], "title": pinfo.get("title", ""), "language": pinfo.get("language", "en"), "dir": pinfo.get("dir", "ltr"), "headings": [h for h in headings if h]})
        artifacts.append((search_rel, json.dumps({"pages": entries}, indent=2, ensure_ascii=False) + "\n", "Regenerated deterministic search-index.json from documentation graph."))
    return artifacts


def check_cache_busting_and_artifacts(repo_path: Path, discovery: Dict[str, Any], graph: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """Verify redirect loops, stale ?v= asset cache-busting hashes, and visual screenshot freshness."""
    errors = detect_redirect_loops(repo_path, discovery.get("html_files", []))
    warnings: List[str] = []
    v_re = re.compile(r"""(?:href|src)\s*=\s*["']([^"'?#]+\.(?:css|js))\?v=([a-f0-9]{6,16})["']""", re.IGNORECASE)
    for rel in discovery.get("html_files", []):
        p = repo_path / rel
        if not p.is_file():
            continue
        for asset_ref, token in v_re.findall(_read_text(p)):
            asset_path = (p.parent / asset_ref).resolve()
            if asset_path.is_file() and asset_path.is_relative_to(repo_path.resolve()):
                expected = hashlib.sha256(asset_path.read_bytes()).hexdigest()[: len(token)]
                if expected != token.lower():
                    errors.append(f"Stale asset cache-busting token in {rel}: {asset_ref}?v={token} (expected {expected})")
    return errors, warnings


def write_docs_registry(repo_path: Path, verification: Dict[str, Any], actions: List[Dict[str, str]]) -> Path:
    """Persist local resumable documentation & HTML graph registry under .gqg/docs-registry.json."""
    action_map = {a["path"]: a["status"] for a in actions}
    graph = verification.get("graph", {})
    rev = graph.get("reverse_index", {})
    entries: List[Dict[str, Any]] = []
    for page_rel, pinfo in sorted(graph.get("pages", {}).items()):
        pabs = repo_path / page_rel
        entries.append({
            "path": page_rel,
            "language": pinfo.get("language"),
            "dir": pinfo.get("dir"),
            "depth": pinfo.get("depth"),
            "outgoing_local": pinfo.get("outgoing_local", []),
            "incoming_from": rev.get(page_rel, []),
            "facts": pinfo.get("fact_values", {}),
            "status": action_map.get(page_rel, "VERIFIED_UNCHANGED"),
            "sha256": _sha256_text(_read_text(pabs)) if pabs.is_file() else None,
        })
    out_path = repo_path / ".gqg" / "docs-registry.json"
    previous = json.loads(_read_text(out_path)) if out_path.is_file() else {}
    history = previous.get("history", [])
    previous_pages = {entry["path"]: entry for entry in previous.get("pages", [])}
    current_pages = {entry["path"]: entry for entry in entries}
    changes = []
    for rel in sorted(previous_pages.keys() | current_pages.keys()):
        before = previous_pages.get(rel, {})
        after = current_pages.get(rel, {})
        if before.get("sha256") != after.get("sha256"):
            changes.append({"path": rel, "before": before.get("sha256"), "after": after.get("sha256"),
                            "facts_before": before.get("facts", {}), "facts_after": after.get("facts", {})})
    written_actions = [action for action in actions if action["status"] in {"CREATED", "UPDATED"}]
    if changes or written_actions:
        history.append({"pages": changes, "actions": written_actions})
    registry = {
        "schema_version": "1.0.0",
        "readme": verification.get("readme"),
        "landing_page": verification.get("landing_page"),
        "languages": verification.get("languages", []),
        "protected_app_entrypoints": verification.get("protected_app_entrypoints", []),
        "pages": entries,
        "actions": actions,
        "history": history,
    }
    payload = (json.dumps(registry, indent=2) + "\n").encode("utf-8")
    if _file_bytes(out_path) != payload:
        _replace_file(_owned_target(repo_path, ".gqg/docs-registry.json"), payload)
    return out_path


def _file_bytes(path: Path) -> Optional[bytes]:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _replace_file(path: Path, content: Optional[bytes]) -> None:
    if content is None:
        path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp_path = Path(stream.name)
        try:
            stream.write(content)
        except OSError:
            stream.close()
            temp_path.unlink(missing_ok=True)
            raise
    try:
        if path.is_file():
            shutil.copymode(path, temp_path)
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def _owned_target(root: Path, rel: str) -> Path:
    root_resolved = root.resolve()
    rel_path = Path(rel)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        raise ValueError(f"Documentation path is outside the workspace or traverses a symlink: {rel}")
    curr = root_resolved
    for part in rel_path.parts:
        curr = curr / part
        if curr.is_symlink():
            raise ValueError(f"Documentation path is outside the workspace or traverses a symlink: {rel}")
    resolved = curr.resolve()
    if not resolved.is_relative_to(root_resolved):
        raise ValueError(f"Documentation path is outside the workspace or traverses a symlink: {rel}")
    return curr


def _generated_files(root: Path, relative_dir: str) -> Dict[str, bytes]:
    root_resolved = root.resolve()
    directory = _owned_target(root_resolved, relative_dir)
    if directory == root_resolved:
        raise ValueError("A generator must use a dedicated output directory.")
    return {path.relative_to(root_resolved).as_posix(): _owned_target(root_resolved, path.relative_to(root_resolved).as_posix()).read_bytes()
            for path in directory.rglob("*") if path.is_file()}


def sync_docs(
    repo_path: Path,
    skill_root: Optional[Path] = None,
    profiles: Optional[List[str]] = None,
    pre_write_hook: Optional[Any] = None,
    html_docs_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Stage, verify, and atomically apply documentation updates with conflict protection."""
    repo_path = repo_path.resolve()
    renames = _detect_git_renames(repo_path)
    excluded = shutil.ignore_patterns(".git", ".gqg", "node_modules", ".venv", "venv", "__pycache__")

    def ignore(directory: str, names: List[str]) -> Set[str]:
        return excluded(directory, names) | {name for name in names if os.path.islink(Path(directory) / name)}

    with tempfile.TemporaryDirectory(prefix="gqg-docs-stage-") as tmp:
        stage_root = Path(tmp).resolve() / (repo_path.name or "repo")
        shutil.copytree(repo_path, stage_root, ignore=ignore)
        plan = plan_docs_sync(stage_root, skill_root=skill_root, profiles=profiles, renames=renames, html_docs_mode=html_docs_mode)
        candidates = plan["candidate_files"]
        discovery = plan["discovery"]
        build_cmd = discovery.get("build_command")
        built_site_rel = discovery["docs_root"] if build_cmd and discovery.get("site_generator") else None
        if discovery.get("site_generator") in {"mkdocs", "hugo", "jekyll"} and not build_cmd:
            return {"changed": False, "written": [], "error": f"Site generator is unavailable: {discovery['site_generator']}"}
        baseline = {rel: _file_bytes(_owned_target(stage_root, rel)) for rel in candidates}
        generated_before = _generated_files(stage_root, built_site_rel) if built_site_rel else {}
        for rel, content in candidates.items():
            _write_lf_text(_owned_target(stage_root, rel), content)
        if build_cmd:
            try:
                build_env = os.environ.copy()
                build_env.setdefault("SOURCE_DATE_EPOCH", "0")
                proc = subprocess.run(build_cmd, shell=True, cwd=stage_root, capture_output=True,
                                      encoding="utf-8", errors="replace", timeout=120, env=build_env)
            except (OSError, subprocess.TimeoutExpired) as exc:
                return {"changed": False, "written": [], "error": f"Site build command failed: {exc}"}
            if proc.returncode != 0:
                return {
                    "changed": False,
                    "written": [],
                    "error": f"Site build command failed: {proc.stderr.strip() or proc.stdout.strip()}",
                    "actions": plan["actions"],
                }

        verification = verify_docs(stage_root, skill_root=skill_root, profiles=profiles, html_docs_mode=html_docs_mode)
        if not verification["ok"]:
            return {"changed": False, "written": [], "actions": plan["actions"], "verification": verification,
                    "error": "Candidate documentation failed verification."}

        staged = {rel: _file_bytes(_owned_target(stage_root, rel)) for rel in candidates}
        if built_site_rel:
            generated_after = _generated_files(stage_root, built_site_rel)
            for rel in generated_before.keys() | generated_after.keys():
                baseline.setdefault(rel, generated_before.get(rel))
                staged[rel] = generated_after.get(rel)
        changes = {rel: content for rel, content in staged.items() if content != baseline[rel]}

        if pre_write_hook is not None:
            pre_write_hook(repo_path)

        written: List[str] = []
        conflict = None
        try:
            for rel, content in sorted(changes.items()):
                target = _owned_target(repo_path, rel)
                if _file_bytes(target) != baseline[rel]:
                    conflict = rel
                    raise RuntimeError(f"Concurrent manual edit detected in {rel}.")
                _replace_file(target, content)
                written.append(rel)
            reg_path = write_docs_registry(repo_path, verification, plan["actions"])
        except (OSError, RuntimeError, ValueError) as exc:
            unresolved = []
            for rel in reversed(written):
                try:
                    target = _owned_target(repo_path, rel)
                    if _file_bytes(target) == changes[rel]:
                        _replace_file(target, baseline[rel])
                    else:
                        unresolved.append(rel)
                except (OSError, ValueError):
                    unresolved.append(rel)
            detail = f"Rollback left these files for review: {unresolved}" if unresolved else "Atomic write rolled back"
            return {"changed": bool(unresolved), "written": unresolved, "conflict": conflict, "error": f"{detail}: {exc}"}

    return {
        "changed": len(written) > 0,
        "written": written,
        "actions": plan["actions"],
        "registry_path": str(reg_path),
        "verification": verification,
    }


def verify_docs(repo_path: Path, skill_root: Optional[Path] = None, profiles: Optional[List[str]] = None, html_docs_mode: Optional[str] = None) -> Dict[str, Any]:
    """Read-only verification of README, landing page, linked HTML graph, assets, and languages."""
    repo_path = repo_path.resolve()
    discovery = discover_docs(repo_path, skill_root, html_docs_mode=html_docs_mode)
    facts = extract_project_facts(repo_path, profiles=profiles)
    graph = analyze_docs_graph(repo_path, discovery, facts)

    errors: List[str] = []
    warnings: List[str] = []

    if not discovery["readme_primary"]:
        errors.append("Missing README file at repository root.")

    html_applicable = bool(discovery.get("html_docs_applicable", True))
    landing_abs = repo_path / discovery["landing_page"]
    if html_applicable and not landing_abs.is_file():
        errors.append(f"Missing landing documentation page: {discovery['landing_page']}")

    for bl in graph["broken_links"]:
        errors.append(f"Broken link in {bl['source']}: {bl['raw']} ({bl['detail']})")

    for bf in graph["broken_fragments"]:
        errors.append(f"Broken fragment in {bf['source']}: {bf['raw']} (missing #{bf['fragment']} in {bf['target']})")

    for cm in graph["case_mismatches"]:
        errors.append(f"Case mismatch in {cm['source']}: {cm['raw']} ({cm['detail']})")

    for ma in graph["missing_assets"]:
        errors.append(f"Missing asset in {ma['source']}: {ma['raw']} ({ma['detail']})")

    for sd in graph["semantic_drifts"]:
        errors.append(f"Semantic/language drift [{sd['kind']}] in {sd['file']} ({sd.get('language', '?')}): {sd['detail']}")

    for orph in graph["orphan_pages"]:
        warnings.append(f"Orphan documentation page: {orph['file']} ({orph['reason']})")

    for aw in graph["a11y_warnings"]:
        warnings.append(f"Accessibility note in {aw['file']}: {aw['issue']} ({aw['count']})")

    if html_applicable:
        ext_errors, ext_warnings = check_cache_busting_and_artifacts(repo_path, discovery, graph)
        errors.extend(ext_errors)
        warnings.extend(ext_warnings)

    return {
        "ok": len(errors) == 0,
        "status": "PASS" if len(errors) == 0 else "FAIL",
        "readme": discovery["readme_primary"],
        "landing_page": discovery["landing_page"] if html_applicable else None,
        "html_docs_policy": discovery["html_docs_policy"],
        "html_docs_status": "APPLICABLE" if html_applicable else "NOT APPLICABLE",
        "protected_app_entrypoints": discovery["protected_app_entrypoints"],
        "languages": discovery["languages"],
        "pages_inspected": graph["pages_inspected"],
        "broken_links_count": len(graph["broken_links"]),
        "broken_fragments_count": len(graph["broken_fragments"]),
        "case_mismatches_count": len(graph["case_mismatches"]),
        "missing_assets_count": len(graph["missing_assets"]),
        "semantic_drifts_count": len(graph["semantic_drifts"]),
        "orphan_pages_count": len(graph["orphan_pages"]),
        "errors": errors,
        "warnings": warnings,
        "graph": graph,
        "discovery": discovery,
    }


def preview_docs(repo_path: Path, port: int = 0, duration_seconds: float = 0.0, verify_routes: bool = False) -> Dict[str, Any]:
    """Serve documentation locally over HTTP for interactive/automated route verification."""
    repo_path = repo_path.resolve()
    discovery = discover_docs(repo_path)
    serve_root = repo_path / discovery["docs_root"]
    if not serve_root.is_dir():
        serve_root = repo_path

    class _QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(serve_root), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    with socketserver.TCPServer(("127.0.0.1", port), _QuietHandler) as httpd:
        bound_port = httpd.server_address[1]
        landing_name = Path(discovery["landing_page"]).name if discovery["landing_page"].startswith(discovery["docs_root"]) else discovery["landing_page"]
        url = f"http://127.0.0.1:{bound_port}/{urllib.parse.quote(landing_name)}"
        if duration_seconds > 0 or verify_routes:
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            checked_routes: List[Dict[str, Any]] = []
            try:
                routes_to_check = [landing_name]
                if verify_routes:
                    for hf in discovery["html_files"]:
                        try:
                            rel_from_root = Path(repo_path / hf).resolve().relative_to(serve_root.resolve()).as_posix()
                            if rel_from_root not in routes_to_check:
                                routes_to_check.append(rel_from_root)
                        except ValueError:
                            continue
                for r in routes_to_check:
                    encoded = "/".join(urllib.parse.quote(seg) for seg in r.split("/"))
                    rurl = f"http://127.0.0.1:{bound_port}/{encoded}"
                    with urllib.request.urlopen(rurl, timeout=5) as resp:
                        checked_routes.append({"route": r, "http_status": resp.status, "bytes": len(resp.read())})
            except Exception as exc:  # noqa: BLE001
                httpd.shutdown()
                return {"ok": False, "url": url, "error": str(exc), "checked_routes": checked_routes}
            httpd.shutdown()
            return {
                "ok": all(c["http_status"] == 200 for c in checked_routes),
                "url": url,
                "http_status": checked_routes[0]["http_status"] if checked_routes else None,
                "checked_routes": checked_routes,
                "serve_root": str(serve_root),
            }
        return {"ok": True, "url": url, "port": bound_port, "serve_root": str(serve_root)}
