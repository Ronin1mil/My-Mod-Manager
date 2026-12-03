"""The "outdated · <version>" badge in static/app.js: versionMatches must agree with order.version_matches (the rule behind
the version_mismatch warning), and the badge names the version the mod was made for. Run with Node; skipped without it."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from modmanager.order import version_matches

APP = Path(__file__).parent.parent / "modmanager" / "static" / "app.js"
NODE = shutil.which("node")
CASES = [("1.13.*", "1.15.2"), ("1.14.*", "1.15.2"), ("1.15.*", "1.15.2"), ("1.15", "1.15.2"), ("1.15.2", "1.15.2"),
         ("1.15.1", "1.15.2"), ("1.*", "1.15.2"), ("*", "1.15.2"), ("1.*.*", "1.15.2"), ("", "1.15.2"), ("1.13.*", ""),
         ("v1.15.*", "1.15.2"), ("1.15.2.1", "1.15.2"), ("2.*", "1.15.2"), ("1.11.1", "1.11.1")]


def run(expr):
    text = APP.read_text(encoding="utf-8")
    parts = [re.search(p, text, re.S).group(0) for p in (
        r"function versionMatches\(.*?\n}\n", r"const isOutdated = .*?;\n", r"function outdatedBadge\(.*?\n}\n")]
    code = ("const esc = s => String(s).replace(/[&<>\"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;', \"'\": '&#39;'}[c]));\n"
            "let S = {game_version: '1.15.2'};\n" + "".join(parts) + f"\nprocess.stdout.write(JSON.stringify({expr}));")
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "Node is not installed")
class OutdatedBadge(unittest.TestCase):
    def test_js_rule_matches_python_rule_at_major_minor(self):
        js = run("%s.map(([s, g]) => versionMatches(s, g))" % json.dumps(CASES))
        self.assertEqual(js, [version_matches(".".join(s.split(".")[:2]), g) for s, g in CASES])

    def test_patch_behind_and_dotless_wildcard_are_not_outdated(self):
        self.assertEqual(run("['1.15.1', '1.15*', '1.1*', '1.14*'].map(v => versionMatches(v, '1.15.2'))"), [True, True, True, False])

    def test_old_mod_gets_badge_with_its_version(self):
        b = run("outdatedBadge({supported_version: '1.13.*'})")
        self.assertIn("outdated · 1.13.*", b)
        self.assertIn("Made for game version 1.13.*; the game is 1.15.2", b)

    def test_current_unstated_and_wildcard_mods_get_no_badge(self):
        self.assertEqual(run("['1.15.*', '', '1.*', '*'].map(v => outdatedBadge({supported_version: v}))"), ["", "", "", ""])

    def test_no_badge_when_game_version_unknown(self):
        self.assertEqual(run("(S = {game_version: ''}, outdatedBadge({supported_version: '1.13.*'}))"), "")

    def test_version_text_is_escaped(self):
        self.assertNotIn("<b>", run("outdatedBadge({supported_version: '<b>1.2'})"))


if __name__ == "__main__":
    unittest.main()
