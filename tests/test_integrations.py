import json
import shutil
import subprocess
import unittest
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "integrations" / "python"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from gqg_skill_loader import GQGSkillLoader  # noqa: E402
import gqg  # noqa: E402


class TestIntegrations(unittest.TestCase):
    def test_adapters_and_matrix_in_sync(self) -> None:
        res = gqg.sync_adapters(REPO_ROOT, check_only=True)
        self.assertTrue(res["in_sync"], f"Out-of-sync adapters: {res['drifted']}")

    def test_python_skill_loader(self) -> None:
        loader = GQGSkillLoader(REPO_ROOT)
        core = loader.get_core_instructions()
        self.assertIn("Validate Locally. Integrate Safely. Deliver Reliably.", core)
        decision = loader.parse_invocation("Run GQG security audit", supports_slash=False)
        self.assertTrue(decision["activated"])
        self.assertEqual(decision["mode"], "GQG Security")

        blocked_slash = loader.parse_invocation("/gqg", supports_slash=False)
        self.assertFalse(blocked_slash["activated"])

    def test_node_esm_loader(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js not available in PATH")
        script = (
            "import { loadCoreInstructions, parseInvocation } from './integrations/js/gqg-skill-loader.mjs';"
            "const core = loadCoreInstructions();"
            "const inv = parseInvocation('Use GQG preflight');"
            "const bad = parseInvocation('\"GQG\"');"
            "console.log(JSON.stringify({ hasTitle: core.includes('GitHub Quality Governance'), inv, bad }));"
        )
        proc = subprocess.run(
            [node, "--input-type=module", "-e", script],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertTrue(data["hasTitle"])
        self.assertTrue(data["inv"]["activated"])
        self.assertEqual(data["inv"]["mode"], "GQG Preflight")
        self.assertFalse(data["bad"]["activated"])

    def test_mcp_stdio_server_handshake_tools_and_resources(self) -> None:
        server_script = REPO_ROOT / "integrations" / "mcp" / "gqg_mcp_server.py"
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "gqg_discover", "arguments": {"repo": str(REPO_ROOT)}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "gqg_docs_sync", "arguments": {"repo": str(REPO_ROOT), "confirm": False}}},
            {"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": "gqg://gates/spec"}},
        ]
        stdin_payload = "\n".join(json.dumps(r) for r in requests) + "\n"
        proc = subprocess.run(
            [sys.executable, str(server_script)],
            input=stdin_payload,
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        by_id = {r["id"]: r for r in responses}
        self.assertEqual(by_id[1]["result"]["serverInfo"]["name"], "github-quality-governance")
        tool_by_name = {t["name"]: t for t in by_id[2]["result"]["tools"]}
        self.assertTrue({"gqg_discover", "gqg_audit", "gqg_docs_plan", "gqg_docs_verify", "gqg_docs_sync", "gqg_gates"}.issubset(tool_by_name))
        self.assertTrue(tool_by_name["gqg_docs_verify"]["annotations"]["readOnlyHint"])
        self.assertFalse(tool_by_name["gqg_docs_sync"]["annotations"]["readOnlyHint"])
        disc_payload = json.loads(by_id[3]["result"]["content"][0]["text"])
        self.assertIn("ai-skill", disc_payload["detected_profiles"])
        # Mutating tool gqg_docs_sync must be refused when confirm != true
        self.assertTrue(by_id[4]["result"]["isError"])
        # Resource read returns 12 gates JSON
        gates_json = json.loads(by_id[5]["result"]["contents"][0]["text"])
        self.assertEqual(len(gates_json["gates"]), 12)


if __name__ == "__main__":
    unittest.main()
