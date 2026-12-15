# Changelog

All notable changes to **GitHub Quality Governance (GQG)** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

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
