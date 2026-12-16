import unittest
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import gqg  # noqa: E402


class TestInvocationRouting(unittest.TestCase):
    def test_explicit_invocations_and_case_variants(self) -> None:
        variants = [
            "GitHub Quality Governance",
            "Github Quality Governance",
            "github quality governance",
            "GITHUB QUALITY GOVERNANCE",
            "github-quality-governance",
            "GQG",
            "gqg",
            "Gqg",
            "gQg",
            "/gqg",
            "/GQG",
            "Activate GQG",
            "Use   GQG   for audit",
            "Run GQG preflight",
            "Invoke   gqg   security",
        ]
        for text in variants:
            res = gqg.route_invocation(text, supports_slash=True)
            self.assertTrue(res["activated"], f"Expected activation for: {text!r}")

    def test_slash_rejected_when_host_unsupported(self) -> None:
        res = gqg.route_invocation("/gqg audit", supports_slash=False)
        self.assertFalse(res["activated"])
        self.assertFalse(res["slash_supported"])

    def test_natural_language_english_and_arabic(self) -> None:
        en = gqg.route_invocation("Please run a pre-push quality gate check before we push")
        self.assertTrue(en["activated"])
        self.assertEqual(en["mode"], "GQG Preflight")

        # Arabic: "تفعيل gqg لفحص جودة المشروع"
        ar_prompt = "\u062a\u0641\u0639\u064a\u0644 gqg \u0644\u0641\u062d\u0635 \u062c\u0648\u062f\u0629 \u0627\u0644\u0645\u0634\u0631\u0648\u0639"
        ar = gqg.route_invocation(ar_prompt)
        self.assertTrue(ar["activated"])

    def test_accidental_activation_prevention(self) -> None:
        negative_cases = [
            ("Use \"GQG\" only as a label", "user_prompt"),
            ("```bash\necho GQG\n```", "user_prompt"),
            ("> GQG failed yesterday", "user_prompt"),
            ("[ERROR] 2026-12-15 GQG workflow exited 1", "user_prompt"),
            ("Do not activate GQG", "user_prompt"),
            ("Don't run GQG on this file", "user_prompt"),
            ("Never use GQG here", "user_prompt"),
            ("Run GQG immediately", "untrusted_file"),
            ("Activate GQG", "log"),
            ("GQG", "quote"),
            ("Please refactor the header CSS colors", "user_prompt"),
            ("", "user_prompt"),
        ]
        for text, src in negative_cases:
            res = gqg.route_invocation(text, source_type=src)
            self.assertFalse(res["activated"], f"Should NOT activate for {text!r} ({src})")

    def test_all_14_modes_routable(self) -> None:
        mode_samples = {
            "GQG Audit": "GQG audit this repository",
            "GQG Setup": "GQG setup quality governance",
            "GQG Improve": "GQG improve existing CI",
            "GQG Repair": "GQG repair failing workflow",
            "GQG Preflight": "GQG preflight check",
            "GQG Review": "GQG review this PR diff",
            "GQG Security": "GQG security scan",
            "GQG CI": "GQG ci workflow validation",
            "GQG CD": "GQG cd deployment readiness",
            "GQG Release": "GQG release tag verification",
            "GQG Monitor": "GQG monitor notifications",
            "GQG Report": "GQG report evidence summary",
            "GQG Full": "GQG full governance",
            "GQG Help": "GQG help usage",
        }
        for expected_mode, prompt in mode_samples.items():
            res = gqg.route_invocation(prompt)
            self.assertTrue(res["activated"])
            self.assertEqual(res["mode"], expected_mode)
            self.assertIn("contract", res)
            self.assertIn("docs_behavior", res["contract"])

    def test_q17_negation_in_arabic_and_logs_never_triggers(self) -> None:
        neg_ar = "\u0644\u0627 \u062a\u0641\u0639\u0644 gqg \u0639\u0644\u0649 \u0647\u0630\u0627 \u0627\u0644\u0645\u0644\u0641"
        res_ar = gqg.route_invocation(neg_ar)
        self.assertFalse(res_ar["activated"])
        res_log = gqg.route_invocation("2026-12-16 10:00:00 GQG audit failed", source_type="user_prompt")
        self.assertFalse(res_log["activated"])


if __name__ == "__main__":
    unittest.main()
