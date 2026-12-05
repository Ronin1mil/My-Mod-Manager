"""GET /api/selfcheck: one report of what works, changing nothing."""
import json
import unittest

from tests.test_server import APP_WIDE, Base


class SelfCheck(Base):
    def get_check(self):
        st, body, _ = self.req("GET", "/api/selfcheck")
        self.assertEqual(st, 200, body)
        return body

    def setUp(self):
        super().setUp()
        self.assertNotIn("/api/selfcheck", APP_WIDE)   # app-wide route: no game id in it
        self.scoped = lambda p: p

    def by_name(self, body):
        return {c["name"]: c for c in body["games"][0]["checks"]}

    def test_reports_the_app_and_the_open_game(self):
        before = sorted(p.name for p in self.r.rglob("*"))
        body = self.get_check()
        self.assertEqual(sorted(p.name for p in self.r.rglob("*")), before)   # nothing written or left behind
        self.assertIn(body["status"], ("ok", "warn", "fail"))
        self.assertEqual(sum(body["count"].values()), len(body["checks"]) + len(body["games"][0]["checks"]))
        self.assertEqual({c["name"]: c["status"] for c in body["checks"]}, {"app data folder": "ok", "Python": "ok"})
        g = self.by_name(body)
        self.assertTrue(body["games"][0]["opened"])
        self.assertEqual(g["user folder"]["status"], "ok")
        self.assertEqual(g["Workshop folder"]["status"], "warn")   # /none does not exist
        self.assertEqual((g["mods found"]["status"], g["mods found"]["detail"]), ("ok", "4 mods"))
        self.assertEqual(g["load file"]["status"], "warn")   # never played in this test
        self.assertIn("playsets file", g)
        json.dumps(body)

    def test_a_missing_user_folder_fails(self):
        self.app.user_dir = self.r / "gone"
        body = self.get_check()
        self.assertEqual(self.by_name(body)["user folder"]["status"], "fail")
        self.assertEqual(body["status"], "fail")

    def test_a_game_check_that_breaks_is_reported_not_raised(self):
        self.app.selfcheck = lambda: 1 / 0
        g = self.get_check()["games"][0]["checks"]
        self.assertEqual((g[0]["status"], g[0]["detail"][:17]), ("fail", "ZeroDivisionError"))


if __name__ == "__main__":
    unittest.main()
