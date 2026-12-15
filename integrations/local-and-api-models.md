# Local & OpenAI-Compatible Model Runtimes

GQG is **model-agnostic** and requires **no proprietary API key or paid subscription**.

## Supported Runtimes & Model Families

- **Local & Self-Hosted Runtimes:** Ollama, LM Studio, llama.cpp, vLLM, LocalAI.
- **API & Multi-Provider Gateways:** OpenRouter, Together AI, Groq, LiteLLM, Hugging Face Inference, and any OpenAI-compatible `/v1/chat/completions` endpoint.
- **Model Families:** GPT, Claude, Gemini, DeepSeek, Qwen, GLM (Zhipu AI), Kimi (Moonshot AI), MiniMax, Doubao, ERNIE, Hunyuan, Yi, Baichuan, InternLM, Llama, Mistral, Codestral, Gemma.

## Base Model vs. Host Harness Distinction

Tool-calling support inside a base model API does **not** automatically provide Agent Skills discovery, filesystem editing, or Git execution:
- **With an Agent Harness** (e.g., Aider, OpenCode, Cline, Roo Code, Continue, Qwen Code, Kimi CLI, custom Python/JS agent): load `SKILL.md` + run `scripts/gqg.py` locally.
- **Without a Harness** (raw model chat UI / API playground): use `adapters/prompt-fallback/GQG_PROMPT_PACK.md` and declare advisory-only limits.

## Context Budget Guidance for Small Local Models

Load only `SKILL.md` (~4 KB) initially. Load specific `policies/*.md` or `quality-gates/gates.json` entries on demand using progressive disclosure, and run deterministic Python scripts (`scripts/gqg.py`) instead of asking the model to manually parse large repositories.
