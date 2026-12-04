"""The tabs above the main view hold an icon, a label and a count inside their button. A click lands on whichever of those is
under the pointer, so the page must look for the tab with closest(), not read e.target's own data-tab: reading e.target made
a click on the label or the icon do nothing (the browser end-to-end test, which clicks the middle of a tab, caught it)."""
import re
import unittest
from pathlib import Path

APP = Path(__file__).parent.parent / "modmanager" / "static" / "app.js"


class TabClick(unittest.TestCase):
    def test_a_click_anywhere_inside_a_tab_switches_to_it(self):
        text = APP.read_text(encoding="utf-8")
        self.assertIn('<span class="tl">', text, "the tabs still hold a label inside the button (else this test is moot)")
        self.assertRegex(text, r"closest\('#tabs \[data-tab\]'\)")
        self.assertIsNone(re.search(r"if \(ds\.tab\)", text), "a tab must not be found by e.target's own data-tab")


if __name__ == "__main__":
    unittest.main()
