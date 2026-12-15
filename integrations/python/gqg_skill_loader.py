"""
Zero-dependency Python loader and invocation router for GitHub Quality Governance (GQG).

Designed for LangChain, LangGraph, CrewAI, AutoGen, PydanticAI, Agno, LlamaIndex,
Haystack, OpenAI Agents SDK, Anthropic Agent SDK, Google ADK, Semantic Kernel,
and custom Python agents.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional


DEFAULT_SKILL_ROOT = Path(__file__).resolve().parent.parent.parent


class GQGSkillLoader:
    """Loads SKILL.md progressively and exposes deterministic GQG operations."""

    def __init__(self, skill_root: Optional[Path] = None) -> None:
        self.skill_root = (skill_root or DEFAULT_SKILL_ROOT).resolve()
        self.cli_path = self.skill_root / "scripts" / "gqg.py"

    def get_core_instructions(self) -> str:
        return (self.skill_root / "SKILL.md").read_text(encoding="utf-8")

    def get_policy(self, policy_name: str) -> str:
        safe_name = Path(policy_name).name
        return (self.skill_root / "policies" / safe_name).read_text(encoding="utf-8")

    def parse_invocation(
        self,
        prompt: str,
        source_type: str = "user_prompt",
        supports_slash: bool = False,
    ) -> Dict[str, Any]:
        cmd = [
            sys.executable,
            str(self.cli_path),
            "--skill-root",
            str(self.skill_root),
            "invoke",
            prompt,
            "--source-type",
            source_type,
        ]
        if not supports_slash:
            cmd.append("--no-slash")
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        return json.loads(proc.stdout)

    def run_gates(self, repo_path: Path, mode: str = "GQG Audit", run_tests: bool = False) -> Dict[str, Any]:
        cmd = [
            sys.executable,
            str(self.cli_path),
            "--skill-root",
            str(self.skill_root),
            "gates",
            "--repo",
            str(repo_path),
            "--mode",
            mode,
        ]
        if run_tests:
            cmd.append("--run-tests")
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        return json.loads(proc.stdout)
