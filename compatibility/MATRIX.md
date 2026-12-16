# GQG Compatibility Matrix

Generated from `compatibility/registry.json` (Version `1.1.0`, Updated `2026-12-16`).

> **Honesty Rule:** Only platforms verified directly in an actual host runtime carry `Verified`. Platforms whose official docs and paths are integrated without live execution in that vendor binary are labeled `Documented but Untested` or `Prompt-Only`.

| Platform / Ecosystem | Category | Integration Method | Native Skill | Tools / FS / Term / Git | Classification |
|---|---|---|---|---|---|
| Google Antigravity | Google | Native Agent Skills (SKILL.md) | Yes | Y/Y/Y/Y | **Native — Verified** |
| Generic Agent (Filesystem + Terminal) | Generic | Layer 4 Generic Agent Guide + AGENTS.md + scripts/gqg.py | No | Y/Y/Y/Y | **Generic — Verified** |
| GQG Python Skill Loader (Custom Python Agents) | Framework | Zero-dependency Python loader (integrations/python/gqg_skill_loader.py) + subprocess/tool binding | No | Y/Y/Y/Y | **Adapter — Verified** |
| GQG Node.js ESM Skill Loader (Custom JS/TS Agents) | Framework | Zero-dependency ESM loader (integrations/js/gqg-skill-loader.mjs) | No | Y/Y/Y/Y | **Adapter — Verified** |
| GQG MCP Stdio Server (integrations/mcp/gqg_mcp_server.py) | MCP | Zero-dependency Python stdio MCP server exposing read-only and guarded sync tools/resources | No | Y/Y/Y/Y | **Adapter — Verified** |
| Third-Party Frameworks & MCP Hosts (LangChain, LangGraph, CrewAI, AutoGen, PydanticAI, Agno, LlamaIndex, Haystack, External MCP Hosts) | Framework | Python/ESM loader patterns + MCP stdio server (integrations/mcp/gqg_mcp_server.py) | No | Y/Y/Y/Y | **Documented but Untested** |
| OpenAI Codex (CLI / IDE / Cloud) | OpenAI | Native Agent Skills (.agents/skills/github-quality-governance/) + AGENTS.md | Yes | Y/Y/Y/Y | **Documented but Untested** |
| ChatGPT / OpenAI Agents SDK / OpenAI API Agents | OpenAI | Layer 5 Prompt-Based Fallback (ChatGPT) or Python loader + tool bindings (Agents SDK) | No | N/N/N/N | **Prompt-Only** |
| Claude Code | Anthropic | Native Agent Skills (.claude/skills/github-quality-governance/) + CLAUDE.md + slash command adapter | Yes | Y/Y/Y/Y | **Documented but Untested** |
| Claude Desktop / Claude Agent SDK / Claude API Agents | Anthropic | Native Skills ZIP upload (Claude Desktop) or Python/TS Agent SDK loader | Yes | Y/Y/N/N | **Documented but Untested** |
| Gemini CLI & Gemini Code Assist | Google | Native Agent Skills (.gemini/skills/ or .agents/skills/) + GEMINI.md adapter | Yes | Y/Y/Y/Y | **Documented but Untested** |
| Google Agent Development Kit (ADK) & Gemini API Agents | Google | Python/JS loader + SKILL.md instruction injection + shell/git function tools | No | Y/Y/Y/Y | **Documented but Untested** |
| GitHub Copilot / Copilot CLI / Copilot Coding Agent / VS Code Agents | GitHub & Microsoft | Native .github/skills/ or .agents/skills/ + .github/copilot-instructions.md + .github/prompts/gqg.prompt.md | Yes | Y/Y/Y/Y | **Documented but Untested** |
| Microsoft Foundry Agents / Microsoft Agent Framework / Semantic Kernel | GitHub & Microsoft | Python/C#/JS system prompt + tool plugin wrapping scripts/gqg.py | No | Y/Y/Y/Y | **Documented but Untested** |
| Cursor | IDE & Autonomous Agents | Native .cursor/skills/ or .agents/skills/ + .cursor/rules/gqg.mdc adapter | Yes | Y/Y/Y/Y | **Documented but Untested** |
| Windsurf | IDE & Autonomous Agents | Native .windsurf/skills/ or .agents/skills/ + .windsurf/rules/gqg.md adapter | Yes | Y/Y/Y/Y | **Documented but Untested** |
| OpenCode CLI | IDE & Autonomous Agents | Native project skill discovery and skill tool | Yes | Y/Y/Y/Y | **Native — Verified** |
| Cline / Roo Code / Kilo Code / Goose | IDE & Autonomous Agents | Native skills directory (.cline/skills, .roo/skills, .kilocode/skills, .goose/skills) + rule adapters | Yes | Y/Y/Y/Y | **Documented but Untested** |
| Aider & Continue | IDE & Autonomous Agents | Layer 3 Adapter (CONVENTIONS.md / .aider.conf.yml / .continuerules / AGENTS.md) | No | Y/Y/Y/Y | **Documented but Untested** |
| OpenHands / Devin / Factory / Amp / Augment Code / Amazon Q / Kiro / JetBrains Junie & AI Assistant / Trae / Zed / Pi / Tabnine / DevEco Code | IDE & Autonomous Agents | AGENTS.md + .agents/skills/ + tool-specific adapters (.kiro/steering, .amazonq/rules, .junie/guidelines.md) | Yes | Y/Y/Y/Y | **Documented but Untested** |
| Replit Agent / Bolt / Lovable / v0 | Cloud App Builders | Layer 4 (Replit Agent with shell/git) or Layer 5 Prompt-Based Fallback (Bolt, Lovable, v0) | No | Y/Y/N/N | **Prompt-Only** |
| Qwen Code / Kimi CLI / DeepSeek Agent Harnesses / Zhipu GLM & CodeGeeX / Trae / Doubao / ERNIE / Hunyuan / MiniMax / Yi / Baichuan / InternLM | Asian & Multilingual Ecosystems | Native SKILL.md (Qwen Code, Kimi CLI, Trae) or Layer 4/5 via OpenAI-compatible agent harness | Yes | Y/Y/Y/Y | **Documented but Untested** |
| Ollama / LM Studio / llama.cpp / vLLM / LocalAI / Hugging Face / OpenRouter / Together AI / Groq / LiteLLM / OpenAI-Compatible APIs | Model Runtimes & Providers | Layer 5 Prompt-Based Fallback (standalone chat) or Layer 1+4 via local coding agent (Aider, OpenCode, Cline, Continue, custom Python/JS agent) | No | N/N/N/N | **Prompt-Only** |
