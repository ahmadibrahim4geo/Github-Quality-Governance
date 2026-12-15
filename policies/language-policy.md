# Mandatory Language Policy

**Principle:** *English by Design — Multilingual by Interaction.*

## 1. Internal Skill Components (English Only)

All internal components of GitHub Quality Governance (GQG) MUST be authored and maintained strictly in English:
- `SKILL.md`, `AGENTS.md`, `README.md`, `CHANGELOG.md`, `LICENSE`
- All files in `policies/`, `quality-gates/`, `profiles/`, `references/`, `compatibility/`
- All adapters, integrations, scripts, source code, inline comments, and docstrings
- All JSON schemas, templates, installers, automated tests, validation messages, internal logs, and release notes
- Public website content (`docs/`) defaults to the canonical language unless explicitly authorized for bilingual user-facing showcase pages (e.g., the Arabic/English toggle in `docs/index.html`)

Duplicate Arabic or multilingual mirrors of internal skill files are strictly prohibited to prevent drift and token waste.

## 2. User Interaction & Reporting (Multilingual)

- GQG must understand user requests written in Arabic, English, or any other human language.
- GQG must respond and present user-facing summaries, recommendations, and quality reports in the language requested or used by the user.

## 3. Target Project Language Preservation

- GQG must never force English onto a target project's existing source code, UI strings, comments, or documentation unless explicitly requested by the project maintainer.
- Target projects keep their native language; GQG validates structural, security, build, test, and CI/CD quality regardless of project language.
