"""W&R Graphics settings: the game's setup-menu choices read from and written to media_soviet/config.ini."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modmanager import wrgraphics

CFG = (b"$INT DIRECTX11 1\r\n$INT MONITOR 0\r\n$INT RESOLUTIONX 1920\r\n$INT RESOLUTIONY 1080\r\n$INT WINDOWED 1\r\n"
       b"$INT GRAPHIC_DRAWDISTANCE 7000\r\n$INT GRAPHIC_SHADOWDETAIL 4\r\n$INT GRAPHIC_AA -1\r\n"
       b"$TEXT LANGUAGE2 auto\r\n$TEXT HOTKEY_00 null\r\n$END\r\n")


class Graphics(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "media_soviet").mkdir()
        self.cfg = self.root / "media_soviet" / "config.ini"
        self.cfg.write_bytes(CFG)
        p = mock.patch.object(wrgraphics, "resolutions", return_value=[(2560, 1440), (1920, 1080)])
        p.start()
        self.addCleanup(p.stop)

    def test_read_shows_current_values_and_the_menus_choices(self):
        g = wrgraphics.read(self.root)
        s = {x["key"]: x for x in g["settings"]}
        self.assertEqual(s["GRAPHIC_DRAWDISTANCE"]["value"], 7000)
        self.assertEqual([c["label"] for c in s["GRAPHIC_DRAWDISTANCE"]["choices"]], ["Normal", "High", "Cinematic"])
        self.assertEqual(s["GRAPHIC_AA"]["choices"][0], {"value": -1, "label": "FXAA"})
        self.assertIsNone(s["GRAPHIC_GRASS"]["value"])   # not in this file
        self.assertEqual((g["resolution"], g["resolutions"]), ("1920x1080", ["2560x1440", "1920x1080"]))
        self.assertEqual(g["language"], "auto")
        self.assertIn("sovietGerman.btf", [x["value"] for x in g["languages"]])
        self.assertEqual(g["exe"], "SOVIET64.exe")
        self.assertFalse(g["made"])

    def test_an_unknown_value_is_shown_as_custom_not_lost(self):
        self.cfg.write_bytes(CFG.replace(b"DRAWDISTANCE 7000", b"DRAWDISTANCE 9000"))
        s = {x["key"]: x for x in wrgraphics.read(self.root)["settings"]}
        self.assertEqual(s["GRAPHIC_DRAWDISTANCE"]["choices"][-1], {"value": 9000, "label": "Custom (9000)"})

    def test_write_changes_only_those_values_and_keeps_line_ends(self):
        changed = wrgraphics.write(self.root, {"GRAPHIC_SHADOWDETAIL": 2, "WINDOWED": 0, "RESOLUTION": "2560x1440",
                                               "LANGUAGE2": "sovietGerman.btf", "MONITOR": 0})
        self.assertEqual(sorted(changed), ["GRAPHIC_SHADOWDETAIL", "LANGUAGE2", "RESOLUTIONX", "RESOLUTIONY", "WINDOWED"])
        want = (CFG.replace(b"SHADOWDETAIL 4", b"SHADOWDETAIL 2").replace(b"WINDOWED 1", b"WINDOWED 0")
                .replace(b"RESOLUTIONX 1920", b"RESOLUTIONX 2560").replace(b"RESOLUTIONY 1080", b"RESOLUTIONY 1440")
                .replace(b"LANGUAGE2 auto", b"LANGUAGE2 sovietGerman.btf"))
        self.assertEqual(self.cfg.read_bytes(), want)

    def test_a_missing_key_goes_before_end(self):
        wrgraphics.write(self.root, {"GRAPHIC_GRASS": 2})
        self.assertTrue(self.cfg.read_bytes().endswith(b"$INT GRAPHIC_GRASS 2\r\n$END\r\n"))

    def test_values_outside_the_menu_are_refused_and_nothing_is_written(self):
        for bad in ({"GRAPHIC_SHADOWDETAIL": 9}, {"GRAPHIC_DRAWDISTANCE": 5000}, {"WINDOWED": 2}, {"WINDOWED": True},
                    {"DIRECTX11": 0}, {"HOTKEY_00": 1}, {"RESOLUTION": "big"}, {"RESOLUTION": "1x1"},
                    {"LANGUAGE2": "../x"}, {"GRAPHIC_AA": "0"}):
            with self.assertRaises(ValueError, msg=bad):
                wrgraphics.write(self.root, {"GRAPHIC_GRASS": 1, **bad})
        self.assertEqual(self.cfg.read_bytes(), CFG)

    def test_no_config_yet_is_made_from_the_default(self):
        self.cfg.rename(self.root / "media_soviet" / "config_default.ini")
        self.assertTrue(wrgraphics.read(self.root)["made"])
        wrgraphics.write(self.root, {})
        self.assertEqual(self.cfg.read_bytes(), CFG)
        (self.root / "media_soviet" / "config_default.ini").unlink()
        self.cfg.unlink()
        with self.assertRaises(ValueError):
            wrgraphics.read(self.root)

    def test_exes_say_which_are_there(self):
        (self.root / "SOVIET64.exe").write_bytes(b"MZ")
        g = wrgraphics.read(self.root, "SOVIET.exe")
        self.assertEqual(g["exe"], "SOVIET.exe")
        self.assertEqual({e["value"]: e["found"] for e in g["exes"]}, {"SOVIET64.exe": True, "SOVIET.exe": False})
        self.assertEqual(wrgraphics.read(self.root, "x.exe")["exe"], "SOVIET64.exe")


if __name__ == "__main__":
    unittest.main()
