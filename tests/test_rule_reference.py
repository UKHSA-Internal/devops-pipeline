import sys
import unittest

from helpers import REPO_ROOT, load_script

CHECKER_DIRECTORY = REPO_ROOT / "packages" / "settings-checker"
sys.path.insert(0, str(CHECKER_DIRECTORY))

import rules as RULES  # noqa: E402

GENERATOR = load_script(CHECKER_DIRECTORY / "generate_rule_reference.py", "generate_rule_reference")
PAGE = REPO_ROOT / "docs" / "settings-rules.md"


class RuleReferenceTests(unittest.TestCase):
    def test_every_rule_has_a_summary_and_a_reason(self):
        for item in RULES.RULES:
            with self.subTest(rule=item.id):
                self.assertTrue(item.summary.strip())
                self.assertTrue(item.why.strip())

    def test_page_is_up_to_date(self):
        self.assertEqual(
            PAGE.read_text(encoding="utf-8"),
            GENERATOR.render(),
            f"docs/settings-rules.md is out of date. Regenerate it with: {GENERATOR.COMMAND}",
        )

    def test_rules_are_listed_in_id_order_and_output_is_stable(self):
        text = GENERATOR.render()
        ids = [line.split("|")[1].strip() for line in text.splitlines() if line.startswith("| CHK-")]
        self.assertEqual(ids, sorted(item.id for item in RULES.RULES))
        self.assertEqual(text, GENERATOR.render())


if __name__ == "__main__":
    unittest.main()
