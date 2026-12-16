# Changelog

All notable changes to **GitHub Quality Governance (GQG)** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-12-16

### Added
- Installed archives include both public README files and the linked showcase pages. Browser acceptance covers the GitHub Pages mount path and includes axe-core accessibility checks. Native site generator fixtures exercise clean builds and repeat synchronization.
- **Automatic Documentation & Multi-Page Website Governance (`scripts/gqg_docs.py`):** Added `docs plan`, `docs sync`, `docs verify`, and `docs preview` commands covering `README.md` + language companions, automatic `docs/index.html` generation, live web-app `index.html` protection, multi-level HTML/CSS/JS graph traversal, `#fragment` validation, exact filename case-sensitivity checking on Windows/macOS, semantic & cross-language drift detection, atomic staging, and idempotency (`D01`–`D26`).
- **Independent Self-Governance Verifier (`scripts/gqg_self_verifier.py`):** Added `self-check` with negative canary rejection tests (blocking permissive/always-pass candidate engines, stale subpages, and empty checksums), commit/environment/dependency-bound evidence fingerprinting & invalidation, and offline bare-repo multi-ref preflight verification.
- **Deepened Profile, Dependency, Build & Monorepo Engine (`scripts/gqg_profiles.py`):** Added tool probing across the 35 profiles, dependency manifest CVE-scanner blocking (`G05`), real compiled/bundled build enforcement (`G06`), monorepo per-module test failure isolation (`G04`), and missing GIS runtime detection.
- **Remote CI, Release & Post-Release Engine (`scripts/gqg_github.py`):** Added exact-SHA `G10` matching (`github-check`), `G11`/`G12` release & asset checksum verification, Dependabot base-branch drift detection, honest offline/rate-limit diagnostics, and regression capture.
- **Real Stdio MCP Server (`integrations/mcp/gqg_mcp_server.py`):** Added zero-dependency JSON-RPC 2.0 stdio MCP server separating read-only tools from guarded mutating `gqg_docs_sync` (`confirm=true`), verified via live subprocess pipe tests and registered as `Adapter — Verified`.
- **Staged Index & Outgoing Commit Preflight (`scripts/gqg.py preflight`):** Rejects code-only commits with unstaged modified docs and validates exact outgoing commit SHAs inside isolated clean `git archive` exports.
- **Bilingual Public Documentation (`README.ar.md`, Multi-Page `docs/`):** Added `README.ar.md` and multi-level bilingual English/Arabic guide pages under `docs/` while keeping all internal skill files strictly English.

### Fixed
- Documentation synchronization verifies the candidate before replacing files and restores already written files after a partial failure. The local registry records page and fact changes across runs.
- Distribution verification uses canonical line endings for PowerShell and website sources so Git checkouts and exported commits produce equivalent release content.
- Staged preflight verifies a snapshot of the Git index. Native test failures in sibling stacks or nested modules can no longer be masked by an earlier passing test suite. Remote verification requires actual success on the latest matching workflow run and checks release asset digests.
- **Version Drift Detection (`validate-skill --strict`):** Synchronized `AGENTS.md` and `policies/invocation-routing.md` version parity with `VERSION`, and enforced strict current-version parity checks while preserving historical changelog and published release references.
- **Installed Skill Directory Isolation (`profiles/profiles.json`, `scripts/gqg.py`):** Excluded `.agents`, `.claude`, `.cursor`, `.gemini`, `.github/skills`, etc. during target project scanning so installed GQG skills never pollute host project discovery.

## [1.0.1] - 2026-12-15

### Fixed
- **P0-01 (`G03`/`G04`/`G06`/`G09` False Positives):** Added structured `unittest` parsing separating `passed`, `failed`, `errors`, and `skipped` (all-skipped suites now block `G04` instead of passing); added real `py_compile` and JSON syntax checks in `G03` and `G06` runtime verification; required all applicable local gates (`G01`–`G08`) in `G09`.
- **P0-02 (`dist/` Manifest & Checksum Integrity):** `build_dist --verify` now strictly validates `manifest.json` structure/version/entries and enforces both mandatory entries in `SHA256SUMS` while catching corrupt ZIPs.
- **P0-03 (Safe CI Template Default):** Updated `templates/ci-quality-gate.yml` to fail explicitly (`exit 1`) until configured with project-native checks.
- **P0-04 (Atomic Installer Upgrade):** `installers/install.py` now stages and verifies new installations in an isolated temporary directory before backing up and swapping the live destination, with collision-safe backup naming and automatic rollback on swap errors.
- **P1 Security, Parsing, Compatibility & Python 3.9 Support:** Added negation guards (`Do not activate GQG`) to invocation routing; fixed `scan_secrets_and_injections` so external repositories' `tests/` directories are scanned; strengthened stdlib YAML syntax checks (`tabs`, unbalanced brackets, missing `jobs`/`on`, multiline `run: |`); replaced Python 3.10-only `Path.write_text(newline=...)` with Python 3.9-compatible helper; computed full 64-char SHA-256 `working_tree_digest` including untracked files; aligned `compatibility/registry.json` to distinguish verified GQG loaders from untested third-party frameworks; added Python `3.9` to CI matrix; and added bilingual Arabic/English showcase support in `docs/` with explicit policy carving.

## [1.0.0] - 2026-12-15

### Added
- **Universal Skill Core (`SKILL.md`, `AGENTS.md`, `policies/`):** Agent Skills Specification compliant core strictly in English (*English by Design — Multilingual by Interaction*).
- **Twelve Quality Gates (`quality-gates/gates.json`, `quality-gates/README.md`):** Structured G01–G12 lifecycle with seven explicit statuses (`PASS`, `FAIL`, `BLOCKED`, `NOT RUN`, `NOT APPLICABLE`, `WARNING`, `PENDING VERIFICATION`).
- **Thirty-Five Project Profiles (`profiles/profiles.json`):** Stack-agnostic project discovery with multi-profile composition and stray-file safeguards.
- **Six-Layer Compatibility Architecture (`compatibility/registry.json`, `compatibility/MATRIX.md`, `adapters/`, `integrations/`):** Native skills, platform adapters, generic agent guide, prompt fallback pack, and zero-dependency Python/ESM loaders.
- **Deterministic CLI Engine (`scripts/gqg.py`, `scripts/quality-check.*`):** Invocation routing, project discovery, secret & prompt-injection scanning, GitHub Actions security auditing, 15-category failure classification, 9-class notification triage, adapter syncing, and reproducible ZIP packaging with `SHA256SUMS`.
- **Safe Cross-Platform Installers (`installers/install.py`, `install.sh`, `install.ps1`):** Project-level, user-level, and offline ZIP installation with backup, upgrade, rollback, uninstall, and post-install verification.
- **Automated Test Suite (`tests/`):** Comprehensive `unittest` coverage for spec compliance, invocation routing, discovery, security/Actions auditing, gates, classifiers, installers, integrations, and distribution parity.
- **Self-Governance CI/Release/Pages (`docs/`, `.github/workflows/`, `.githooks/`):** Cross-platform CI matrix, SHA-pinned actions, release packaging workflow, and static overview site.
