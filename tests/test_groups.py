"""Playset groups: the app's own file only (docs/28). Temp folders only; nothing here can touch real data."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from modmanager import backup, games
from modmanager.groups import Groups
from tests.helpers import GameCase


def seed(path, groups):
    Path(path).write_text(json.dumps({"version": 1, "groups": groups}), encoding="utf-8")


class Unit(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.f = Path(self.t.name) / "playset-groups.json"

    def names(self, g):
        return [x["name"] for x in g.groups]

    def test_no_file_means_only_the_default_group_and_nothing_is_written(self):
        g = Groups(self.f)
        self.assertEqual(self.names(g), ["Unsorted"])
        self.assertTrue(g.default["default"])
        self.assertFalse(self.f.exists())

    def test_reads_the_documented_format_and_keeps_order(self):
        seed(self.f, [{"id": "g1", "name": "Alternate start dates", "collapsed": True, "playsets": ["a", "b"]},
                      {"id": "g2", "name": "Magic", "collapsed": False, "playsets": ["c"]},
                      {"id": "g8", "name": "Unsorted", "collapsed": False, "playsets": []}])
        g = Groups(self.f)
        self.assertEqual(self.names(g), ["Alternate start dates", "Magic", "Unsorted"])
        self.assertTrue(g.groups[0]["collapsed"])
        self.assertEqual(g.default["id"], "g8")                      # an existing group called Unsorted becomes the default
        self.assertEqual(g.view(["a", "b", "c"])[0]["playsets"], ["a", "b"])

    def test_a_playset_in_two_groups_stays_in_the_first_and_unknown_ids_are_ignored(self):
        seed(self.f, [{"id": "g1", "name": "A", "playsets": ["x", "y", "x"]}, {"id": "g2", "name": "B", "playsets": ["y", "gone"]}])
        g = Groups(self.f)
        look = {"collapsed": False, "icon": "", "color": ""}
        self.assertEqual(g.view(["x", "y"]), [{"id": "g1", "name": "A", **look, "default": False, "playsets": ["x", "y"]},
                                              {"id": "g2", "name": "B", **look, "default": False, "playsets": []},
                                              {"id": "unsorted", "name": "Unsorted", **look, "default": True, "playsets": []}])
        g.sync(["x", "y"])
        saved = json.loads(self.f.read_text())
        self.assertEqual([x["playsets"] for x in saved["groups"]], [["x", "y"], [], []])   # "gone" is dropped on the save
        self.assertEqual(saved["version"], 1)

    def test_a_playset_in_no_group_goes_to_unsorted_and_an_empty_list_never_empties_the_groups(self):
        seed(self.f, [{"id": "g1", "name": "A", "playsets": ["x"]}])
        g = Groups(self.f)
        self.assertTrue(g.sync(["x", "new1", "new2"]))
        self.assertEqual(g.default["playsets"], ["new1", "new2"])
        self.assertFalse(g.sync(["x", "new1", "new2"]))               # nothing changed: nothing written
        g.sync([])
        self.assertEqual(g.groups[0]["playsets"], ["x"])

    def test_damaged_file_is_kept_aside_and_the_app_goes_on(self):
        self.f.write_text("{ not json", encoding="utf-8")
        g = Groups(self.f)
        self.assertEqual(self.names(g), ["Unsorted"])
        self.assertTrue(g.damaged)
        aside = list(Path(self.t.name).glob("playset-groups.bad-*.json"))
        self.assertEqual(len(aside), 1)
        self.assertEqual(aside[0].read_text(), "{ not json")
        for bad in ('[]', '{"groups": 5}', '{"groups": [1, "x", {"id": "../x", "name": "n"}, {"id": "ok", "name": ""}]}'):
            self.f.write_text(bad, encoding="utf-8")
            self.assertEqual(self.names(Groups(self.f)), ["Unsorted"], bad)

    def test_names_empty_duplicated_or_long_are_refused(self):
        g = Groups(self.f)
        for bad in ("", "   ", "x" * 61, "\x00\x01"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                g.create(bad)
        gid = g.create("  Magic  ")
        self.assertEqual(self.names(g), ["Magic", "Unsorted"])      # new groups sit before Unsorted
        with self.assertRaises(ValueError):
            g.create("magic")
        with self.assertRaises(ValueError):
            g.create("UNSORTED")
        g.create("Tech")
        with self.assertRaises(ValueError):
            g.rename(gid, "tech")
        g.rename(gid, "magic")                                      # the same name in another case is the same group: allowed
        self.assertEqual(self.names(g)[0], "magic")
        self.assertEqual(len(json.loads(self.f.read_text())["groups"]), 3)

    def test_default_group_can_be_renamed_not_deleted_and_stays_last(self):
        g = Groups(self.f)
        a, b = g.create("A"), g.create("B")
        with self.assertRaises(ValueError):
            g.delete(g.default["id"])
        g.rename(g.default["id"], "Not sorted yet")
        self.assertEqual(g.default["name"], "Not sorted yet")
        g.reorder([b, a])
        self.assertEqual([x["id"] for x in g.groups[:2]], [b, a])
        self.assertTrue(g.groups[-1]["default"])
        for bad in ([a], [a, a], [a, b, "x"], "ab", [a, b, g.default["id"]]):
            with self.assertRaises(ValueError, msg=str(bad)):
                g.reorder(bad)
        self.assertEqual([x["id"] for x in g.groups[:2]], [b, a])   # a refusal changes nothing
        self.assertEqual(Groups(self.f).default["name"], "Not sorted yet")   # and the file says the same

    def test_delete_moves_the_playsets_to_unsorted_and_move_leaves_the_old_group(self):
        g = Groups(self.f)
        a, b = g.create("A"), g.create("B")
        have = ["p1", "p2", "p3"]
        g.sync(have)
        g.move("p1", a, have)
        g.move("p2", a, have)
        g.move("p3", a, have, index=0)
        self.assertEqual(g._get(a)["playsets"], ["p3", "p1", "p2"])
        g.move("p1", b, have)
        self.assertEqual((g._get(a)["playsets"], g._get(b)["playsets"], g.default["playsets"]), (["p3", "p2"], ["p1"], []))
        g.delete(a)
        self.assertEqual(g.default["playsets"], ["p3", "p2"])
        self.assertEqual(sorted(p for x in g.groups for p in x["playsets"]), have)   # nothing lost
        for bad in (("nope", b), ("p1", "nogroup")):
            with self.assertRaises(ValueError):
                g.move(bad[0], bad[1], have)
        with self.assertRaises(ValueError):
            g.move("p1", b, have, index=-1)
        with self.assertRaises(ValueError):
            g.move("p1", b, have, index=True)

    def test_collapse_is_remembered_in_the_file(self):
        g = Groups(self.f)
        a = g.create("A")
        g.collapse(a, True)
        self.assertTrue(next(x for x in Groups(self.f).groups if x["id"] == a)["collapsed"])
        with self.assertRaises(ValueError):
            g.collapse(a, "yes")

    def test_icon_and_colour_are_optional_validated_and_only_written_when_chosen(self):
        seed(self.f, [{"id": "g1", "name": "Old file", "playsets": []}])           # a file from before icons: works, shows no icon
        g = Groups(self.f)
        self.assertEqual((g.groups[0]["icon"], g.groups[0]["color"]), ("", ""))
        g.sync([])
        g.collapse("g1", True)
        saved = json.loads(self.f.read_text())["groups"][0]
        self.assertNotIn("icon", saved)
        self.assertNotIn("color", saved)                                           # nothing is added just because the app can show a default
        a = g.create("Magic", "wand", "teal")
        b = g.create("Plain")
        saved = {x["name"]: x for x in json.loads(self.f.read_text())["groups"]}
        self.assertEqual((saved["Magic"]["icon"], saved["Magic"]["color"]), ("wand", "teal"))
        self.assertNotIn("icon", saved["Plain"])
        g.edit(a, color="#A1b2C3")
        g.edit(a, name="Spells")                                                   # what is left out stays
        self.assertEqual((g._get(a)["name"], g._get(a)["icon"], g._get(a)["color"]), ("Spells", "wand", "#A1b2C3"))
        g.edit(a, icon="", color="")                                               # back to automatic
        self.assertNotIn("icon", {x["id"]: x for x in json.loads(self.f.read_text())["groups"]}[a])
        for bad in ({"icon": "../x"}, {"icon": "A B"}, {"icon": "x" * 25}, {"icon": 5}, {"color": "red;"}, {"color": "#12345"}, {"color": "ja"},
                    {"color": 7}, {"name": ""}, {"name": "unsorted"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                g.edit(b, **bad)
        self.assertEqual((g._get(b)["icon"], g._get(b)["name"]), ("", "Plain"))      # a refusal changes nothing
        with self.assertRaises(ValueError):
            g.create("Bad", "no way", "")
        seed(self.f, [{"id": "g1", "name": "A", "icon": "<script>", "color": "no-way!", "playsets": []}])
        self.assertEqual((Groups(self.f).groups[0]["icon"], Groups(self.f).groups[0]["color"]), ("", ""))   # hand-edited rubbish is ignored

    def test_a_retired_object_never_writes(self):
        g = Groups(self.f)
        g.retired = True
        g.create("A")
        self.assertFalse(self.f.exists())


class Routes(GameCase):
    GAME = games.VIC3

    def groups(self):
        return self.req("GET", "/api/state")[1]["groups"]

    def test_new_playsets_land_in_unsorted_and_the_groups_file_is_the_apps_own(self):
        a, b = self.new_playset(), self.new_playset()
        gs = self.groups()
        self.assertEqual([g["name"] for g in gs], ["Unsorted"])
        self.assertEqual(gs[0]["playsets"], [a, b])
        f = Path(os.environ["MODMANAGER_CONFIG_DIR"]) / "vic3" / "playset-groups.json"
        self.assertTrue(f.is_file())
        self.assertNotIn("groups", json.loads((self.r / "vic3/playsets.json").read_text()))
        self.assertNotIn("group", json.dumps(self.req("GET", f"/api/playsets/{a}/share")[1]).lower())

    def test_make_rename_move_reorder_collapse_delete(self):
        a, b, c = self.new_playset(), self.new_playset(), self.new_playset()
        st, r, _ = self.post("/api/playset-groups/create", {"name": "Alternate start dates"})
        self.assertEqual(st, 200, r)
        g1 = r["id"]
        g2 = self.post("/api/playset-groups/create", {"name": "Magic"})[1]["id"]
        self.assertEqual([g["name"] for g in r["groups"]], ["Alternate start dates", "Unsorted"])
        self.post("/api/playset-groups/move", {"playset": a, "group": g1})
        self.post("/api/playset-groups/move", {"playset": b, "group": g1, "index": 0})
        r = self.post("/api/playset-groups/move", {"playset": c, "group": g2})[1]
        self.assertEqual({g["name"]: g["playsets"] for g in r["groups"]}, {"Alternate start dates": [b, a], "Magic": [c], "Unsorted": []})
        self.assertEqual(self.post("/api/playset-groups/reorder", {"ids": [g2, g1]})[1]["groups"][0]["name"], "Magic")
        self.assertEqual(self.post("/api/playset-groups/rename", {"id": g1, "name": "Starts"})[0], 200)
        self.assertTrue(next(g for g in self.post("/api/playset-groups/collapse", {"id": g1, "collapsed": True})[1]["groups"] if g["id"] == g1)["collapsed"])
        # it all comes back after a restart (a new app object reads the file)
        self.hub.apps.clear()
        self.assertEqual({g["name"]: (g["playsets"], g["collapsed"]) for g in self.groups()},
                         {"Magic": ([c], False), "Starts": ([b, a], True), "Unsorted": ([], False)})
        # deleting a group deletes no playset
        r = self.post("/api/playset-groups/delete", {"id": g1})[1]
        self.assertEqual({g["name"]: g["playsets"] for g in r["groups"]}, {"Magic": [c], "Unsorted": [b, a]})
        self.assertEqual(len(self.req("GET", "/api/state")[1]["playsets"]), 3)

    def test_edit_route_and_the_sidebar_width_setting(self):
        r = self.post("/api/playset-groups/create", {"name": "A", "icon": "gear", "color": "blue"})[1]
        gid = r["id"]
        self.assertEqual({g["name"]: (g["icon"], g["color"]) for g in r["groups"]}["A"], ("gear", "blue"))
        r = self.post("/api/playset-groups/edit", {"id": gid, "name": "B", "icon": ""})[1]
        self.assertEqual({g["name"]: (g["icon"], g["color"]) for g in r["groups"]}["B"], ("", "blue"))
        self.assertEqual(self.post("/api/playset-groups/edit", {"id": gid, "icon": "../../x"})[0], 400)
        self.assertEqual(self.post("/api/playset-groups/edit", {"id": "zzz", "name": "x"})[0], 400)
        for w in (0, 200, 340, 600):
            self.assertEqual(self.post("/api/settings", {"sidebar_width": w})[0], 200, w)
        for w in (-1, 199, 601, "300", True, 3.5, None):
            self.assertEqual(self.post("/api/settings", {"sidebar_width": w})[0], 400, w)
        self.assertEqual(self.req("GET", "/api/games")[1]["settings"]["sidebar_width"], 600)

    def test_refusals_are_400s(self):
        a = self.new_playset()
        g = self.post("/api/playset-groups/create", {"name": "A"})[1]["id"]
        for act, body in (("create", {"name": ""}), ("create", {"name": "a"}), ("create", {}), ("rename", {"id": "zzz", "name": "x"}),
                          ("delete", {"id": "zzz"}), ("move", {"playset": "nope", "group": g}), ("move", {"playset": a, "group": "zzz"}),
                          ("move", {"playset": "nomods", "group": g}), ("reorder", {"ids": []}), ("collapse", {"id": g, "collapsed": 1})):
            self.assertEqual(self.post("/api/playset-groups/" + act, body)[0], 400, (act, body))
        unsorted = [x for x in self.groups() if x["default"]][0]["id"]
        self.assertEqual(self.post("/api/playset-groups/delete", {"id": unsorted})[0], 400)
        self.assertEqual(self.post("/api/playset-groups/nonsense", {})[0], 404)

    def test_a_deleted_playset_leaves_its_group(self):
        a, b = self.new_playset(), self.new_playset()
        g = self.post("/api/playset-groups/create", {"name": "A"})[1]["id"]
        self.post("/api/playset-groups/move", {"playset": a, "group": g})
        self.post(f"/api/playsets/{a}/delete")
        gs = {x["name"]: x["playsets"] for x in self.groups()}
        self.assertEqual(gs, {"A": [], "Unsorted": [b]})
        self.assertNotIn(a, (self.r / "cfg/vic3/playset-groups.json").read_text())

    def test_duplicate_and_import_go_to_unsorted_and_the_game_files_never_mention_groups(self):
        a = self.new_playset()
        g = self.post("/api/playset-groups/create", {"name": "Zebra group"})[1]["id"]
        self.post("/api/playset-groups/move", {"playset": a, "group": g})
        d = self.post(f"/api/playsets/{a}/duplicate", {"name": "Copy"})[1]["id"]
        gs = {x["name"]: x["playsets"] for x in self.groups()}
        self.assertEqual(gs, {"Zebra group": [a], "Unsorted": [d]})
        for p in self.user().rglob("*"):
            if p.is_file():
                self.assertNotIn("Zebra", p.read_text(errors="ignore"), p)
        for p in (self.r / "vic3").glob("*.json"):
            self.assertNotIn("Zebra", p.read_text(errors="ignore"), p)

    def test_groups_are_per_game(self):
        self.new_playset(game=games.CK3)
        self.post("/api/playset-groups/create", {"name": "Only vic3"})
        self.assertEqual([g["name"] for g in self.req("GET", "/api/state", game=games.CK3)[1]["groups"]], ["Unsorted"])


class InBackup(unittest.TestCase):
    def test_groups_go_in_the_apps_backup_and_come_back(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t) / "a"
            (base / "vic3").mkdir(parents=True)
            (base / "vic3/playsets.json").write_text(json.dumps({"active": None, "playsets": {}, "settings": {}}))
            seed(base / "vic3/playset-groups.json", [{"id": "g1", "name": "Mine", "playsets": []}])
            data, names = backup.make(base)
            self.assertIn("vic3/playset-groups.json", names)
            other = Path(t) / "b"
            other.mkdir()
            backup.restore(other, data)
            self.assertEqual(Groups(other / "vic3/playset-groups.json").groups[0]["name"], "Mine")


if __name__ == "__main__":
    unittest.main()
