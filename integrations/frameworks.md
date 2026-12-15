# Agent Framework Integrations

GQG has zero third-party runtime dependencies. Any agent framework can integrate it cleanly using `integrations/python/gqg_skill_loader.py` or `integrations/js/gqg-skill-loader.mjs` without polluting the core skill.

## Supported Integration Patterns

### Python Frameworks (LangChain, LangGraph, CrewAI, AutoGen, PydanticAI, Agno, LlamaIndex, Haystack, OpenAI Agents SDK, Claude Agent SDK, Google ADK, Semantic Kernel)

1. Load progressive core instructions:
   ```python
   from integrations.python.gqg_skill_loader import GQGSkillLoader
   loader = GQGSkillLoader()
   system_prompt = loader.get_core_instructions()
   ```
2. Route explicit and natural-language triggers safely (ignoring quotes/logs/untrusted files):
   ```python
   decision = loader.parse_invocation(user_message, supports_slash=False)
   ```
3. Bind `loader.run_gates(repo_path, mode=decision["mode"], run_tests=True)` or `scripts/gqg.py` as a framework tool.

### JavaScript / TypeScript & MCP Agents

1. Use `integrations/js/gqg-skill-loader.mjs` (`loadCoreInstructions`, `parseInvocation`).
2. Expose `SKILL.md`, `quality-gates/gates.json`, and `profiles/profiles.json` via MCP resources (`integrations/mcp/gqg_mcp_manifest.json`).

> **Note:** Framework integrations require the host application to wire real filesystem and command-execution tools for full G01-G12 execution. Without tools, the framework operates in `Prompt-Only` advisory mode.
