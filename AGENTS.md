# AGENTS.md — GitHub Quality Governance (GQG)

This repository is the canonical source for the **GitHub Quality Governance (GQG)** universal agent skill (`github-quality-governance`, `V1.0.0`).

## Repository Principles

- **Philosophy:** *Validate Locally. Integrate Safely. Deliver Reliably.*
- **Language Policy:** All internal skill files—including `SKILL.md`, `AGENTS.md`, `README.md`, policies, code, comments, schemas, templates, installers, tests, and release notes—MUST be written strictly in English. By explicit maintainer authorization, the public showcase website under `docs/` may provide a bilingual Arabic/English interface (`RTL`/`LTR`) while keeping internal skill artifacts strictly English. User interactions and reports delivered to the user may use the user's preferred language.
- **Single Source of Truth:** `SKILL.md`, `VERSION`, `quality-gates/gates.json`, `profiles/profiles.json`, and `compatibility/registry.json` are canonical sources. Derived files (`compatibility/MATRIX.md`, `adapters/*`, `dist/*`) must remain synchronized and verified via `scripts/gqg.py`.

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
