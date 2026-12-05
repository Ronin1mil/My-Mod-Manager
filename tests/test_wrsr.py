"""Workers & Resources: Soviet Republic (modmanager/wrsr.py and its GameApp branches)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modmanager import wrgraphics, detect, games, wrsr
from modmanager.library import Library
from modmanager.server import GameApp
from modmanager.store import Store

G = games.WRSR
CONFIG_INI = b"$INT DIRECTX11 1\n$INT DISABLEWORKSHOP 0\n$INT DISABLESUBSCRIBED 0\n$INT CAMPAIGN_COMPLETED_4 0\r\n\r\n$END\r\n"


def mkinstall(lib):
    root = Path(lib) / "steamapps/common/SovietRepublic"
    root.joinpath(*G.install_marker).mkdir(parents=True)
    root.joinpath(*wrsr.LOCAL).mkdir(parents=True)
    root.joinpath(*wrsr.GAME_CONFIG).write_bytes(CONFIG_INI)
    ws = Path(lib) / "steamapps/workshop/content/784150"
    ws.mkdir(parents=True)
    return root, ws


def mkmod(parent, folder, name=None, item_id="0", kind="WORKSHOP_ITEMTYPE_BUILDING"):
    d = Path(parent) / folder
    d.mkdir(parents=True)
    lines = [f"$ITEM_ID {item_id}", f"$ITEM_TYPE {kind}"]
    if name:
        lines.append(f'$ITEM_NAME "{name}"')
    (d / wrsr.CONFIG).write_text("\n".join(lines + ["$END"]) + "\n")
    return d


class Config(unittest.TestCase):
    def test_reads_keys_strips_quotes_and_keeps_the_first(self):
        got = wrsr.parse_workshopconfig('$ITEM_ID 123\n$ITEM_NAME "Panel block"\n$ITEM_NAME "later"\n junk\n$END\n')
        self.assertEqual(got, {"ITEM_ID": "123", "ITEM_NAME": "Panel block", "END": ""})

    def test_multi_line_description_like_real_workshop_items(self):
        # the layout of real items (TesmioLoader, Traversable Construction Zones): a quoted $ITEM_DESC over many lines
        got = wrsr.parse_workshopconfig('$ITEM_TYPE WORKSHOP_ITEMTYPE_SCRIPT\n$ITEM_NAME "Loader"\n'
                                        '$ITEM_DESC "[h2]A new era[/h2]\n$NOT_A_KEY here\nlast line"\n$END\n')
        self.assertEqual(got["ITEM_DESC"], "[h2]A new era[/h2]\n$NOT_A_KEY here\nlast line")
        self.assertNotIn("NOT_A_KEY", got)
        self.assertIn("END", got)

    def test_item_types_read_as_words(self):
        for raw, want in (("WORKSHOP_ITEMTYPE_BUILDING", "Building"), ("WORKSHOP_ITEMTYPE_BUILDINGSKIN", "Building skin"),
                          ("WORKSHOP_ITEMTYPE_SCRIPT", "Script"), ("", "")):
            self.assertEqual(wrsr.item_type({"ITEM_TYPE": raw}), want)


class Scan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root, self.ws = mkinstall(self.tmp.name)

    def test_local_parked_and_workshop_mods(self):
        mkmod(self.root.joinpath(*wrsr.LOCAL), "mybuilding", "My building")
        mkmod(self.root.joinpath(*wrsr.PARKED), "oldmod")
        mkmod(self.ws, "2001", "Tram depot", item_id="2001", kind="WORKSHOP_ITEMTYPE_VEHICLE")
        (self.ws / "notanid").mkdir()
        mods = wrsr.scan(self.root, self.ws)
        self.assertEqual(sorted(mods), ["local:mybuilding", "local:oldmod", "ws:2001"])
        self.assertEqual(mods["local:mybuilding"]["name"], "My building")
        self.assertFalse(mods["local:mybuilding"]["parked"])
        self.assertTrue(mods["local:oldmod"]["parked"])
        self.assertEqual(mods["local:oldmod"]["name"], "oldmod")   # no name in its config: the folder name
        self.assertEqual((mods["ws:2001"]["source"], mods["ws:2001"]["tags"]), ("workshop", ["Vehicle"]))

    def test_install_detected_from_any_path_inside_it(self):
        self.assertEqual(detect.find_install_root(self.root / "media_soviet" / "workshop_wip", G), self.root)
        self.assertEqual(detect.workshop_dir_for(self.root, G), self.ws)


class Dependencies(unittest.TestCase):
    """Shapes copied from real Workshop items (skins, GRML and TesmioLoader plugins, recommendation links)."""

    def test_skin_needs_the_items_it_skins(self):
        text = "$ITEM_ID 3686234787\n$TARGET_BUILDING_SKIN 3680410410/douple_checkpoint 1_m.mtl 1_e.mtl\n" \
               "$TARGET_BUILDING_SKIN 3680410410/rail_gate2 1_m.mtl 1_e.mtl\n$END\n"
        self.assertEqual(wrsr.dependencies(wrsr.parse_workshopconfig(text), text, "3686234787"), ["3680410410"])

    def test_requires_in_the_description(self):
        for desc in ('"Fast-forward via the F9 overlay. Requires Glorious Republic Mod Loader (GRML, Workshop ID 3846999477)."',
                     '"[h2]Requirements[/h2] [b]WRSR 1.2.0.9, 64-bit Windows[/b], and '
                     '[url=https://steamcommunity.com/sharedfiles/filedetails/?id=3846999477]Loader[/url]"'):
            cfg = wrsr.parse_workshopconfig(f"$ITEM_DESC {desc}\n")
            self.assertEqual(wrsr.dependencies(cfg), ["3846999477"], desc)

    def test_recommendations_and_links_are_not_needs(self):
        cfg = wrsr.parse_workshopconfig(
            '$ITEM_DESC "I recommend this to go with this pack: [url=https://steamcommunity.com/sharedfiles/filedetails/?id=1872532994]'
            'Super Kzh[/url]\nZiS-5 pack can be found here: https://steamcommunity.com/sharedfiles/filedetails/?id=3103213865"\n')
        self.assertEqual(wrsr.dependencies(cfg), [])

    def test_tesmioloader_plugin_without_config_needs_the_loader(self):
        with tempfile.TemporaryDirectory() as t:
            root, ws = mkinstall(t)
            loader = mkmod(ws, "3773169177", "TesmioLoader", item_id="3773169177", kind="WORKSHOP_ITEMTYPE_SCRIPT")
            (loader / "tesmioloader").mkdir()
            (loader / "tesmioloader" / "tesmioloader.dll").write_bytes(b"x")
            plug = ws / "3848820629" / "tesmioloader" / "plugins"
            plug.mkdir(parents=True)
            (plug / "RoadworksTraffic.dll").write_bytes(b"x")
            (ws / "3848820629" / "README.md").write_text("# Roadworks Traffic 0.3.0\n\ntext\n", encoding="utf-8")
            mods = wrsr.scan(root, ws)
            self.assertEqual(mods["ws:3848820629"]["name"], "Roadworks Traffic 0.3.0")
            self.assertEqual(mods["ws:3848820629"]["dependencies"], ["3773169177"])
            self.assertEqual(mods["ws:3773169177"]["dependencies"], [])


class Installs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"MODMANAGER_CONFIG_DIR": str(Path(self.tmp.name) / "cfg")})
        p.start()
        self.addCleanup(p.stop)

    def test_a_game_with_no_install_is_reported_missing_and_a_set_folder_counts(self):
        from modmanager.server import Hub
        from modmanager.store import GlobalSettings
        root, _ = mkinstall(Path(self.tmp.name) / "lib")
        hub = Hub(gamelist=[G, games.CK3], settings=GlobalSettings(Path(self.tmp.name) / "g.json"),
                  overrides={"wrsr": {"game_dir": str(root)}})
        with mock.patch("modmanager.detect.detect_all", return_value=[]):
            self.assertEqual(hub.installs(), {})   # no scan asked for: nothing is hidden
            self.assertEqual(hub.scan_installs(), {"wrsr": True, "ck3": False})
        self.assertEqual(hub.index()["installed"], {"wrsr": True, "ck3": False})

    def test_a_set_game_program_counts_as_installed(self):
        from modmanager.server import Hub
        from modmanager.store import GlobalSettings
        exe = Path(self.tmp.name) / "game" / "ck3.exe"
        exe.parent.mkdir()
        exe.write_bytes(b"x")
        hub = Hub(gamelist=[G, games.CK3], settings=GlobalSettings(Path(self.tmp.name) / "g.json"),
                  overrides={"ck3": {"game_exe": str(exe)}, "wrsr": {"game_exe": str(exe.with_name("gone.exe"))}})
        with mock.patch("modmanager.detect.detect_all", return_value=[]):
            self.assertEqual(hub.scan_installs(), {"wrsr": False, "ck3": True})   # a program that is not there does not count
        hub = Hub(gamelist=[G, games.CK3], settings=GlobalSettings(Path(self.tmp.name) / "g.json"),
                  overrides={"ck3": {"user_dir": str(exe.parent)}, "wrsr": {"user_dir": str(exe.parent / "nope")}})
        with mock.patch("modmanager.detect.detect_all", return_value=[]):
            self.assertEqual(hub.scan_installs(), {"wrsr": False, "ck3": True})   # a set user folder counts the same way


class Apply(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root, self.ws = mkinstall(self.tmp.name)
        self.live = self.root.joinpath(*wrsr.LOCAL)
        self.off = self.root.joinpath(*wrsr.PARKED)

    def test_moves_folders_to_match_the_playset_and_back(self):
        mkmod(self.live, "a")
        mkmod(self.live, "b")
        mkmod(self.ws, "9", item_id="9")
        res = wrsr.apply(self.root, wrsr.scan(self.root, self.ws), ["local:a"])
        self.assertEqual((res["on"], res["off"], res["workshop_off"]), (["local:a"], ["local:b"], ["ws:9"]))
        self.assertTrue((self.live / "a").is_dir() and (self.off / "b").is_dir() and not (self.live / "b").exists())
        res = wrsr.apply(self.root, wrsr.scan(self.root, self.ws), ["local:a", "local:b", "ws:9"])
        self.assertEqual(res["moved"], [("local:b", "on")])
        self.assertTrue((self.live / "b" / wrsr.CONFIG).is_file())
        self.assertEqual((res["workshop_off"], res["subscribed"]), ([], "on"))

    def test_never_overwrites_and_never_moves_folders_from_elsewhere(self):
        mkmod(self.off, "a")
        (self.live / "a").mkdir()
        mods = wrsr.scan(self.root, self.ws)   # the copy in workshop_wip wins
        mods["local:a"] = dict(mods["local:a"], root=str(self.off / "a"))   # pretend the parked one is the known one
        res = wrsr.apply(self.root, mods, ["local:a"])
        self.assertIn("already exists", res["skipped"][0])
        elsewhere = Path(self.tmp.name) / "elsewhere"
        mkmod(Path(self.tmp.name), "elsewhere")
        res = wrsr.apply(self.root, {"local:elsewhere": {"source": "local", "root": str(elsewhere)}}, [])
        self.assertEqual((res["moved"], res["skipped"]), ([], ["elsewhere: not in workshop_wip"]))
        self.assertTrue(elsewhere.is_dir())


class WorkshopSwitch(unittest.TestCase):
    """Workshop items one by one: DISABLESUBSCRIBED in config.ini plus a link in workshop_wip per item that is on."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root, self.ws = mkinstall(self.tmp.name)
        self.live = self.root.joinpath(*wrsr.LOCAL)
        self.cfg = self.root.joinpath(*wrsr.GAME_CONFIG)
        for i in ("111", "222", "333"):
            mkmod(self.ws, i, f"Item {i}", item_id=i)

    def apply(self, on):
        return wrsr.apply(self.root, wrsr.scan(self.root, self.ws), on)

    def test_some_off_links_the_ones_on_and_switches_subscribed_items_off(self):
        res = self.apply(["ws:111", "ws:333"])
        self.assertEqual((res["workshop_on"], res["workshop_off"], res["subscribed"]), (["ws:111", "ws:333"], ["ws:222"], "off"))
        self.assertEqual(sorted(res["links"]), [("ws:111", "linked"), ("ws:333", "linked")])
        self.assertTrue(wrsr.subscribed_off(self.root))
        self.assertEqual(wrsr.workshop_link(self.live / "111"), "111")
        self.assertTrue((self.live / "111" / wrsr.CONFIG).is_file())   # the game reads the item through the link
        self.assertFalse((self.live / "222").exists())
        mods = wrsr.scan(self.root, self.ws)
        self.assertEqual(sorted(mods), ["ws:111", "ws:222", "ws:333"])   # a link is not a local mod
        self.assertEqual(self.apply(["ws:111", "ws:333"])["links"], [])   # nothing to do the second time

    def test_all_on_removes_the_links_only_and_switches_subscribed_items_back_on(self):
        self.apply(["ws:111"])
        res = self.apply(["ws:111", "ws:222", "ws:333"])
        self.assertEqual((res["subscribed"], res["links"]), ("on", [("ws:111", "removed")]))
        self.assertFalse(wrsr.subscribed_off(self.root))
        self.assertFalse((self.live / "111").exists())
        self.assertTrue((self.ws / "111" / wrsr.CONFIG).is_file())   # the Workshop item itself is untouched

    def test_none_on_is_vanilla_and_local_mods_still_count(self):
        mkmod(self.live, "mine", "Mine")
        res = self.apply(["local:mine"])
        self.assertEqual((res["workshop_on"], res["on"], res["subscribed"]), ([], ["local:mine"], "off"))
        self.assertEqual(sorted(p.name for p in self.live.iterdir()), ["mine"])

    def test_a_real_folder_with_the_same_id_is_left_alone(self):
        own = mkmod(self.live, "111", "My own copy", item_id="111")
        res = self.apply(["ws:111", "local:111"])
        self.assertIn("folder of your own", res["skipped"][0])
        self.assertTrue((own / wrsr.CONFIG).is_file())
        self.assertIsNone(wrsr.workshop_link(own))
        self.apply(["ws:111", "ws:222", "ws:333", "local:111"])   # all on: still not touched
        self.assertTrue((own / wrsr.CONFIG).is_file())

    def test_a_link_to_something_else_is_never_removed(self):
        other = Path(self.tmp.name) / "other" / "444"
        other.mkdir(parents=True)
        (other / "keep.txt").write_text("x")
        wrsr._make_link(other, self.live / "444")
        self.assertIsNone(wrsr.workshop_link(self.live / "444"))
        self.apply(["ws:111", "ws:222", "ws:333", "local:444"])
        self.apply(["ws:111", "local:444"])
        self.assertTrue((self.live / "444" / "keep.txt").is_file())

    def test_config_flag_changes_only_that_value(self):
        self.assertTrue(wrsr.set_subscribed_off(self.root, True))
        self.assertEqual(self.cfg.read_bytes(), CONFIG_INI.replace(b"DISABLESUBSCRIBED 0", b"DISABLESUBSCRIBED 1"))
        self.assertFalse(wrsr.set_subscribed_off(self.root, True))
        self.cfg.write_bytes(b"$INT DIRECTX11 1\r\n$END\r\n")
        wrsr.set_subscribed_off(self.root, True)
        self.assertEqual(self.cfg.read_bytes(), b"$INT DIRECTX11 1\r\n$INT DISABLESUBSCRIBED 1\r\n$END\r\n")

    def test_missing_config_is_made_from_the_default_one(self):
        self.cfg.unlink()
        self.assertFalse(wrsr.set_subscribed_off(self.root, False))
        self.assertFalse(self.cfg.exists())
        with self.assertRaises(ValueError):
            wrsr.set_subscribed_off(self.root, True)
        self.root.joinpath(*wrsr.GAME_CONFIG_DEFAULT).write_bytes(CONFIG_INI)
        wrsr.set_subscribed_off(self.root, True)
        self.assertTrue(wrsr.subscribed_off(self.root))


class App(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        r = Path(self.tmp.name)
        p = mock.patch.dict(os.environ, {"MODMANAGER_CONFIG_DIR": str(r / "cfg")})
        p.start()
        self.addCleanup(p.stop)
        self.root, self.ws = mkinstall(r / "lib")
        mkmod(self.root.joinpath(*wrsr.LOCAL), "a", "Mod A")
        mkmod(self.root.joinpath(*wrsr.LOCAL), "b", "Mod B")
        self.app = GameApp(G, game_dir=str(self.root), workshop_dir=str(self.ws), autodetect=False,
                           store=Store(r / "playsets.json"), library=Library(r / "library.json"))

    def test_user_folder_is_media_soviet_and_mods_are_read(self):
        self.assertEqual(self.app.user_dir, self.root / "media_soviet")
        self.assertEqual(sorted(self.app.mods), ["local:a", "local:b"])
        self.assertIsNone(self.app._launcher_source())
        self.assertIn("steam://run/784150", self.app._play_via())

    def test_play_moves_the_switched_off_mod_and_starts_through_steam(self):
        pid = self.app.store.create("T", ["local:a"], [])
        with mock.patch("modmanager.launch.webbrowser.open") as opened:
            res = self.app.launch(pid)
        opened.assert_called_once_with("steam://run/784150")
        self.assertEqual((res["via"], res["written"]), ("steam", 1))
        self.assertTrue(self.root.joinpath(*wrsr.PARKED, "b").is_dir())
        self.assertTrue(self.app.mods["local:b"]["parked"])

    def test_play_starts_the_game_program_directly_without_the_setup_menu(self):
        (self.root / "SOVIET64.exe").write_bytes(b"MZ")
        (self.root / "SOVIET.exe").write_bytes(b"MZ")
        pid = self.app.store.create("T", ["local:a"], [])
        self.assertIn("SOVIET64.exe (directly", self.app._play_via())
        with mock.patch("modmanager.launch.subprocess.Popen") as popen,                 mock.patch("modmanager.launch.webbrowser.open") as opened:
            res = self.app.launch(pid)
            self.app.wrsr_graphics({"action": "save", "exe": "SOVIET.exe", "values": {}})
            self.app.launch(pid)
        opened.assert_not_called()
        self.assertEqual(res["via"], "exe")
        first, second = (c.args[0][0] for c in popen.call_args_list)
        self.assertEqual((Path(first).name, Path(second).name), ("SOVIET64.exe", "SOVIET.exe"))
        self.assertEqual(popen.call_args.kwargs["cwd"], str(self.root))
        self.assertEqual(popen.call_args.kwargs["env"]["SteamAppId"], "784150")

    def test_a_missing_chosen_program_falls_back(self):
        (self.root / "SOVIET64.exe").write_bytes(b"MZ")
        self.app.store.update_settings(wrsr_exe="SOVIET.exe")
        self.assertEqual(Path(self.app._wrsr_exe()).name, "SOVIET64.exe")
        (self.root / "SOVIET64.exe").unlink()
        self.assertIsNone(self.app._wrsr_exe())   # neither there: through Steam
        with self.assertRaises(ValueError):
            self.app.store.update_settings(wrsr_exe="evil.exe")
        with self.assertRaises(ValueError):
            self.app.wrsr_graphics({"action": "save", "exe": "SOVIET32.exe"})

    def test_speed256x_is_not_started_with_directx_11_0(self):
        (self.root / "SOVIET.exe").write_bytes(b"MZ")
        self.app.store.update_settings(wrsr_exe="SOVIET.exe", speed256x=True)
        pid = self.app.store.create("T", ["local:a"], [])
        with mock.patch("modmanager.launch.subprocess.Popen"),                 mock.patch("modmanager.wrinject.dll_path", return_value=Path("x.dll")),                 mock.patch("modmanager.wrinject.start_background") as bg:
            res = self.app.launch(pid)
        bg.assert_not_called()
        self.assertFalse(res["speed256x"])
        self.assertTrue(any("DirectX 11.1" in n for n in res["notes"]))

    def test_graphics_settings_read_and_save(self):
        g = self.app.wrsr_graphics({"action": "read"})
        self.assertEqual(g["exe"], "SOVIET64.exe")
        self.assertIn("GRAPHIC_SHADOWDETAIL", [s["key"] for s in g["settings"]])
        self.app.wrsr_graphics({"action": "save", "values": {"GRAPHIC_SHADOWDETAIL": 4, "RESOLUTION": "2560x1440"}})
        cur = wrgraphics.parse(self.root.joinpath(*wrsr.GAME_CONFIG).read_bytes())
        self.assertEqual((cur["GRAPHIC_SHADOWDETAIL"], cur["RESOLUTIONX"], cur["RESOLUTIONY"]), (4, 2560, 1440))

    def test_install_and_uninstall_say_what_to_do_instead(self):
        with self.assertRaises(ValueError):
            self.app.install_zip("x.zip", "x")
        with self.assertRaises(ValueError):
            self.app.uninstall("local:a")


if __name__ == "__main__":
    unittest.main()


class OpenUrl(unittest.TestCase):
    def test_browser_true_opens_nothing_on_any_system(self):
        from modmanager import launch, workshop
        with mock.patch.dict(os.environ, {"BROWSER": "true"}), mock.patch.object(launch.webbrowser, "open") as op:
            self.assertFalse(launch.open_url("steam://run/1"))
            launch.start(games.CK3, None, [])
            workshop.open_pages(["2225801301"], delay=0)
            op.assert_not_called()
        with mock.patch.dict(os.environ, {"BROWSER": ""}), mock.patch.object(launch.webbrowser, "open", return_value=True) as op:
            self.assertTrue(launch.open_url("steam://run/1"))
            workshop.open_pages(["2225801301"], delay=0)
            self.assertEqual(op.call_count, 2)
