"""The text of the warning tooltips in static/app.js (issueTip, fixLabel): the block between the TIP-PURE markers has no page
access, so it is run here with Node (the tests skip when Node is not installed)."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).parent.parent / "modmanager" / "static" / "app.js"
NODE = shutil.which("node")


def block():
    text = APP.read_text(encoding="utf-8")
    m = re.search(r"// TIP-PURE-START\r?\n(.*?)// TIP-PURE-END", text, re.S)
    assert m, "the TIP-PURE block is missing from app.js"
    return m.group(1)


def tip(issues, head=None):
    names = "const nm = id => ({a: 'Alpha', b: 'Beta'}[id] || id);"
    opts = "{head: %s}" % json.dumps(head) if head else "{}"
    code = block() + names + "\nprocess.stdout.write(JSON.stringify(issueTip(JSON.parse(%s), nm, %s)));" % (json.dumps(json.dumps(issues)), opts)
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def issue(n=1, **kw):
    return {"severity": "warn", "code": "wrong_order", "module": "a", "related": None, "message": "Alpha should load after Beta", "fix": None, **kw}


@unittest.skipUnless(NODE, "Node is not installed")
class IssueTip(unittest.TestCase):
    def test_one_warning_has_severity_message_mod_and_fix(self):
        t = tip([issue(fix={"kind": "enable", "id": "b"})])
        self.assertEqual(t, "Warning: Alpha should load after Beta\nMod: Alpha\nSuggested fix: Enable Beta")

    def test_an_error_says_error(self):
        self.assertTrue(tip([issue(severity="error")]).startswith("Error: "))

    def test_no_fix_means_no_fix_line(self):
        self.assertNotIn("Suggested fix", tip([issue()]))

    def test_fix_words_match_the_buttons_on_the_warnings_tab(self):
        self.assertIn("Suggested fix: Switch off Beta", tip([issue(fix={"kind": "disable", "id": "b"})]))
        self.assertIn("Suggested fix: Auto-sort", tip([issue(fix={"kind": "autosort"})]))

    def test_an_issue_without_a_mod_has_no_mod_line(self):
        self.assertNotIn("Mod:", tip([issue(module=None)]))

    def test_nothing_to_say_is_empty(self):
        self.assertEqual(tip([]), "")

    def test_several_are_all_listed_in_order(self):
        t = tip([issue(message="first"), issue(message="second"), issue(message="third")])
        self.assertLess(t.index("first"), t.index("second"))
        self.assertLess(t.index("second"), t.index("third"))
        self.assertNotIn("more", t)

    def test_more_than_eight_are_capped_with_a_hint(self):
        t = tip([issue(message="m%d" % i) for i in range(11)])
        self.assertIn("m7", t)
        self.assertNotIn("m8", t)
        self.assertIn("...and 3 more. Open the Warnings tab to see all of them.", t)

    def test_exactly_eight_have_no_hint(self):
        self.assertNotIn("more", tip([issue(message="m%d" % i) for i in range(8)]))

    def test_a_heading_comes_first(self):
        self.assertTrue(tip([issue()], head="Warnings (1)").startswith("Warnings (1)\n\nWarning: "))

    def test_a_very_long_message_is_cut(self):
        self.assertLess(len(tip([issue(message="x" * 5000)])), 700)


class WiredIn(unittest.TestCase):
    """The page code that uses the text is there (a browser is needed to run it; see docs/04-ui-design.md)."""

    def setUp(self):
        self.js = APP.read_text(encoding="utf-8")

    def test_the_indicators_carry_the_tooltip(self):
        for needle in ("function warnBadge", "warnBadge(id, w)", "tipFocus(issueTip(", "tipAttr(issueTip(visIssues()", "addEventListener('focusin'"):
            self.assertIn(needle, self.js)

    def test_the_mod_row_badge_follows_the_warning_settings(self):
        self.assertIn("const issuesOf = id => visIssues().filter(", self.js)


if __name__ == "__main__":
    unittest.main()
