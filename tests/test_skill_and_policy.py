import json
import re
import unittest
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import gqg  # noqa: E402


class TestSkillAndPolicy(unittest.TestCase):
    def test_validate_skill_strict_passes(self) -> None:
        res = gqg.validate_skill(REPO_ROOT, strict=True)
        self.assertTrue(res["valid"], f"Validation errors: {res['errors']}")
        self.assertEqual(res["version"], (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip())

    def test_version_drift_detected_while_historical_versions_preserved(self) -> None:
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp) / "gqg_clone"
            shutil.copytree(REPO_ROOT, clone, ignore=shutil.ignore_patterns(".git", "__pycache__", "dist"))
            agents = clone / "AGENTS.md"
            agents.write_text(agents.read_text(encoding="utf-8").replace(f"V{gqg.get_gqg_version(clone)}", "V0.9.9"), encoding="utf-8")
            res = gqg.validate_skill(clone, strict=True)
            self.assertFalse(res["valid"])
            self.assertTrue(any("AGENTS.md" in err for err in res["errors"]))

    def test_frontmatter_constraints(self) -> None:
        fm, _, errors = gqg.parse_skill_frontmatter(REPO_ROOT / "SKILL.md")
        self.assertEqual(errors, [])
        assert fm is not None
        self.assertEqual(fm["name"], "github-quality-governance")
        self.assertLessEqual(len(fm["name"]), 64)
        self.assertRegex(fm["name"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
        self.assertLessEqual(len(fm["description"]), 1024)
        self.assertLessEqual(len(fm["compatibility"]), 500)

    def test_twelve_gates_and_seven_statuses(self) -> None:
        data = gqg.read_json(REPO_ROOT / "quality-gates" / "gates.json")
        self.assertEqual(len(data["gates"]), 12)
        self.assertEqual(
            set(data["statuses"]),
            {"PASS", "FAIL", "BLOCKED", "NOT RUN", "NOT APPLICABLE", "WARNING", "PENDING VERIFICATION"},
        )
        ids = [g["id"] for g in data["gates"]]
        self.assertEqual(ids, [f"G{i:02d}" for i in range(1, 13)])

    def test_profiles_count_and_generic_present(self) -> None:
        data = gqg.read_json(REPO_ROOT / "profiles" / "profiles.json")
        ids = {p["id"] for p in data["profiles"]}
        self.assertGreaterEqual(len(ids), 35)
        for req in ["generic", "python", "typescript", "rust", "go", "gis", "ai-skill", "multi-platform-plugin"]:
            self.assertIn(req, ids)

    def test_compatibility_registry_classifications_valid(self) -> None:
        reg = gqg.read_json(REPO_ROOT / "compatibility" / "registry.json")
        allowed = set(reg["classifications"])
        for entry in reg["platforms"]:
            self.assertIn(entry["classification"], allowed)
            self.assertIn("capabilities", entry)

    def test_english_only_internal_artifacts(self) -> None:
        arabic_re = re.compile(r"[\u0600-\u06FF]")
        for rel in ["SKILL.md", "AGENTS.md", "LICENSE", "VERSION"]:
            content = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIsNone(arabic_re.search(content), f"Non-English text in {rel}")

    def test_docs_index_supports_arabic_and_english_toggle(self) -> None:
        index_html = (REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        self.assertIn('dir="rtl"', index_html)
        self.assertIn('lang="ar"', index_html)
        self.assertIn("GitHub Quality Governance", index_html)
        self.assertRegex(index_html, re.compile(r"[\u0600-\u06FF]"))


if __name__ == "__main__":
    unittest.main()
