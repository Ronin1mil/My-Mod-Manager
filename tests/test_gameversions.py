"""Game version dates from Steam announcements (gameversions.py) and the Workshop dates the Library's
"Up to date only" filter uses (GameApp._ws_times, state()["mods"][i]["updated"])."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modmanager import gameversions, games, wrsr
from modmanager.library import Library
from modmanager.server import GameApp
from modmanager.store import Store

NEWS = {"appnews": {"newsitems": [
    {"date": 300, "title": "Update 1.2.0.9 – Fixes", "contents": "fixed things"},
    {"date": 250, "title": "Space Program is Released!", "contents": "no number here"},
    {"date": 200, "title": "Update 1.1.1.13 – New Buildings", "contents": "also mentions patch 1.1.1.12"},
    {"date": 100, "title": "Report for the Community", "contents": "Update 1.1.0.7 is coming"},
    {"date": 50, "title": "New version 1.0.0.2", "contents": ""},
    {"date": "bad", "title": "Update 9.9.9"},
    "junk",
]}}


class Parse(unittest.TestCase):
    def setUp(self):
        gameversions._cache.clear()

    def test_each_version_gets_the_first_post_naming_it_newest_first(self):
        got = gameversions.parse(NEWS["appnews"]["newsitems"])
        self.assertEqual([(v["version"], v["date"]) for v in got], [("1.2", 300), ("1.1", 100), ("1.0", 50)])
        self.assertEqual(got[1]["title"], "Report for the Community")   # the number was in the text, not the title

    def test_versions_sort_as_numbers(self):
        got = gameversions.parse([{"date": 1, "title": "Update 1.10.0"}, {"date": 2, "title": "Update 1.9.3"}])
        self.assertEqual([v["version"] for v in got], ["1.10", "1.9"])

    def test_fetch_asks_once_then_keeps_the_answer(self):
        calls = []
        get = lambda url: calls.append(url) or NEWS
        self.assertEqual(gameversions.fetch("784150", get, now=1000)[0]["version"], "1.2")
        gameversions.fetch("784150", get, now=1000 + 60)
        self.assertEqual(len(calls), 1)
        self.assertIn("appid=784150", calls[0])
        gameversions.fetch("784150", get, now=1000 + gameversions.KEEP_SECS + 1)
        self.assertEqual(len(calls), 2)

    def test_bad_app_id_and_odd_answers_raise_value_error(self):
        with self.assertRaises(ValueError):
            gameversions.fetch("", lambda url: NEWS)
        with self.assertRaises(ValueError):
            gameversions.fetch("1;x", lambda url: NEWS)
        with self.assertRaises(ValueError):
            gameversions.fetch("123", lambda url: {"nope": 1})


ACF = """"AppWorkshop"
{
	"appid"		"784150"
	"WorkshopItemsInstalled"
	{
		"111"
		{
			"size"		"10"
			"timeupdated"		"1700000000"
		}
		"222"
		{
			"timeupdated"		"1600000000"
		}
	}
}
"""


class Dates(unittest.TestCase):
    def setUp(self):
        gameversions._cache.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        r = Path(self.tmp.name)
        p = mock.patch.dict(os.environ, {"MODMANAGER_CONFIG_DIR": str(r / "cfg")})
        p.start()
        self.addCleanup(p.stop)
        root = r / "steamapps/common/SovietRepublic"
        root.joinpath(*games.WRSR.install_marker).mkdir(parents=True)
        root.joinpath(*wrsr.LOCAL, "mine").mkdir(parents=True)
        self.ws = r / "steamapps/workshop/content/784150"
        for i in ("111", "222", "333"):
            (self.ws / i).mkdir(parents=True)
            (self.ws / i / wrsr.CONFIG).write_text(f"$ITEM_ID {i}\n$ITEM_NAME \"Item {i}\"\n")
        self.acf = r / "steamapps/workshop/appworkshop_784150.acf"
        self.acf.write_text(ACF)
        self.app = GameApp(games.WRSR, game_dir=str(root), workshop_dir=str(self.ws), autodetect=False,
                           store=Store(r / "playsets.json"), library=Library(r / "library.json"))

    def updated(self):
        return {m["id"]: m.get("updated") for m in self.app.state()["mods"]}

    def test_workshop_mods_get_the_date_of_their_installed_version_local_mods_none(self):
        self.assertEqual(self.updated(), {"ws:111": 1700000000, "ws:222": 1600000000, "ws:333": None, "local:mine": None})

    def test_dates_are_read_again_when_steam_rewrites_its_record(self):
        self.updated()
        self.acf.write_text(ACF.replace("1600000000", "1650000000"))
        os.utime(self.acf, ns=(1, 10 ** 18))
        self.assertEqual(self.updated()["ws:222"], 1650000000)

    def test_game_versions_go_through_the_app(self):
        self.assertEqual(self.app.game_versions(lambda url: NEWS)["versions"][0]["version"], "1.2")


if __name__ == "__main__":
    unittest.main()
