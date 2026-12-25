# AGENTS.md — GitHub Quality Governance (GQG)

This repository is the canonical source for the **GitHub Quality Governance (GQG)** universal agent skill (`github-quality-governance`, `V1.4.0`).

## Repository Principles

- **Philosophy:** *Validate Locally. Integrate Safely. Deliver Reliably.*
- **Language Policy:** All internal skill files—including `SKILL.md`, `AGENTS.md`, `README.md`, policies, code, comments, schemas, templates, installers, tests, and release notes—MUST be written strictly in English. By explicit maintainer authorization, the public showcase website under `docs/` and public repository companion `README.ar.md` may provide bilingual Arabic/English interfaces (`RTL`/`LTR`) while keeping internal skill artifacts strictly English. User interactions and reports delivered to the user may use the user's preferred language.
- **Permanent Documentation Rule:** Every development task (in this repository and in any target project managed by GQG) MUST automatically inspect and update `README.md` (and any configured translations). When the project contains HTML documentation, a static site generator, GitHub Pages, or explicit `html_docs=always` configuration, GQG MUST inspect, update, and verify landing `index.html`, all linked multi-level HTML pages, assets, and supported translations while protecting any live web-app `index.html`. When a target project has no HTML documentation and does not require it, HTML landing generation is cleanly skipped (`NOT APPLICABLE`).
- **Smart Release & Artifact Governance:** Before releasing, automatically discover and verify all releaseable targets—plugins, extensions, standalone editions, desktop executables (`.exe`/installers), packages, and distribution archives—against the latest version, latest source edits, binary headers, and `SHA256SUMS`; create or update GitHub Releases only after `G09`+`G10` PASS and explicit user authorization, followed by `G12` post-release verification.
- **Structured PR Workflow (`pr_first`):** Follow `Issue -> Branch -> Local Gate -> Evidence-Bound PR -> Remote CI (G10) -> Clean Merge -> Branch Cleanup` via `python scripts/gqg.py pr <audit|scaffold|start|verify|create|merge>` unless direct `main` pushes are explicitly authorized in `.gqg.json` or `AGENTS.md`.
- **Single Source of Truth:** `SKILL.md`, `VERSION`, `modes/contracts.json`, `quality-gates/gates.json`, `profiles/profiles.json`, and `compatibility/registry.json` are canonical sources. Derived files (`compatibility/MATRIX.md`, `adapters/*`, `.claude-plugin/*`, `.cursor-plugin/*`, `gemini-extension.json`, `agents/openai.yaml`, `.mcp.json`, `dist/*`) must remain synchronized and verified via `scripts/gqg.py`.

## Self-Governance Commands

Run these deterministic local checks before committing or pushing changes to this repository:

```bash
python scripts/quality-check.py
```

Or run targeted checks:

```bash
python scripts/gqg.py validate-skill --strict
python scripts/gqg.py sync-adapters --check
python -m unittest discover -s tests -p "test_*.py" -v
python scripts/gqg.py build-dist --verify
```

## Mandatory Rules for Any Agent Working in This Repo

1. Never weaken tests, skip gates, or use `--no-verify` or `continue-on-error` on required checks.
2. Never claim a platform is `Native — Verified` or `Adapter — Verified` without observed verification evidence recorded in `compatibility/registry.json`.
3. Never commit secrets, temporary test artifacts, or unverified `dist/` archives.
4. Keep `VERSION`, `SKILL.md` metadata version, `CHANGELOG.md`, `compatibility/registry.json`, and `dist/` checksums strictly synchronized.
