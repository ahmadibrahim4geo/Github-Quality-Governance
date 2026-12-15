# Platform Adapters (Layers 3–5)

Adapters in this directory are lightweight, derived companions to `SKILL.md` (Layer 1). Do not duplicate governance rules manually across adapters; run `python scripts/gqg.py sync-adapters` to regenerate and verify parity.

## Layers

- **Layer 1 (Core):** `../SKILL.md`, `../policies/`, `../quality-gates/`, `../profiles/`
- **Layer 2 (Native Agent Skills):** Installed directly via `installers/install.py` into `.agents/skills/`, `.claude/skills/`, `.cursor/skills/`, `.gemini/skills/`, `.github/skills/`, `.windsurf/skills/`, etc.
- **Layer 3 (Platform Adapters):** Tool-specific rules/commands (`cursor/`, `windsurf/`, `github-copilot/`, `claude/`, `gemini/`, `aider/`, `continue/`, `cline-roo-kilo/`, `kiro/`, `amazon-q/`, `jetbrains/`)
- **Layer 4 (Generic Agent):** [generic/GENERIC_AGENT_GUIDE.md](generic/GENERIC_AGENT_GUIDE.md)
- **Layer 5 (Prompt-Based Fallback):** [prompt-fallback/GQG_PROMPT_PACK.md](prompt-fallback/GQG_PROMPT_PACK.md)
