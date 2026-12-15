# Changelog

All notable changes to **GitHub Quality Governance (GQG)** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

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
