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


if __name__ == "__main__":
    unittest.main()
