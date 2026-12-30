# Changelog

All notable changes to **GitHub Quality Governance (GQG)** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [1.4.1] - 2026-12-30

### Fixed

- Scope the GQG-only language and version policy to GQG itself. External Agent Skills retain their own version, language, frontmatter, and link checks.
- Use an isolated Git checkout for outgoing preflight, run the target's native quality entry point when available, and report Python compilation independently of documentation diagnostics.
- Keep reviewed defensive test matches visible in security evidence, continue scanning their bytes for secrets, and audit exact Python pins in named requirements files.
- Run the existing macOS 15 checks on the `macos-15-intel` hosted runner after repeated cancellations before assignment on ARM64 images.

### Changed

- Aligned standalone **GQG Light (`editions/gqg-light/SKILL.md`)** to `v1.4.1` with target-aware external skill validation and reviewed defensive fixture reporting guidance.
- Updated pinned GitHub Actions workflow dependencies (`actions/upload-pages-artifact` to `v5.0.1`) and synchronized all derived adapters, docs, and `dist/` checksums for `v1.4.1`.

## [1.4.0] - 2026-12-25

### Added
- **Structured Pull Request Workflow Policy & Config Schema (`policies/pr-workflow-policy.md`, `schemas/gqg-config.schema.json`, `quality-gates/gates.json`):** Established the PR-first engineering lifecycle (`Issue -> Branch -> Local Gate -> Evidence-Bound PR -> Remote CI (G10) -> Clean Merge -> Branch Cleanup`) with `pr_workflow` configuration (`pr_first`, backward-compatible `auto`, or explicit `direct_main_authorized`), approved branch prefixes (`feat/`, `fix/`, `docs/`, `test/`, `chore/`, `refactor/`, `ci/`), linked issue enforcement (`Closes #N`), anti-spam / zero-fake-work guards, and extended `G02`, `G09`, and `G10` gate criteria.
- **Structured PR Workflow Engine & CLI (`scripts/gqg_pr.py`, `scripts/gqg.py pr`):** Added six deterministic subcommands—`gqg pr audit` (read-only templates/branch/prefix/rulesets readiness audit), `gqg pr scaffold` (idempotent `.github/` template scaffolding with optional `--bilingual ar`), `gqg pr start` (clean topic branch creation with optional authorized Issue creation), `gqg pr verify` (anti-spam commit/diff delta, secret scan, `docs verify`, `preflight`, and evidence-bound PR body generation), `gqg pr create` (dry-run by default; authorized push + `gh pr create` without `--no-verify` or `--force`), and `gqg pr merge` (dry-run by default; `G10` exact-`headRefOid` CI verification, `--wait-ci`, clean merge/delete-branch, fast-forward local default-branch sync, and redacted `.gqg/execution-log.jsonl` receipts).
- **Reusable GitHub PR & Issue Templates (`templates/github/`):** Added `PULL_REQUEST_TEMPLATE.md` (English default), `PULL_REQUEST_TEMPLATE.ar-en.md` (bilingual target-repo variant), `ISSUE_TEMPLATE/bug-report.yml`, `feature-request.yml`, and dynamic `config.yml` rendered from `.gqg.json` `docs.base_url` and `SECURITY.md`.
- **14-Mode Contract, Routing & Gate Integration (`SKILL.md`, `modes/contracts.json`, `policies/invocation-routing.md`, `policies/pre-push-policy.md`, `scripts/gqg.py`):** Preserved the formal 14-mode architecture while integrating `pr_audit`, `pr_scaffold`, `pr_start`, `pr_verify`, `pr_create`, and `pr_merge` with strict read-only vs. mutating enforcement, English/Arabic natural-language PR workflow routing with false-positive guards, and `G02` branch-policy evaluation.
- **GQG Light v1.4.0 (`editions/gqg-light/SKILL.md`) & Automated PR Workflow Test Suite (`tests/test_v1_4_0_pr_workflow.py`):** Aligned the standalone zero-dependency Light edition with v1.4.0 Structured PR Workflow guidance and added comprehensive offline unit/integration tests covering all 6 `gqg pr` subcommands, routing, mode contracts, `G02` integration, and error branches.

## [1.3.0] - 2026-12-18

### Added
- **Smart Conditional HTML Documentation Policy (`scripts/gqg_docs.py`, `scripts/gqg.py docs --html-docs`):** Introduced `html_docs` policy (`if_present` default, `always`, `disabled`) so projects without HTML documentation, static site generators, GitHub Pages, or explicit HTML config skip landing-page creation cleanly (`NOT APPLICABLE`) without failing `G08`, while always synchronizing `README.md` (and companions) and continuing full multi-level HTML graph, asset, translation, and live web-app protection whenever HTML docs exist or are requested.
- **Smart Release, Plugin, Package & Executable (`.exe`) Engine (`scripts/gqg_release.py`, `scripts/gqg.py release inspect|publish`):** Automatically discovers and audits all releaseable targets—plugins/extensions (Claude, Cursor, Gemini, Kimi, QGIS, VS Code, WebExtension, WordPress, GQG editions), desktop executables and installers (`.exe`, `.msi`, `.msix`, `.appx`, `.dmg`, `.AppImage`, `.deb`, `.rpm`, Inno Setup `.iss`, NSIS `.nsi`, WiX `.wxs`, `.csproj`, Tauri), packages, and distribution archives (`dist/*.zip`, `.whl`, `.nupkg`, `.vsix`)—checking latest version parity, `CHANGELOG.md`, binary header integrity (PE `MZ` for `.exe`, OLE/CFBF for `.msi`, `PK` for ZIP-based packages), freshness against latest source edits, and `SHA256SUMS` coverage.
- **Authorized GitHub Release Create/Update Workflow (`scripts/gqg.py release publish`):** Supports dry-run planning by default and authorized creation or in-place updating (`gh release create` / `gh release edit` + `gh release upload --clobber`) of GitHub Releases with verified assets, followed by `G12` post-release digest verification.
- **GQG Light v1.3.0 (`editions/gqg-light/SKILL.md`):** Updated the standalone zero-dependency Light edition to v1.3.0 with conditional HTML documentation rules and smart release governance for plugins, packages, and desktop executables (`.exe`/installers).

## [1.2.0] - 2026-12-16

### Added
- **Cross-Host Packaging & Marketplace Manifests:** Added official, single-source-of-truth synchronized manifests for OpenAI Codex (`agents/openai.yaml`, `assets/gqg-icon.svg`), Claude Code (`.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`), Cursor (`.cursor-plugin/plugin.json`), Gemini CLI (`gemini-extension.json`), root declarative MCP config (`.mcp.json`), Windsurf YAML `trigger: model_decision` frontmatter (`adapters/windsurf/gqg.md`), GitHub Copilot path-scoped instructions (`adapters/github-copilot/gqg.instructions.md`) and custom agent (`adapters/github-copilot/gqg.agent.md`), OpenCode 2.4.5 `mcp.servers` schema (`adapters/opencode/opencode.json`), Qwen Code (`adapters/qwen/QWEN.md`), Kimi CLI (`adapters/kimi/plugin.json`), and installer platform aliases (`qwen`, `kimi`, `devin`, `deepseek`).
- **Docs Redirects, Loop Detection, Sitemap, Search Index & Cache-Busting (`scripts/gqg_docs.py`):** Added deterministic `sitemap.xml` and `search-index.json` regeneration, optional HTML redirect stub generation on moved pages, redirect-loop and broken-redirect detection, and stale `?v=<hash>` asset cache-busting detection.
- **Dependency License, SBOM & Build Provenance Auditing (`scripts/gqg_profiles.py`, `.github/workflows/release.yml`):** Added `license-audit` CLI command inspecting `LICENSE`, `package-lock.json`, CycloneDX/SPDX SBOMs, and pinned `actions/attest-build-provenance` workflows; upgraded `release.yml` with pinned `actions/attest-build-provenance@v4.2.2` and Node 24 `actions/upload-artifact@v7.0.2`.
- **Deep Domain Validators (`scripts/gqg_profiles.py`):** Added GeoJSON WGS84 coordinate bounds & polygon ring closure checks, ASCII Grid (`.asc`) raster cell validation, TIFF/GeoTIFF IFD georeferencing tag validation, scientific numerical tolerance & unit verification (`scientific-spec.json`), and Desktop/Mobile package manifest validation (`Package.appxmanifest`, `AndroidManifest.xml`, `tauri.conf.json`).
- **Formal 14-Mode Contracts (`modes/contracts.json`, `schemas/gqg-modes.schema.json`, `scripts/gqg.py mode-check`):** Enforces per-mode mutation boundaries, allowed tools, auto-docs policy, and rejection cases programmatically; added MCP standard `annotations` (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) and `gqg://modes/contracts` resource to `integrations/mcp/gqg_mcp_server.py`.
- **Evaluator Accuracy Benchmark, Fingerprinted Evidence Cache & Resumable Execution Log (`scripts/gqg_self_verifier.py`):** Added `benchmark-accuracy` CLI command measuring precision, recall, TP/TN/FP/FN on a labeled positive+negative corpus, `.gqg/evidence-cache.json` input-fingerprinted cache reuse/invalidation with duration and project-size metrics, and `.gqg/execution-log.json` resumable step tracking with secret redaction.
- **Cross-Subpage Language Persistence & Visual Screenshot Capture (`docs/assets/site.js`, `tests/browser_e2e_docs.py`):** Synchronized guide links on `docs/index.html` and subpage language switchers with `localStorage`, and added `--screenshots-dir` desktop/mobile PNG capture with SHA-256 verification.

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
