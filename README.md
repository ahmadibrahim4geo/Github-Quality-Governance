# GitHub Quality Governance (GQG)

[![CI](https://github.com/ahmadibrahim4geo/Github-Quality-Governance/actions/workflows/ci.yml/badge.svg)](https://github.com/ahmadibrahim4geo/Github-Quality-Governance/actions/workflows/ci.yml)
[![Latest Published Release](https://img.shields.io/github/v/release/ahmadibrahim4geo/Github-Quality-Governance)](https://github.com/ahmadibrahim4geo/Github-Quality-Governance/releases/tag/v1.4.1)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Validate Locally. Integrate Safely. Deliver Reliably.**

**Version:** `1.4.1` | **Latest Published Release:** [v1.4.1](https://github.com/ahmadibrahim4geo/Github-Quality-Governance/releases/tag/v1.4.1) | **Technical Name:** `github-quality-governance` | **License:** [MIT](LICENSE)
**Documentation:** [Documentation Portal](docs/index.html) | [Arabic README](README.ar.md) | [Guides](docs/guides/index.html)

---

## 1. Project Identity

- **Official Name:** GitHub Quality Governance
- **Acronym:** `GQG`
- **Technical Name:** `github-quality-governance`
- **Skill Type:** Universal Agent Skill ([Agent Skills Specification](https://agentskills.io/specification))
- **Architecture:** Platform-Agnostic and Model-Agnostic (Zero external runtime dependencies)
- **Language Principle:** *English by Design — Multilingual by Interaction*

## 2. Purpose and Scope

GitHub Quality Governance (GQG) is a standalone, installable engineering governance skill for unified Continuous Integration (CI), Continuous Delivery (CD), pre-push validation, security auditing, root-cause failure analysis, notification triage, package integrity, and release readiness across any programming language or repository type.

GQG does **not** require a central management repository, proprietary SaaS account, or paid API key.

## 3. Key Features

- **12 Quality Gates (`G01`–`G12`)** with 7 strict statuses (`PASS`, `FAIL`, `BLOCKED`, `NOT RUN`, `NOT APPLICABLE`, `WARNING`, `PENDING VERIFICATION`)—never converting skipped or blocked checks into `PASS`.
- **Automatic Documentation & Conditional Website Governance (`G08`):** Always synchronizes `README.md` and language companions (`README.ar.md`). When HTML documentation, a static site generator, GitHub Pages, or explicit `docs.html_docs=always` config exists, synchronizes landing `docs/index.html` (protecting live web-app `index.html` entrypoints), multi-level HTML/CSS/JS link graphs, `#fragment` targets, exact path casing, redirect loop detection, deterministic `sitemap.xml` / `search-index.json`, cache-busting hashes, and cross-language fact parity (`docs plan`, `docs sync`, `docs verify`, `docs preview`); cleanly skips HTML generation (`NOT APPLICABLE`) when a project has no HTML and does not require it.
- **Smart Release, Plugin, Package & Executable (`.exe`) Governance (`G07`, `G11`–`G12`):** Automatically discovers and audits all releaseable targets—plugins/extensions (Claude, Cursor, Gemini, Kimi, QGIS, VS Code, WebExtension, WordPress, GQG editions), desktop executables and installers (`.exe`, `.msi`, `.msix`, `.dmg`, `.AppImage`, `.deb`, `.rpm`, `.iss`, `.nsi`, `.wxs`, `.csproj`, Tauri), packages, and archives—checking version parity, PE/MSI/ZIP binary integrity, freshness against latest edits, `SHA256SUMS`, and authorized GitHub Release creation/update (`release inspect`, `release publish`).
- **Structured Pull Request Workflow (`G02`, `G09`, `G10`):** Enforces the `Issue -> Branch -> Local Gate -> Evidence-Bound PR -> Remote CI (G10) -> Clean Merge -> Branch Cleanup` lifecycle via `python scripts/gqg.py pr <audit|scaffold|start|verify|create|merge>` with reusable `.github/` templates (`templates/github/`), approved branch prefixes (`feat/`, `fix/`, `docs/`, `test/`, `chore/`, `refactor/`, `ci/`), anti-spam guards, dry-run-by-default remote mutations, exact-`headRefOid` CI gating before merge, and redacted `.gqg/execution-log.jsonl` receipts—while respecting explicit `direct_main_authorized` overrides.
- **Standalone Light Edition (`editions/gqg-light/SKILL.md`):** Zero-dependency single-file `gqg-light` v1.4.1 edition carrying the same conditional HTML docs, structured PR workflow, and smart release governance rules without helper scripts.
- **Local-First Pre-Push Validation (`G09`):** Verify staged Git index completeness (`preflight --staged`), exact outgoing commit SHAs in isolated clean exports (`preflight`), unified `scripts/quality-check.py`, and installable `.githooks/pre-commit` + `.githooks/pre-push`.
- Preflight validates external skills against their own declared version and documentation languages. Its isolated Git checkout can run the project's quality entry point and nested suites. Security reports show reviewed defensive fixtures, unverified dependency coverage, and actual advisories separately.
- **Independent Self-Governance, Accuracy Benchmark & Evidence Cache:** `self-check` validates GQG with adversarial canary tests, `benchmark-accuracy` measures precision/recall (TP/TN/FP/FN) on a labeled corpus, `.gqg/evidence-cache.json` reuses fingerprinted results only on exact input parity, and `execution-log` tracks resumable steps under `.gqg/execution-log.json`.
- **Formal 14-Mode Contracts & Cross-Host Packaging:** Machine-enforced `modes/contracts.json` (`mode-check`) plus official manifests for Codex (`agents/openai.yaml`), Claude Code (`.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`), Cursor (`.cursor-plugin/plugin.json`), Gemini CLI (`gemini-extension.json`), root `.mcp.json`, Windsurf (`trigger: model_decision`), GitHub Copilot (`gqg.instructions.md`, `gqg.agent.md`), OpenCode (`opencode.json`), Qwen Code (`QWEN.md`), and Kimi CLI (`plugin.json`).
- **Supply-Chain Security, Licenses, Provenance & Remote CI (`G05`, `G10`–`G12`):** Enforces YAML validation, least-privilege `GITHUB_TOKEN` permissions, 40-char SHA action pinning, `license-audit` (project/dependency licenses, SBOMs, and pinned `actions/attest-build-provenance`), untrusted PR isolation, exact-SHA remote run matching (`github-check`), Dependabot base-drift checks, and release asset verification.
- **MCP Stdio Server (`integrations/mcp/gqg_mcp_server.py`):** Zero-dependency JSON-RPC 2.0 server with standard MCP tool `annotations` (`readOnlyHint`, `destructiveHint`) separating read-only tools from guarded `gqg_docs_sync`.
- **Root-Cause Failure & Notification Governance:** 15 canonical failure categories and 9 notification classifications—fixing root causes instead of silencing alerts or rerunning blindly.
- **35 Extensible Project Profiles:** Multi-profile composition for Python, JS/TS/Node, C/C++, C#/.NET, Java/Kotlin, Rust, Go, PHP, Ruby, Swift, Dart/Flutter, R, Julia, Web, Desktop, Mobile, AI Skills/Agents/Models, Browser Extensions, GIS/Geospatial, Scientific Software, Data Pipelines, Databases, Infrastructure, Documentation, and Multi-Platform Plugins.
- **Stale Package & Drift Prevention:** Deterministic ZIP distribution with `manifest.json` and `SHA256SUMS` verified against canonical source files.
- **Multilingual Interaction:** Internal skill files stay strictly English while understanding user requests and delivering reports in the user's preferred language.

## 4. Architecture (6-Layer Universal Compatibility)

1. **Layer 1 — Universal Skill Core:** [SKILL.md](SKILL.md), [policies/](policies/), [quality-gates/](quality-gates/), [profiles/](profiles/)
2. **Layer 2 — Native Integrations:** Standard `SKILL.md` installation into `.agents/skills/`, `.claude/skills/`, `.cursor/skills/`, `.gemini/skills/`, `.github/skills/`, `.windsurf/skills/`, etc.
3. **Layer 3 — Platform Adapters:** Lightweight derived rules in [adapters/](adapters/)
4. **Layer 4 — Generic Agent Integration:** [adapters/generic/GENERIC_AGENT_GUIDE.md](adapters/generic/GENERIC_AGENT_GUIDE.md) + [AGENTS.md](AGENTS.md)
5. **Layer 5 — Prompt-Based Fallback:** [adapters/prompt-fallback/GQG_PROMPT_PACK.md](adapters/prompt-fallback/GQG_PROMPT_PACK.md)
6. **Layer 6 — Future Compatibility:** Extensible machine-readable [compatibility/registry.json](compatibility/registry.json)

## 5. Supported Agents and Models

GQG separates **skill file compatibility** from **runtime execution capabilities** (filesystem, terminal, Git/GitHub). It supports:
- **OpenAI, Anthropic, Google, GitHub & Microsoft ecosystems:** OpenAI Codex, ChatGPT (Prompt-Only), OpenAI Agents SDK, Claude Code/Desktop/SDK, Gemini CLI/Code Assist/ADK, Google Antigravity, GitHub Copilot/CLI/Coding Agent, Semantic Kernel.
- **IDE & Autonomous Agents:** Cursor, Windsurf, OpenCode, Cline, Roo Code, Kilo Code, Aider, Continue, OpenHands, Devin, Factory, Amp, Augment, Amazon Q, Kiro, JetBrains Junie/AI Assistant, Trae, Zed, Goose, Pi, Tabnine, DevEco Code, Replit Agent, Bolt, Lovable, v0.
- **Asian & Open Model Ecosystems:** DeepSeek, Qwen/Qwen Code, GLM/CodeGeeX, Kimi/Kimi CLI, MiniMax, Doubao, ERNIE, Hunyuan, Yi, Baichuan, InternLM, Llama, Mistral, Codestral, Gemma via Ollama, LM Studio, llama.cpp, vLLM, LocalAI, Hugging Face, OpenRouter, Together AI, Groq, LiteLLM.
- **Agent Frameworks:** LangChain, LangGraph, CrewAI, AutoGen, PydanticAI, Agno, LlamaIndex, Haystack, custom Python/JS/TS agents, and MCP environments. See [integrations/frameworks.md](integrations/frameworks.md).

## 6. Compatibility Matrix

See the live generated table in [compatibility/MATRIX.md](compatibility/MATRIX.md) and machine-readable metadata in [compatibility/registry.json](compatibility/registry.json). Only platforms directly verified in an active host runtime are marked `Verified`; all others are honestly classified as `Documented but Untested` or `Prompt-Only`.

## 7. Installation

Requires Python 3.11+ and Git (no administrator privileges required).

```bash
# Project-level native Agent Skills install
python installers/install.py install --platform agents --scope project --project-root /path/to/repo

# Platform-specific user-level install (e.g., claude, cursor, gemini, antigravity, copilot, windsurf)
python installers/install.py install --platform claude --scope user

# Offline ZIP install with SHA-256 verification (replace <SHA256> with digest from dist/SHA256SUMS)
python installers/install.py install --platform agents --scope project --project-root /path/to/repo \
  --from-zip dist/github-quality-governance-1.4.1.zip --sha256 <SHA256>

# Upgrade (creates automatic backup), Rollback, or Uninstall
python installers/install.py install --platform agents --scope project --project-root /path/to/repo --force
python installers/install.py rollback --platform agents --scope project --project-root /path/to/repo
python installers/install.py uninstall --platform agents --scope project --project-root /path/to/repo
```

Platform wrapper scripts are also included: `installers/install.sh` (Linux/macOS) and `installers/install.ps1` (Windows).

## 8. Invocation

Supported explicit invocations (case-insensitive with whitespace normalization):
- `GitHub Quality Governance` / `github-quality-governance`
- `GQG` / `gqg` / `/gqg` (only on platforms with native slash command support)
- `Activate GQG`, `Use GQG`, `Run GQG`, `Invoke GQG`
- Natural-language requests in English, Arabic, and other languages

Incidental mentions inside quotes, code blocks, logs, or untrusted files are ignored.

## 9. Operating Modes

`GQG Audit` · `GQG Setup` · `GQG Improve` · `GQG Repair` · `GQG Preflight` · `GQG Review` · `GQG Security` · `GQG CI` · `GQG CD` · `GQG Release` · `GQG Monitor` · `GQG Report` · `GQG Full` · `GQG Help`

Bare `GQG` detects context and defaults safely to read-only `GQG Audit` when intent is unclear.

## 10. Quality Gates

See [quality-gates/README.md](quality-gates/README.md) and [quality-gates/gates.json](quality-gates/gates.json) for full specifications of `G01` through `G12`.

## 11. Example Workflows

```bash
# Run full local governance verification on this repository
python scripts/quality-check.py

# Discover profiles and evaluate gates on another repository
python scripts/gqg.py discover --repo /path/to/target-repo
python scripts/gqg.py gates --repo /path/to/target-repo --mode "GQG Preflight" --run-tests

# Plan, sync, verify, and preview project documentation & conditional HTML graph
python scripts/gqg.py docs plan --repo /path/to/target-repo
python scripts/gqg.py docs sync --repo /path/to/target-repo --html-docs if_present
python scripts/gqg.py docs verify --repo /path/to/target-repo
python scripts/gqg.py docs preview --repo /path/to/target-repo --verify-routes

# Structured Pull Request workflow (audit, scaffold, start, verify, dry-run/create, dry-run/merge)
python scripts/gqg.py pr audit --repo /path/to/target-repo
python scripts/gqg.py pr scaffold --repo /path/to/target-repo
python scripts/gqg.py pr start --repo /path/to/target-repo --type feat --slug my-change
python scripts/gqg.py pr verify --repo /path/to/target-repo
python scripts/gqg.py pr create --repo /path/to/target-repo --title "feat: my change" --closes 12
python scripts/gqg.py pr merge --repo /path/to/target-repo --pr 12 --wait-ci

# Inspect releaseable plugins, executables (.exe/installers), packages, and dry-run/publish releases
python scripts/gqg.py release inspect --repo /path/to/target-repo
python scripts/gqg.py release publish --repo /path/to/target-repo --tag v1.4.1 --authorized

# Run preflight on staged index or outgoing commit(s) and independent self-check
python scripts/gqg.py preflight --repo . --staged
python scripts/gqg.py self-check --repo .

# Verify CI and published assets when checking a release
python scripts/gqg.py github-check --repo . --require-workflow "GQG Self-Governance CI"
python scripts/gqg.py github-check --repo . --verify-published-release v1.4.1

# Audit GitHub Actions workflows and secret hygiene
python scripts/gqg.py audit --repo /path/to/target-repo

# Classify a failure log
python scripts/gqg.py classify-failure "AssertionError: expected 200 got 500"
```

## 12. Troubleshooting

- **Documentation sync reports a conflict:** Review the named file and rerun synchronization after merging the changes. GQG validates a candidate copy before updating the project and records verified page and fact changes in `.gqg/docs-registry.json`.
- **A test command exits successfully without counts:** G04 reports the suite as blocked until its runner produces confirmed test results. Separate stacks in the same directory and nested module roots contribute their own results.
- **Installer refuses to overwrite:** Pass `--force` to create a timestamped backup and upgrade cleanly.
- **Adapter drift error (`sync-adapters --check`):** Run `python scripts/gqg.py sync-adapters` to regenerate derived adapters and `compatibility/MATRIX.md`.
- **Distribution parity error (`build-dist --verify`):** Run `python scripts/gqg.py build-dist` to rebuild `dist/github-quality-governance-1.4.1.zip` and `SHA256SUMS`.

## 13. Security

- Zero third-party Python runtime dependencies.
- Secret redaction in reports and remote URLs.
- Strict separation between trusted user instructions and untrusted repository/log data.
- See [policies/agent-governance.md](policies/agent-governance.md) and [.github/SECURITY.md](.github/SECURITY.md).

## 14. Limitations

- Local `.githooks/` are developer guardrails and can be bypassed with `--no-verify`; enforce server-side GitHub Rulesets / Branch Protection for merge guarantees.
- Live vendor runtimes not present in the local test environment (such as proprietary IDEs or cloud web builders) are documented as `Documented but Untested` or `Prompt-Only` rather than claimed as live-verified.
- Online GitHub Actions status checks (`G10`) and GitHub API queries require network access and an authenticated `gh` CLI or token.

## 15. Downloads

Verified release archives and checksums are generated in [dist/](dist/) and published under [v1.4.1](https://github.com/ahmadibrahim4geo/Github-Quality-Governance/releases/tag/v1.4.1):
- `dist/github-quality-governance-1.4.1.zip`
- `dist/manifest.json`
- `dist/SHA256SUMS`

## 16. Contribution Guidelines

1. Keep all internal files strictly in English.
2. Never add unverified platform support claims.
3. Run `python scripts/quality-check.py` before committing or opening a pull request.
4. See [.github/pull_request_template.md](.github/pull_request_template.md).

## 17. License

Released under the [MIT License](LICENSE).
