# Compatibility Registry Guide

GQG separates **skill file compatibility** from **full execution compatibility**:

- A platform can only run full GQG local pre-push validation, Git inspection, and GitHub Actions audits when its host harness provides **filesystem**, **terminal/shell**, and **Git/GitHub** capabilities.
- Base model tool-calling support (e.g., OpenAI, DeepSeek, Qwen, GLM, Kimi, Llama APIs) does **not** automatically grant native `SKILL.md` discovery or filesystem access—those come from the host agent or IDE.
- Every entry in [registry.json](registry.json) is classified strictly by observed evidence:
  - `Native — Verified`
  - `Adapter — Verified`
  - `Generic — Verified`
  - `Prompt-Only`
  - `Experimental`
  - `Documented but Untested`
  - `Unsupported`

Run `python scripts/gqg.py sync-adapters` to regenerate [MATRIX.md](MATRIX.md) from `registry.json`.
