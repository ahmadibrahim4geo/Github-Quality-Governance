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


if __name__ == "__main__":
    unittest.main()
