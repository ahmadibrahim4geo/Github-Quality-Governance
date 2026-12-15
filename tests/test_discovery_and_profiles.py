import tempfile
import unittest
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import gqg  # noqa: E402


class TestDiscoveryAndProfiles(unittest.TestCase):
    def test_empty_repo_falls_back_to_generic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "notes.txt").write_text("hello", encoding="utf-8")
            res = gqg.discover_project(root, REPO_ROOT)
            self.assertEqual(res["detected_profiles"], ["generic"])

    def test_multi_language_monorepo_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
            (root / "package.json").write_text('{"name":"demo-web"}', encoding="utf-8")
            (root / "tsconfig.json").write_text("{}", encoding="utf-8")
            (root / "Cargo.toml").write_text("[package]\nname='core'\n", encoding="utf-8")
            (root / "sample.geojson").write_text('{"type":"FeatureCollection"}', encoding="utf-8")

            res = gqg.discover_project(root, REPO_ROOT)
            profiles = set(res["detected_profiles"])
            self.assertTrue({"python", "javascript", "typescript", "rust", "gis"}.issubset(profiles))

    def test_single_stray_python_file_does_not_misclassify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "go.mod").write_text("module example.com/app\n", encoding="utf-8")
            (root / "helper.py").write_text("print('one helper')\n", encoding="utf-8")
            res = gqg.discover_project(root, REPO_ROOT)
            self.assertIn("go", res["detected_profiles"])
            self.assertNotIn("python", res["detected_profiles"])

    def test_self_discovery_detects_ai_skill(self) -> None:
        res = gqg.discover_project(REPO_ROOT, REPO_ROOT)
        self.assertIn("ai-skill", res["detected_profiles"])
        self.assertIn("ai-agent", res["detected_profiles"])


if __name__ == "__main__":
    unittest.main()
