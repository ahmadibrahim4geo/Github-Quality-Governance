#!/usr/bin/env python3
"""
GitHub Quality Governance (GQG) - Zero-Dependency Stdio MCP Server.

Implements JSON-RPC 2.0 over stdio for Model Context Protocol (MCP) hosts:
- Read-only tools: gqg_discover, gqg_audit, gqg_docs_plan, gqg_docs_verify, gqg_gates, gqg_classify_failure
- Mutating tool (requires confirm=true): gqg_docs_sync
- Resources: SKILL.md, gates.json, profiles.json, registry.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gqg  # noqa: E402
import gqg_docs  # noqa: E402


PROTOCOL_VERSION = "2024-11-05"

READ_ONLY_ANNOTATIONS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
MUTATING_ANNOTATIONS = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "gqg_discover",
        "description": "Read-only repository discovery: Git baseline, detected profiles, and tool probes.",
        "annotations": READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {"repo": {"type": "string", "description": "Path to repository"}},
            "required": ["repo"],
        },
    },
    {
        "name": "gqg_audit",
        "description": "Read-only security, secret, prompt-injection, and GitHub Actions workflow audit.",
        "annotations": READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {"repo": {"type": "string"}},
            "required": ["repo"],
        },
    },
    {
        "name": "gqg_docs_plan",
        "description": "Read-only documentation & multi-level HTML graph discovery and sync plan.",
        "annotations": READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {"repo": {"type": "string"}},
            "required": ["repo"],
        },
    },
    {
        "name": "gqg_docs_verify",
        "description": "Read-only verification of README, index.html, linked HTML graph, fragments, case sensitivity, and translations.",
        "annotations": READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {"repo": {"type": "string"}},
            "required": ["repo"],
        },
    },
    {
        "name": "gqg_docs_sync",
        "description": "Mutating documentation sync across README, landing index.html, and linked pages (requires confirm=true).",
        "annotations": MUTATING_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string"},
                "confirm": {"type": "boolean", "description": "Explicit authorization required to write documentation updates."},
            },
            "required": ["repo", "confirm"],
        },
    },
    {
        "name": "gqg_gates",
        "description": "Read-only G01-G12 quality gate evaluation.",
        "annotations": READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string"},
                "mode": {"type": "string", "default": "GQG Audit"},
                "run_tests": {"type": "boolean", "default": False},
            },
            "required": ["repo"],
        },
    },
    {
        "name": "gqg_classify_failure",
        "description": "Classify failure log excerpt into the 15 canonical GQG root-cause categories.",
        "annotations": READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {"log_text": {"type": "string"}},
            "required": ["log_text"],
        },
    },
]

RESOURCES: List[Dict[str, str]] = [
    {"uri": "gqg://skill/core", "name": "SKILL.md", "mimeType": "text/markdown", "rel": "SKILL.md"},
    {"uri": "gqg://gates/spec", "name": "Quality Gates G01-G12", "mimeType": "application/json", "rel": "quality-gates/gates.json"},
    {"uri": "gqg://modes/contracts", "name": "Operating Mode Contracts", "mimeType": "application/json", "rel": "modes/contracts.json"},
    {"uri": "gqg://profiles/spec", "name": "Project Profiles", "mimeType": "application/json", "rel": "profiles/profiles.json"},
    {"uri": "gqg://compatibility/registry", "name": "Compatibility Registry", "mimeType": "application/json", "rel": "compatibility/registry.json"},
]


def _handle_tool_call(name: str, arguments: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    if name == "gqg_discover":
        res = gqg.discover_project(Path(arguments["repo"]).resolve(), SKILL_ROOT)
        return res, False
    if name == "gqg_audit":
        repo = Path(arguments["repo"]).resolve()
        profiles_cfg = gqg.read_json(SKILL_ROOT / "profiles" / "profiles.json")
        sec = gqg.scan_secrets_and_injections(repo, profiles_cfg["ignore_directories"])
        wf = gqg.audit_github_workflows(repo)
        return {"security": sec, "github_actions": wf}, False
    if name == "gqg_docs_plan":
        repo = Path(arguments["repo"]).resolve()
        plan = gqg_docs.plan_docs_sync(repo, skill_root=SKILL_ROOT)
        out = {k: v for k, v in plan.items() if k != "candidate_files"}
        out["candidate_paths"] = sorted(plan["candidate_files"].keys())
        return out, False
    if name == "gqg_docs_verify":
        repo = Path(arguments["repo"]).resolve()
        return gqg_docs.verify_docs(repo, skill_root=SKILL_ROOT), False
    if name == "gqg_docs_sync":
        if arguments.get("confirm") is not True:
            return {"error": "Refused mutating operation gqg_docs_sync without explicit confirm=true."}, True
        repo = Path(arguments["repo"]).resolve()
        return gqg_docs.sync_docs(repo, skill_root=SKILL_ROOT), False
    if name == "gqg_gates":
        repo = Path(arguments["repo"]).resolve()
        return gqg.evaluate_gates(
            repo,
            SKILL_ROOT,
            mode=str(arguments.get("mode", "GQG Audit")),
            run_tests=bool(arguments.get("run_tests", False)),
        ), False
    if name == "gqg_classify_failure":
        return gqg.classify_failure(str(arguments.get("log_text", ""))), False
    return {"error": f"Unknown tool: {name}"}, True


def handle_request(req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Process one JSON-RPC 2.0 MCP message and return response dict (or None for notifications)."""
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "notifications/initialized" or req_id is None:
        return None

    if method == "initialize":
        version = gqg.get_gqg_version(SKILL_ROOT)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}, "resources": {}},
                "serverInfo": {"name": "github-quality-governance", "version": version},
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tname = str(params.get("name", ""))
        targs = params.get("arguments") or {}
        try:
            payload, is_err = _handle_tool_call(tname, targs)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                    "isError": is_err,
                },
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            }

    if method == "resources/list":
        res_list = [{"uri": r["uri"], "name": r["name"], "mimeType": r["mimeType"]} for r in RESOURCES]
        return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": res_list}}

    if method == "resources/read":
        uri = str(params.get("uri", ""))
        match = next((r for r in RESOURCES if r["uri"] == uri), None)
        if not match:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": f"Unknown resource URI: {uri}"}}
        text = (SKILL_ROOT / match["rel"]).read_text(encoding="utf-8")
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"contents": [{"uri": uri, "mimeType": match["mimeType"], "text": text}]},
        }

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def main() -> int:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
