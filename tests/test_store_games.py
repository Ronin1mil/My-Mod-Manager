"""Playset storage, sharing, load files per game, and moving over from the standalone managers."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from modmanager import games, scan
from modmanager.store import GlobalSettings, Store, mod_entry, write_load_file
from tests.helpers import ALL, mkmod, mkworkshop

L = lambda *n: [f"local:{x}" for x in n]


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.r = Path(self.t.name)
        self.addCleanup(self.t.cleanup)
        p = mock.patch.dict(os.environ, {"MODMANAGER_CONFIG_DIR": str(self.r / "cfg"), "XDG_CONFIG_HOME": str(self.r / "xdg")})
        p.start()
        self.addCleanup(p.stop)


class LoadFiles(Base):
    def setUp(self):
        super().setUp()
        self.user = self.r / "user"
        mkmod(self.user, "A")
        mkmod(self.user, "My Mod (v2)")
        mkworkshop(self.r / "ws", 123, "WS Mod")
        self.mods = scan.scan_mods(self.user, self.r / "ws")

    def test_each_game_writes_its_own_file_name(self):
        for g in ALL:
            f = write_load_file(g, self.user, self.mods, ["local:A"])
            self.assertEqual(f.name, g.load_file)
            self.assertTrue((self.user / g.load_file).is_file())

    def test_descriptor_style_lists_mod_stubs_and_creates_missing_workshop_stub(self):
        f = write_load_file(games.CK3, self.user, self.mods, ["local:A", "ws:123", "local:My Mod (v2)"])
        self.assertEqual(json.loads(f.read_text())["enabled_mods"], ["mod/A.mod", "mod/ugc_123.mod", "mod/My Mod (v2).mod"])
        stub = (self.user / "mod/ugc_123.mod").read_text()
        self.assertIn('remote_file_id="123"', stub)
        self.assertIn(str(self.r / "ws" / "123").replace("\\", "/"), stub)

    def test_vic3_lists_absolute_folders_under_enabledMods_like_its_launcher_and_writes_no_stubs(self):
        (self.user / "content_load.json").write_text(json.dumps(
            {"enabledMods": [{"path": "old"}], "disabledDLC": ["dlc1"], "enabledUGC": [], "x": 1}))
        f = write_load_file(games.VIC3, self.user, self.mods, ["ws:123", "local:A"])
        got = json.loads(f.read_text())
        self.assertEqual(got["enabledMods"], [{"path": os.path.normpath(self.r / "ws" / "123")},
                                              {"path": os.path.normpath(self.user / "mod" / "A")}])
        self.assertEqual((got["disabledDLC"], got["enabledUGC"], got["x"]), (["dlc1"], [], 1))
        self.assertNotIn("enabled_mods", got)
        self.assertNotIn("disabled_dlcs", got)
        self.assertFalse((self.user / "mod/ugc_123.mod").exists())
        self.assertEqual(json.loads((self.user / "content_load.json.bak").read_text())["enabledMods"], [{"path": "old"}])

    def test_vic3_without_a_file_gets_the_launchers_three_keys(self):
        got = json.loads(write_load_file(games.VIC3, self.user, self.mods, []).read_text())
        self.assertEqual(got, {"enabledMods": [], "enabledUGC": [], "disabledDLC": []})

    def test_path_style_lists_local_folders_and_workshop_paths_and_writes_no_stubs(self):
        f = write_load_file(games.EU5, self.user, self.mods, ["local:A", "ws:123"])
        self.assertEqual(json.loads(f.read_text())["enabled_mods"], ["mod/A", str(self.r / "ws/123")])
        self.assertFalse((self.user / "mod/ugc_123.mod").exists())

    def _eu5_file(self):
        f = self.user / "playsets.json"
        f.write_text(json.dumps({"file_version": "1.0.0", "playsets": [
            {"name": "Mine", "isAutomaticallySorted": False, "orderedListMods": [{"path": "C:/a/b/3450310/9/", "isEnabled": True}],
             "DLC": [{"paradoxAppId": "d1", "isEnabled": True}]},
            {"name": "Other", "isActive": True, "orderedListMods": [{"path": "C:/a/b/3450310/8/", "isEnabled": True}], "DLC": []}]}))
        return f

    def test_eu5_updates_the_game_playset_with_the_same_name_and_makes_it_the_only_active_one(self):
        f = self._eu5_file()
        write_load_file(games.EU5, self.user, self.mods, ["local:A", "ws:123"], "Mine")
        got = json.loads(f.read_text())
        self.assertEqual(got["file_version"], "1.0.0")
        self.assertEqual([p["name"] for p in got["playsets"]], ["Mine", "Other"])   # no extra playset
        self.assertEqual([p.get("isActive") for p in got["playsets"]], [True, None])   # written the way the game writes it
        mine = got["playsets"][0]
        self.assertEqual(mine["DLC"], [{"paradoxAppId": "d1", "isEnabled": True}])
        self.assertEqual(mine["isAutomaticallySorted"], False)
        self.assertEqual(mine["orderedListMods"], [
            {"path": str(self.user / "mod" / "A").replace("\\", "/") + "/", "isEnabled": True},
            {"path": str(self.r / "ws" / "123").replace("\\", "/") + "/", "isEnabled": True}])
        self.assertEqual(len(got["playsets"][1]["orderedListMods"]), 1)   # the other playset is untouched
        self.assertTrue(json.loads((self.user / "playsets.json.bak").read_text())["playsets"][1]["isActive"])
        write_load_file(games.EU5, self.user, self.mods, ["ws:123"], "Mine")   # again: still in place, not copied
        again = json.loads(f.read_text())["playsets"]
        self.assertEqual([p["name"] for p in again], ["Mine", "Other"])
        self.assertEqual(len(again[0]["orderedListMods"]), 1)

    def test_eu5_a_playset_the_game_does_not_have_yet_is_added_with_the_settings_of_the_active_one(self):
        f = self._eu5_file()
        write_load_file(games.EU5, self.user, self.mods, ["local:A"], "Brand new")
        got = json.loads(f.read_text())["playsets"]
        self.assertEqual([p["name"] for p in got], ["Mine", "Other", "Brand new"])
        self.assertEqual([p.get("isActive") for p in got], [None, None, True])
        self.assertEqual(got[2]["DLC"], [])   # the DLC choice of the playset that was active

    def test_eu5_backslash_paths_stay_backslash_and_no_name_uses_ours(self):
        f = self.user / "playsets.json"
        f.write_text(json.dumps({"playsets": [{"name": "X", "isActive": True, "orderedListMods": [{"path": "C:\\a\\b\\1\\", "isEnabled": True}]}]}))
        write_load_file(games.EU5, self.user, self.mods, ["local:A"])
        got = json.loads(f.read_text())["playsets"]
        self.assertEqual([p["name"] for p in got], ["X", "Ronin Mod Manager"])
        self.assertTrue(got[1]["orderedListMods"][0]["path"].endswith("\\A\\") or got[1]["orderedListMods"][0]["path"].endswith("A\\"))
        self.assertNotIn("/", got[1]["orderedListMods"][0]["path"])

    def test_eu5_without_a_list_yet_gets_one_and_the_other_games_get_none(self):
        write_load_file(games.EU5, self.user, self.mods, ["local:A"], "Mine")
        got = json.loads((self.user / "playsets.json").read_text())["playsets"]
        self.assertEqual([(p["name"], p["isActive"]) for p in got], [("Mine", True)])
        self.assertTrue(got[0]["orderedListMods"][0]["path"].endswith("A"))
        for g in (games.CK3, games.VIC3):
            u = self.r / ("u" + g.id)
            u.mkdir()
            write_load_file(g, u, self.mods, ["local:A"])
            self.assertFalse((u / "playsets.json").exists())

    def test_existing_settings_survive_and_old_file_is_backed_up(self):
        (self.user / "dlc_load.json").write_text(json.dumps({"disabled_dlcs": ["dlc001"], "x": 1, "enabled_mods": ["old"]}))
        f = write_load_file(games.CK3, self.user, self.mods, ["local:A"])
        got = json.loads(f.read_text())
        self.assertEqual((got["disabled_dlcs"], got["x"], got["enabled_mods"]), (["dlc001"], 1, ["mod/A.mod"]))
        self.assertEqual(json.loads((self.user / "dlc_load.json.bak").read_text())["enabled_mods"], ["old"])

    def test_damaged_or_odd_existing_file_is_replaced(self):
        for junk in ("{not json", "[]", '"x"', ""):
            (self.user / "dlc_load.json").write_text(junk)
            f = write_load_file(games.CK3, self.user, self.mods, ["local:A"])
            self.assertEqual(json.loads(f.read_text())["enabled_mods"], ["mod/A.mod"], junk)

    def test_order_is_exactly_the_given_order_and_no_temp_files_remain(self):
        ids = ["local:My Mod (v2)", "ws:123", "local:A"]
        f = write_load_file(games.VIC3, self.user, self.mods, ids)
        self.assertEqual([Path(e["path"]).name for e in json.loads(f.read_text())["enabledMods"]], ["My Mod (v2)", "123", "A"])
        self.assertEqual([p.name for p in self.user.iterdir() if p.suffix == ".tmp"], [])

    def test_mod_entry_per_style(self):
        m = self.mods["local:A"]
        self.assertEqual(mod_entry(games.CK3, m), "mod/A.mod")
        self.assertEqual(mod_entry(games.EU5, m), "mod/A")
        self.assertEqual(mod_entry(games.VIC3, m), {"path": os.path.normpath(m["root"])})


class StoreBasics(Base):
    def test_validation_and_atomic_update(self):
        s = Store(self.r / "p.json")
        pid = s.create("p", L("A", "B", "A"))
        self.assertEqual(s.get(pid)["mods"], L("A", "B"))
        before = json.loads(json.dumps(s.get(pid)))
        for bad in ({"mods": "x"}, {"mods": [1]}, {"name": ""}, {"name": "x" * 99}, {"notes": 5},
                    {"auto_sort": "yes"}, {"launch_args": ["nope"]}):
            with self.assertRaises(ValueError, msg=bad):
                s.update(pid, **{"name": "changed", **bad})
            self.assertEqual(s.get(pid), before)  # nothing half-applied

    def test_rolling_backup_and_no_temp_leftovers(self):
        p = self.r / "p.json"
        s = Store(p)
        pid = s.create("one")
        s.update(pid, name="two")
        self.assertEqual(json.loads(p.with_suffix(".bak").read_text())["playsets"][pid]["name"], "one")
        self.assertEqual([f.name for f in self.r.iterdir() if f.suffix == ".tmp"], [])

    def test_damaged_file_is_never_overwritten(self):
        p = self.r / "p.json"
        p.write_text("{broken")
        with self.assertRaises(ValueError) as e:
            Store(p)
        self.assertIn("damaged", str(e.exception))
        self.assertEqual(p.read_text(), "{broken")
        p.write_text("[1, 2]")
        with self.assertRaises(ValueError):
            Store(p)

    def test_delete_active_picks_another(self):
        s = Store(self.r / "p.json")
        a, b = s.create("a"), s.create("b")
        s.delete(a)
        self.assertEqual(s.data["active"], b)
        s.delete(b)
        self.assertIsNone(s.data["active"])

    def test_duplicate_is_independent(self):
        s = Store(self.r / "p.json")
        pid = s.create("p", L("A", "B"), L("B"), notes="n", launch_args=["-debug_mode"])
        nid = s.duplicate(pid, "copy")
        s.update(nid, mods=L("B", "A"))
        self.assertEqual((s.get(pid)["mods"], s.get(nid)["disabled"], s.get(nid)["notes"]), (L("A", "B"), L("B"), "n"))

    def test_per_game_settings_validation(self):
        s = Store(self.r / "p.json")
        self.assertEqual(s.settings()["include_vanilla"], True)
        s.update_settings(game_dir="/x", include_vanilla=False)
        self.assertEqual(Store(self.r / "p.json").settings()["game_dir"], "/x")
        for bad in ({"nope": 1}, {"game_dir": 5}, {"include_vanilla": "no"}, {"user_dir": "x" * 2000}):
            with self.assertRaises(ValueError):
                s.update_settings(**bad)
        self.assertFalse(s.settings()["include_vanilla"])

    def test_global_settings(self):
        g = GlobalSettings(self.r / "g.json")
        self.assertEqual(g.get(), {"auto_update_check": False, "dismissed_update": "", "last_game": "", "fetch_logos": True,
                                   "auto_import_launcher": True, "show_import_button": True, "shortcut_asked": False, "update_first": False,
                               "mod_update_alerts": False, "sidebar_width": 0})
        g.update(last_game="eu5")
        self.assertEqual(GlobalSettings(self.r / "g.json").get()["last_game"], "eu5")
        for bad in ({"x": 1}, {"auto_update_check": "y"}, {"last_game": "z" * 50}):
            with self.assertRaises(ValueError):
                g.update(**bad)
        (self.r / "g.json").write_text("garbage")
        self.assertFalse(GlobalSettings(self.r / "g.json").get()["auto_update_check"])  # damaged -> defaults

    def test_parallel_saves_never_corrupt_the_file(self):
        s = Store(self.r / "p.json")
        pid = s.create("p")
        lock = threading.Lock()
        errs = []

        def work(i):
            for j in range(20):
                try:
                    with lock:  # the server serialises requests the same way
                        s.update(pid, mods=L("A", "B") if (i + j) % 2 else L("B", "A"))
                except Exception as e:  # pragma: no cover
                    errs.append(e)
        ts = [threading.Thread(target=work, args=(i,)) for i in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errs, [])
        self.assertIn(json.loads((self.r / "p.json").read_text())["playsets"][pid]["mods"], (L("A", "B"), L("B", "A")))


class Sharing(Base):
    def setUp(self):
        super().setUp()
        mkmod(self.r / "u", "A")
        mkmod(self.r / "u", "B")
        mkworkshop(self.r / "ws", 77, "Shared WS")
        self.mods = scan.scan_mods(self.r / "u", self.r / "ws")
        self.s = Store(self.r / "p.json")

    def test_roundtrip_keeps_order_disabled_and_settings(self):
        pid = self.s.create("p", ["local:B", "ws:77", "local:A"], ["ws:77"], notes="hi", launch_args=["-debug_mode"])
        doc = json.loads(json.dumps(self.s.share(pid, self.mods, "ck3")))
        self.assertEqual((doc["format"], doc["game"]), ("modmanager-playset", "ck3"))
        nid, missing = self.s.import_shared(doc, self.mods, "ck3")
        ps = self.s.get(nid)
        self.assertEqual((ps["mods"], ps["disabled"], ps["notes"], ps["launch_args"], missing),
                         (["local:B", "ws:77", "local:A"], ["ws:77"], "hi", ["-debug_mode"], []))

    def test_workshop_id_beats_name_and_missing_are_reported(self):
        doc = {"format": "modmanager-playset", "game": "ck3", "name": "x", "mods": [
            {"name": "Renamed", "remote_id": 77}, {"name": "A"}, {"name": "Ghost", "remote_id": "999"}, {"name": "B", "enabled": False}]}
        nid, missing = self.s.import_shared(doc, self.mods, "ck3")
        self.assertEqual((self.s.get(nid)["mods"], self.s.get(nid)["disabled"], missing),
                         (["ws:77", "local:A", "local:B"], ["local:B"], ["Ghost"]))

    def test_a_playset_for_another_game_is_refused_with_a_clear_message(self):
        doc = {"format": "modmanager-playset", "game": "eu5", "name": "x", "mods": []}
        with self.assertRaises(ValueError) as e:
            self.s.import_shared(doc, self.mods, "ck3")
        self.assertIn("eu5", str(e.exception))
        self.assertEqual(self.s.data["playsets"], {})

    def test_files_from_the_standalone_managers_are_accepted(self):
        old_vic = {"format": "vic3mm-playset", "version": 1, "name": "old", "notes": "n", "launch_args": [],
                   "auto_sort": True, "mods": [{"name": "A", "remote_id": None, "enabled": True}]}
        nid, _ = self.s.import_shared(old_vic, self.mods, "vic3")
        self.assertEqual(self.s.get(nid)["mods"], ["local:A"])
        old_eu = {"format": "eu5mm-playset/1", "name": "e", "notes": "", "mods": [{"id": "local:B", "name": "B", "remote_id": None, "enabled": True}]}
        nid, _ = self.s.import_shared(old_eu, self.mods, "eu5")
        self.assertEqual(self.s.get(nid)["mods"], ["local:B"])
        with self.assertRaises(ValueError):  # a vic3 file in the EU5 view
            self.s.import_shared(old_vic, self.mods, "eu5")

    def test_hostile_documents_are_rejected_and_create_nothing(self):
        bad = [None, [], "x", {"format": "other"}, {"format": "modmanager-playset", "mods": "x"},
               {"format": "modmanager-playset", "mods": [1]}, {"format": "modmanager-playset", "mods": [{"name": 5}]},
               {"format": "modmanager-playset", "mods": [{"remote_id": ["x"]}]},
               {"format": "modmanager-playset", "mods": [{"enabled": "yes"}]},
               {"format": "modmanager-playset", "mods": [{}] * 6000},
               {"format": "modmanager-playset", "name": "x" * 500, "mods": []},
               {"format": "modmanager-playset", "mods": [], "launch_args": ["; rm -rf /"]},
               {"format": "modmanager-playset", "mods": [], "notes": "n" * 5000}]
        for doc in bad:
            with self.assertRaises(ValueError, msg=str(doc)[:60]):
                self.s.import_shared(doc, self.mods, "ck3")
        self.assertEqual(self.s.data["playsets"], {})


if __name__ == "__main__":
    unittest.main()
