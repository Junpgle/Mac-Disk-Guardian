import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class SkillPackageTests(unittest.TestCase):
    def test_frontmatter_has_required_dsh_fields(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        closing = text.find("\n---\n", 4)
        self.assertNotEqual(closing, -1)
        frontmatter = text[4:closing]
        fields = {}
        for line in frontmatter.splitlines():
            if ":" in line and not line.startswith(" "):
                key, value = line.split(":", 1)
                fields[key.strip()] = value.strip().strip('"')
        self.assertEqual(fields.get("name"), "mac-disk-guardian")
        self.assertTrue(fields.get("description"))
        self.assertLess(len(fields["description"]), 1200)
        self.assertTrue(fields.get("whenToUse"))

    def test_skill_references_and_entrypoint_exist(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue((ROOT / "scripts/disk_guardian.py").is_file())
        self.assertIn("scripts/disk_guardian.py", text)
        references = sorted(set(re.findall(r"references/[a-z-]+\.md", text)))
        self.assertGreaterEqual(len(references), 3)
        for reference in references:
            self.assertTrue((ROOT / reference).is_file(), reference)

    def test_cleanup_plan_cannot_be_applied_without_approval_instructions(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Read-only by default", text)
        self.assertIn("Require approval after the plan is shown", text)
        self.assertIn("--plan-id", text)
        self.assertIn("No unsolicited cleanup", text)
        self.assertIn("protected data", text.lower())

    def test_reconciliation_and_ad_hoc_guardrails_are_present(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("references/reconciliation-playbook.md", text)
        self.assertIn("Cache scan is not full-disk reconciliation", text)
        self.assertIn("Clarify ambiguous wording", text)
        self.assertIn("Batch scope must stay literal", text)
        self.assertIn("Ad-hoc cleanup needs separate exact confirmation", text)
        self.assertIn("Agent state directories such as", text)

        duplicate_ref = (ROOT / "references/duplicates-and-cloud.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("A branch can be pushed to a GitHub fork", duplicate_ref)
        self.assertIn("Agent locations: working copies vs state", duplicate_ref)
        self.assertIn("sandbox_trash", duplicate_ref)
        self.assertIn("OpenCode", duplicate_ref)
        self.assertIn("WorkBuddy", duplicate_ref)

        safety = (ROOT / "references/safety-policy.md").read_text(encoding="utf-8")
        self.assertIn("Clarify deletion vs eviction wording", safety)
        self.assertIn("Recover CloudStorage mistakes carefully", safety)
        self.assertIn("Batch, project and sandbox safeguards", safety)


if __name__ == "__main__":
    unittest.main()
