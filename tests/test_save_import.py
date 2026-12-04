"""Bringing saves into a playset (copy only), and Victoria 3 always keeping a save folder per playset."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modmanager import games, saves
from tests.helpers import GameCase


def put(folder, name, text="x"):
    p = Path(folder) / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


class CopyLogic(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.r = Path(t.name)
        self.src, self.dest, self.bak = self.r / "src", self.r / "dest", self.r / "bak"
        put(self.src, "a.v3", "A-new")
        put(self.src, "sub/b.v3", "B-new")

    def run_import(self, **kw):
        return saves.import_saves(self.src, self.dest, backup_dir=self.bak, stamp="s1", **kw)

    def test_copies_everything_and_leaves_the_source_alone(self):
        res = self.run_import()
        self.assertEqual((res["copied"], res["skipped"], res["replaced"]), (2, 0, 0))
        self.assertEqual((self.dest / "a.v3").read_text(), "A-new")
        self.assertEqual((self.dest / "sub/b.v3").read_text(), "B-new")
        self.assertEqual(sorted(f["path"] for f in saves.list_files(self.src)["files"]), ["a.v3", "sub/b.v3"])

    def test_only_the_chosen_files_are_copied(self):
        res = self.run_import(files=["sub/b.v3"])
        self.assertEqual(res["copied"], 1)
        self.assertFalse((self.dest / "a.v3").exists())

    def test_a_save_that_is_already_there_is_kept_by_default(self):
        put(self.dest, "a.v3", "A-mine")
        res = self.run_import()
        self.assertEqual((res["copied"], res["skipped"]), (1, 1))
        self.assertEqual((self.dest / "a.v3").read_text(), "A-mine")

    def test_keep_both_gives_the_new_one_another_name(self):
        put(self.dest, "a.v3", "A-mine")
        res = self.run_import(on_clash="both")
        self.assertEqual((res["copied"], res["both"]), (2, 1))
        self.assertEqual((self.dest / "a.v3").read_text(), "A-mine")
        self.assertEqual((self.dest / "a (2).v3").read_text(), "A-new")

    def test_replace_moves_the_old_save_to_the_backup_never_deletes_it(self):
        put(self.dest, "a.v3", "A-mine")
        res = self.run_import(on_clash="replace")
        self.assertEqual((res["copied"], res["replaced"]), (2, 1))
        self.assertEqual((self.dest / "a.v3").read_text(), "A-new")
        self.assertEqual((self.bak / "s1" / "a.v3").read_text(), "A-mine")
        self.assertEqual(res["backup"], str(self.bak / "s1"))

    def test_refuses_the_same_folder_a_nested_folder_and_an_empty_source(self):
        with self.assertRaises(ValueError):
            saves.import_saves(self.src, self.src)
        with self.assertRaises(ValueError):
            saves.import_saves(self.src, self.src / "sub")
        with self.assertRaises(ValueError):
            saves.import_saves(self.r / "nothing", self.dest)
        (self.r / "empty").mkdir()
        with self.assertRaises(ValueError):
            saves.import_saves(self.r / "empty", self.dest)

    def test_a_path_that_leaves_the_source_is_refused(self):
        for bad in ("../x.v3", "/etc/passwd", "C:/Windows/x.v3"):
            with self.assertRaises(ValueError, msg=bad):
                self.run_import(files=[bad])

    def test_both_windows_and_posix_escapes_are_refused_on_either_system(self):
        """On Linux "C:/x" and "..\\x" are ordinary names; they must still be refused (the page may send either form)."""
        import pathlib
        bad = ("../x.v3", "/etc/passwd", "C:/Windows/x.v3", "c:x.v3", "..\\x.v3", "sub\\..\\..\\x.v3", "\\\\server\\share\\x.v3", "")
        for flavour in (pathlib.PurePosixPath, pathlib.PureWindowsPath):
            with mock.patch.object(saves, "Path", flavour):
                for b in bad:
                    with self.assertRaises(ValueError, msg=(flavour.__name__, b)):
                        saves._safe_rel(b)
                for ok in ("a.v3", "sub/b.v3", "my save (2).v3"):
                    self.assertEqual(str(saves._safe_rel(ok)).replace("\\", "/"), ok)

    @unittest.skipIf(os.name == "nt", "needs symlink rights on Windows")
    def test_links_are_never_followed(self):
        outside = self.r / "outside"
        put(outside, "secret.v3")
        os.symlink(str(outside), str(self.src / "link"), target_is_directory=True)
        self.assertNotIn("link/secret.v3", [f["path"] for f in saves.list_files(self.src)["files"]])
        self.run_import()
        self.assertFalse((self.dest / "link").exists())


class Vic3Flow(GameCase):
    GAME = games.VIC3

    def setUp(self):
        super().setUp()
        self.user_dir = self.user()
        (self.user_dir / "save games").mkdir(parents=True)
        put(self.user_dir / "save games", "old_game.v3", "the game's own")

    def make(self, name, **kw):
        return self.post("/api/playsets", {"name": name, **kw})[1]["id"]

    def test_public_game_info_says_this_game_asks(self):
        self.assertTrue(games.VIC3.public()["saves_prompt"])
        self.assertFalse(games.CK3.public()["saves_prompt"])

    def test_sources_list_other_playsets_with_saves_and_the_games_own(self):
        a, b, c = self.make("A"), self.make("B"), self.make("C")
        self.assertEqual(self.post(f"/api/playsets/{a}/saves-sources")[1]["sources"],
                         [{"kind": "game", "name": "The game's existing saves", "count": 1}])
        put(self.r / "cfg" / "vic3" / "saves" / b, "b1.v3")
        put(self.r / "cfg" / "vic3" / "saves" / b, "b2.v3")
        srcs = self.post(f"/api/playsets/{a}/saves-sources")[1]["sources"]
        self.assertEqual([(s["kind"], s.get("id"), s["count"]) for s in srcs], [("playset", b, 2), ("game", None, 1)])
        self.assertNotIn(c, [s.get("id") for s in srcs])   # nothing in C

    def test_import_from_a_playset_copies_into_the_playsets_own_folder(self):
        a, b = self.make("A"), self.make("B")
        bdir = self.r / "cfg" / "vic3" / "saves" / b
        put(bdir, "campaign.v3", "B's save")
        st, res, _ = self.post(f"/api/playsets/{a}/import-saves", {"source": {"kind": "playset", "id": b}})
        self.assertEqual(st, 200, res)
        self.assertEqual(res["copied"], 1)
        self.assertEqual((self.r / "cfg" / "vic3" / "saves" / a / "campaign.v3").read_text(), "B's save")
        self.assertEqual((bdir / "campaign.v3").read_text(), "B's save")   # the source is untouched

    def test_import_of_the_games_own_saves_and_of_a_chosen_folder(self):
        a = self.make("A")
        st, res, _ = self.post(f"/api/playsets/{a}/import-saves", {"source": {"kind": "game"}})
        self.assertEqual((st, res["copied"]), (200, 1))
        other = self.r / "elsewhere"
        put(other, "far.v3")
        st, res, _ = self.post(f"/api/playsets/{a}/import-saves", {"source": {"kind": "folder", "path": str(other)}})
        self.assertEqual((st, res["copied"]), (200, 1))
        mine = sorted(p.name for p in (self.r / "cfg" / "vic3" / "saves" / a).iterdir())
        self.assertEqual(mine, ["far.v3", "old_game.v3"])

    def test_replacing_keeps_the_old_save_in_the_backup_folder(self):
        a, b = self.make("A"), self.make("B")
        put(self.r / "cfg" / "vic3" / "saves" / a, "x.v3", "mine")
        put(self.r / "cfg" / "vic3" / "saves" / b, "x.v3", "theirs")
        st, res, _ = self.post(f"/api/playsets/{a}/import-saves",
                               {"source": {"kind": "playset", "id": b}, "on_clash": "replace"})
        self.assertEqual((st, res["replaced"]), (200, 1))
        self.assertEqual((self.r / "cfg" / "vic3" / "saves" / a / "x.v3").read_text(), "theirs")
        self.assertEqual((Path(res["backup"]) / "x.v3").read_text(), "mine")

    def test_bad_requests_are_refused(self):
        a = self.make("A")
        for src in ({"kind": "playset", "id": a}, {"kind": "folder", "path": ""}, {"kind": "folder", "path": "relative"},
                    {"kind": "nonsense"}, None):
            st, res, _ = self.post(f"/api/playsets/{a}/import-saves", {"source": src})
            self.assertEqual(st, 400, (src, res))
        st, _, _ = self.post(f"/api/playsets/{a}/import-saves", {"source": {"kind": "game"}, "files": ["../x"]})
        self.assertEqual(st, 400)

    def test_ask_saves_is_a_saved_setting_that_defaults_on(self):
        a = self.make("A")
        self.assertTrue(self.hub.app("vic3").store.get(a)["ask_saves"])
        st, res, _ = self.post(f"/api/playsets/{a}/update", {"ask_saves": False})
        self.assertEqual(st, 200, res)
        self.assertFalse(self.hub.app("vic3").store.get(a)["ask_saves"])
        self.assertEqual(self.post(f"/api/playsets/{a}/update", {"ask_saves": "no"})[0], 400)

    def test_play_always_gives_the_playset_its_own_folder_and_keeps_the_games_saves(self):
        app = self.hub.app("vic3")
        old = app.store.create("old shared", [], separate_saves=False)   # a playset from before: it used the game's own saves
        with mock.patch("modmanager.launch.start", return_value={"via": "exe"}):
            try:
                app.launch(old, ack_version=True)
            except ValueError as e:   # no install in this fixture: only the saves part matters here
                self.assertNotIn("save", str(e).lower())
        self.assertTrue(app.store.get(old)["separate_saves"])
        link = self.user_dir / "save games"
        app._switch_saves(old, app.store.get(old))   # what Play does just before it starts the game (same call, so this works without an install)
        self.assertTrue(saves.is_link(link))
        self.assertEqual(sorted(p.name for p in link.iterdir()), [])   # the playset starts with its own, empty folder
        # the game's own saves wait beside the link and are what "The game's existing saves" imports from
        self.assertEqual((self.user_dir / "save games (shared)" / "old_game.v3").read_text(), "the game's own")
        st, res, _ = self.post(f"/api/playsets/{old}/import-saves", {"source": {"kind": "game"}})
        self.assertEqual((st, res["copied"]), (200, 1))
        self.assertEqual(sorted(p.name for p in link.iterdir()), ["old_game.v3"])


class Ck3EmptyFolderGuard(GameCase):
    """CK3 does not always ask, but Play must be able to tell that a playset's own save folder is empty while saves exist
    elsewhere (the game would otherwise start with no saves and look like they were deleted)."""
    GAME = games.CK3

    def setUp(self):
        super().setUp()
        self.user_dir = self.user()
        put(self.r / "cfg" / "ck3" / "saves" / "x", "placeholder", "")   # make sure the config folder exists
        (self.r / "cfg" / "ck3" / "saves" / "x" / "placeholder").unlink()

    def make(self, name, **kw):
        return self.post("/api/playsets", {"name": name, **kw})[1]["id"]

    def test_empty_own_folder_with_saves_elsewhere_is_reported(self):
        a, b = self.make("A"), self.make("B")
        for pid in (a, b):
            self.post(f"/api/playsets/{pid}", {"separate_saves": True})
        put(self.r / "cfg" / "ck3" / "saves" / a, "sardinia.ck3")
        info = self.post(f"/api/playsets/{b}/saves-sources")[1]
        self.assertEqual(info["own"], 0)                      # B has nothing of its own ...
        self.assertEqual([s["id"] for s in info["sources"]], [a])   # ... and A has saves it could bring in
        info = self.post(f"/api/playsets/{a}/saves-sources")[1]
        self.assertEqual((info["own"], info["sources"]), (1, []))   # A has its own: no reason to ask


if __name__ == "__main__":
    unittest.main()
