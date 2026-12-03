"""The Back / Forward rules in static/app.js (navClean, navPlan): the block between the NAV-PURE markers has no page access,
so it is run here with Node (the tests skip when Node is not installed)."""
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
    m = re.search(r"// NAV-PURE-START\r?\n(.*?)// NAV-PURE-END", text, re.S)
    assert m, "the NAV-PURE block is missing from app.js"
    return m.group(1)


def run(expr):
    """Evaluate a JS expression after the pure block; the answer comes back as JSON."""
    code = block() + "\nprocess.stdout.write(JSON.stringify(" + expr + "));"
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


CTX = {"game": "vic3", "games": ["vic3", "ck3"], "playsets": ["no-mods", "a1", "b2"], "mods": ["steam:1", "local:Tech"],
       "tabs": ["order", "library", "problems", "files", "compare", "presets", "crash"]}


@unittest.skipUnless(NODE, "Node is not installed")
class NavClean(unittest.TestCase):
    def clean(self, raw, **over):
        return run("navClean(JSON.parse(%s), JSON.parse(%s))" % (json.dumps(json.dumps(raw)), json.dumps(json.dumps({**CTX, **over}))))

    def test_a_good_entry_is_kept(self):
        raw = {"g": "vic3", "p": "a1", "t": "library", "m": "local:Tech"}
        self.assertEqual(self.clean(raw), raw)

    def test_unknown_ids_fall_back_to_the_area(self):
        self.assertEqual(self.clean({"g": "vic3", "p": "gone", "t": "library", "m": "steam:999"}), {"g": "vic3", "p": "", "t": "library", "m": ""})

    def test_unknown_or_hidden_tab_is_the_load_order(self):
        for t in ("nope", "conflicts", "rnw", "", None, 7, ["order"], {"a": 1}, "__proto__", "constructor"):
            self.assertEqual(self.clean({"g": "vic3", "t": t})["t"], "order", t)

    def test_unknown_game_is_the_open_one(self):
        self.assertEqual(self.clean({"g": "nope", "p": "a1", "t": "files"})["g"], "vic3")
        self.assertEqual(self.clean({"g": ["ck3"], "t": "files"})["g"], "vic3")

    def test_another_game_keeps_no_playset_or_mod(self):
        # the ids belong to the game that is open now; for another game they are looked up after it has loaded
        r = self.clean({"g": "ck3", "p": "a1", "t": "files", "m": "steam:1"})
        self.assertEqual(r, {"g": "ck3", "p": "", "t": "files", "m": ""})

    def test_junk_is_not_an_entry(self):
        for raw in (None, 5, "x", [], [1, 2], True, {}, {"g": 1, "p": 2, "t": 3, "m": 4}):
            self.assertEqual(self.clean(raw), {"g": "vic3", "p": "", "t": "order", "m": ""}, raw)

    def test_long_or_control_character_strings_are_dropped(self):
        ctx = {"playsets": ["a" * 101, "a1\n"], "mods": ["m" * 301]}
        self.assertEqual(self.clean({"p": "a" * 101, "m": "m" * 301}, **ctx)["p"], "")
        self.assertEqual(self.clean({"p": "a1\n"}, **ctx)["p"], "")
        self.assertEqual(self.clean({"p": "a" * 101, "m": "m" * 301}, **ctx)["m"], "")

    def test_extra_fields_are_ignored(self):
        self.assertEqual(set(self.clean({"g": "vic3", "evil": "<script>", "__proto__": {"t": "files"}})), {"g", "p", "t", "m"})


@unittest.skipUnless(NODE, "Node is not installed")
class NavPlan(unittest.TestCase):
    def plan(self, a, b):
        return run("navPlan(JSON.parse(%s), JSON.parse(%s))" % (json.dumps(json.dumps(a)), json.dumps(json.dumps(b))))

    A = {"g": "vic3", "p": "a1", "t": "order", "m": ""}

    def test_first_record_replaces_the_entry(self):
        self.assertEqual(self.plan(None, self.A), "replace")

    def test_nothing_changed(self):
        self.assertEqual(self.plan(self.A, dict(self.A)), "none")

    def test_new_tab_playset_or_game_is_a_new_entry(self):
        for key, val in (("t", "library"), ("p", "b2"), ("g", "ck3")):
            self.assertEqual(self.plan(self.A, {**self.A, key: val}), "push", key)

    def test_opening_a_mod_only_updates_the_entry(self):
        self.assertEqual(self.plan(self.A, {**self.A, "m": "steam:1"}), "replace")
        self.assertEqual(self.plan({**self.A, "m": "steam:1"}, {**self.A, "m": "local:Tech"}), "replace")
        self.assertEqual(self.plan({**self.A, "m": "steam:1"}, self.A), "replace")


class WiredIn(unittest.TestCase):
    """The page code that uses the rules is there (a browser is needed to run it; see docs/04-ui-design.md)."""

    def test_the_page_uses_the_history_api(self):
        js = APP.read_text(encoding="utf-8")
        for needle in ("history.pushState", "history.replaceState", "addEventListener('popstate'", "navSync();", "navStart();", "history.go(1)"):
            self.assertIn(needle, js)

    def test_crash_help_has_no_tab_icon(self):
        js = APP.read_text(encoding="utf-8")
        m = re.search(r"const TAB_ICONS = \{(.*?)\n\};", js, re.S)
        self.assertTrue(m)
        keys = re.findall(r"^\s{2}(\w+):", m.group(1), re.M)
        self.assertEqual(keys, ["order", "library", "problems", "conflicts", "files", "compare", "presets"])
        self.assertNotIn("crash", keys)


if __name__ == "__main__":
    unittest.main()
