"""Switching playsets must be a lookup, not a new scan: conflict answers are kept, a scan nobody waits for any more stops,
coming back to the window costs nothing when no mod changed, and what was parsed survives a restart."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from modmanager import games, scan
from modmanager.server import GameApp, Hub
from modmanager.store import GlobalSettings
from tests.helpers import mkmod


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = Path(self.tmp.name)
        p = mock.patch.dict(os.environ, {"MODMANAGER_CONFIG_DIR": str(self.r / "cfg")})
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        self.user = self.r / "user"
        for n in "ABC":
            mkmod(self.user, n, files={"common/traits/t.txt": f"shared = {{ }}\nonly_{n} = {{ }}\n", f"events/{n}.txt": "e = { }"})
        self.app = GameApp(games.VIC3, user_dir=str(self.user), workshop_dir=str(self.r / "ws"), autodetect=False)
        self.ids = sorted(self.app.mods)
        self.p1 = self.app.store.create("one", self.ids)
        self.p2 = self.app.store.create("two", self.ids[:2])


class Switching(_Base):
    def test_a_second_visit_returns_the_same_answer_without_scanning(self):
        first = self.app.conflicts_job(self.p1)()
        with mock.patch("modmanager.scan.find_conflicts", side_effect=AssertionError("scanned again")):
            again = self.app.conflicts_job(self.p1)()
        self.assertIs(first, again)
        self.assertTrue(any(c["kind"] == "definition" for c in first["conflicts"]))

    def test_another_playset_with_another_order_is_its_own_answer(self):
        a = self.app.conflicts_job(self.p1)()
        b = self.app.conflicts_job(self.p2)()
        self.assertIsNot(a, b)
        self.assertEqual(len({m for c in a["conflicts"] if c["kind"] == "definition" for m in c["mods"]}), 3)
        self.assertEqual(len({m for c in b["conflicts"] if c["kind"] == "definition" for m in c["mods"]}), 2)
        self.assertIs(a, self.app.conflicts_job(self.p1)())

    def test_a_full_rescan_forgets_answers_but_a_light_one_with_no_change_keeps_them(self):
        a = self.app.conflicts_job(self.p1)()
        gen = self.app.scan_gen
        self.assertFalse(self.app.rescan(light=True))
        self.assertEqual(self.app.scan_gen, gen)
        self.assertIs(a, self.app.conflicts_job(self.p1)())
        self.app.rescan()   # the Rescan button: files inside mods may have changed
        self.assertGreater(self.app.scan_gen, gen)
        self.assertIsNot(a, self.app.conflicts_job(self.p1)())

    def test_a_light_rescan_that_finds_a_new_mod_starts_over(self):
        a = self.app.conflicts_job(self.p1)()
        gen = self.app.scan_gen
        mkmod(self.user, "D", files={"common/traits/t.txt": "shared = { }"})
        self.assertTrue(self.app.rescan(light=True))
        self.assertGreater(self.app.scan_gen, gen)
        self.assertIsNot(a, self.app.conflicts_job(self.p1)())

    def test_a_file_removed_from_a_mod_is_noticed_after_a_rescan(self):
        clash = lambda res: next(c for c in res["conflicts"] if c["kind"] == "file" and c["path"] == "common/traits/t.txt")
        self.assertIn("local:C", clash(self.app.conflicts_job(self.p1)())["mods"])
        (self.user / "mod/C/common/traits/t.txt").unlink()
        self.assertIn("local:C", clash(self.app.conflicts_job(self.p1)())["mods"])   # not until the mods are read again
        self.app.rescan()
        self.assertNotIn("local:C", clash(self.app.conflicts_job(self.p1)())["mods"])

    def test_a_newer_request_stops_the_older_scan(self):
        real = scan.prefetch
        seen = threading.Event()
        gate = threading.Event()

        def slow(*a, **k):
            seen.set()
            gate.wait(5)
            return real(*a, **k)

        out = {}
        with mock.patch("modmanager.scan.prefetch", slow):
            old = self.app.conflicts_job(self.p1)
            t = threading.Thread(target=lambda: out.update(old=old()))
            t.start()
            self.assertTrue(seen.wait(5))
            new = self.app.conflicts_job(self.p2)   # the user clicked another playset
            gate.set()
            t.join(10)
            res = new()
        self.assertTrue(out["old"].get("cancelled"))
        self.assertTrue(out["old"]["pending"])
        self.assertFalse(res.get("cancelled"))
        self.assertFalse(res["pending"])

    def test_a_cancelled_scan_is_not_remembered(self):
        with mock.patch("modmanager.scan.find_conflicts", side_effect=scan.ScanCancelled()):
            self.assertTrue(self.app.conflicts_job(self.p1)()["cancelled"])
        self.assertFalse(self.app.conflicts_job(self.p1)().get("cancelled"))

    def test_the_background_scan_gives_way_to_the_user(self):
        bg = self.app.conflicts_job(self.p1, background=True)
        self.app.conflicts_job(self.p2)   # a request from the user arrives before the background scan runs
        self.assertTrue(bg().get("cancelled"))

    def test_the_background_scan_fills_every_playset(self):
        self.app.prewarm_lock = threading.RLock()
        self.app.start_prewarm()
        self.app._prewarm.join(20)
        self.assertFalse(self.app._prewarm.is_alive())
        with mock.patch("modmanager.scan.find_conflicts", side_effect=AssertionError("scanned again")):
            self.app.conflicts_job(self.p1)()
            self.app.conflicts_job(self.p2)()
        self.assertTrue(list((self.app.parse_cache_file().parent / "parse-cache").glob("*.json.gz")))

    def test_no_background_work_unless_a_hub_asks_for_it(self):
        self.app.start_prewarm()
        self.assertIsNone(self.app._prewarm)

    def test_a_hub_that_asks_starts_it_for_each_game(self):
        hub = Hub(settings=GlobalSettings(self.r / "g.json"), gamelist=[games.VIC3], prewarm=True,
                  factory=lambda g, **kw: GameApp(g, user_dir=str(self.user), workshop_dir=str(self.r / "ws"), autodetect=False))
        app = hub.app("vic3")
        self.assertIs(app.prewarm_lock, hub.lock)
        app._prewarm.join(20)
        self.assertFalse(app._prewarm.is_alive())


class Boot(_Base):
    """The start-up pass: everything slow is done, and reported, before the window opens."""

    def _hub(self):
        return Hub(settings=GlobalSettings(self.r / "g.json"), gamelist=[games.VIC3],
                   factory=lambda g, **kw: GameApp(g, user_dir=str(self.user), workshop_dir=str(self.r / "ws"), autodetect=False))

    def test_boot_works_out_every_playset_and_says_what_it_does(self):
        from modmanager.server import boot
        hub = self._hub()
        hub.settings.update(last_game="vic3")
        app = hub.app("vic3")
        for ps in list(app.store.data["playsets"]):
            app.store.delete(ps)
        a = app.store.create("one", self.ids)
        b = app.store.create("two", self.ids[:2])
        said = []
        boot(hub, said.append)
        text = "\n".join(said)
        self.assertIn("Victoria 3: 3 mods", text)
        self.assertIn("worker process", text)
        self.assertIn('playset "one" checked', text)
        self.assertIn('playset "two" checked', text)
        self.assertTrue(said[-1].startswith("Ready"))
        with mock.patch("modmanager.scan.find_conflicts", side_effect=AssertionError("scanned again")):
            app.conflicts_job(a)()
            app.conflicts_job(b)()
        self.assertTrue(list((app.parse_cache_file().parent / "parse-cache").glob("*.json.gz")), "what was read is saved for the next start")

    def _two_playsets(self, hub):
        hub.settings.update(last_game="vic3")
        app = hub.app("vic3")
        for ps in list(app.store.data["playsets"]):
            app.store.delete(ps)
        return app, app.store.create("one", self.ids), app.store.create("two", self.ids[:2])

    def test_worker_answers_are_the_same_as_working_it_out_here(self):
        from modmanager.server import boot
        hub = self._hub()
        app, a, b = self._two_playsets(hub)
        boot(hub, lambda _t: None)
        from_workers = [app.conflicts_job(p)() for p in (a, b)]
        app._results.clear()
        here = [app.conflicts_job(p)() for p in (a, b)]
        self.assertEqual(from_workers, here)
        self.assertTrue(any(c["kind"] == "definition" for c in here[0]["conflicts"]))

    def test_without_workers_every_playset_is_checked_here_in_order(self):
        from modmanager.server import boot
        hub = self._hub()
        app, a, b = self._two_playsets(hub)
        said = []
        with mock.patch.dict(os.environ, {"MODMANAGER_BOOT_PROCS": "0"}):
            boot(hub, said.append)
        text = "\n".join(said)
        self.assertNotIn("worker process", text)
        self.assertIn('playset 2 of 2 "two"', text)
        self.assertEqual(len(app._results), 2)

    def test_a_worker_that_cannot_start_or_fails_is_done_here_instead(self):
        from modmanager import bootworker
        from modmanager.server import boot
        for broken in (mock.patch.object(bootworker, "start", side_effect=OSError("no python")),
                       mock.patch.object(bootworker, "RUN", "import sys; sys.exit(3)")):
            hub = self._hub()
            app, a, b = self._two_playsets(hub)
            said = []
            with broken:
                boot(hub, said.append)
            self.assertTrue(said[-1].startswith("Ready"))
            self.assertEqual(len(app._results), 2, said)
            with mock.patch("modmanager.scan.find_conflicts", side_effect=AssertionError("scanned again")):
                app.conflicts_job(a)()

    def test_answers_for_mods_that_changed_meanwhile_are_not_taken(self):
        from modmanager import bootworker
        hub = self._hub()
        app, a, b = self._two_playsets(hub)
        job = app.warm_job()
        answer = bootworker.run(job)
        mkmod(self.user, "D", files={"common/traits/d.txt": "shared = { }"})
        app.rescan()
        self.assertEqual(app.adopt_warm(job, answer), 0)
        self.assertEqual(app._results, {})

    def test_playsets_are_shared_out_by_size_and_none_is_lost(self):
        from modmanager import bootworker
        ps = lambda name, n: {"name": name, "order": [f"m{i}" for i in range(n)], "key": name}
        big = {"mods": {}, "playsets": [ps(f"b{i}", 50) for i in range(6)]}
        small = {"mods": {}, "playsets": [ps("s1", 1), ps("s2", 2)]}
        parts = bootworker.split([big, small], 6)
        self.assertEqual(sorted(p["name"] for _, j in parts for p in j["playsets"]),
                         sorted(p["name"] for p in big["playsets"] + small["playsets"]))
        per_game = [sum(1 for n, _ in parts if n == g) for g in (0, 1)]
        self.assertGreater(per_game[0], per_game[1], "the game with more work gets more workers")
        self.assertEqual(per_game[1], 1)
        self.assertTrue(all(j["playsets"] for _, j in parts), "no empty worker")
        self.assertTrue(2 <= bootworker.worker_count() <= bootworker.MAX_PROCS)
        for cores, threads, free, want in ((1, 1, 0, 2), (8, 8, 0, 8), (8, 16, 0, 8), (4, 8, 0, 4), (6, 12, 0, 6),
                                           (64, 128, 0, 8), (16, 32, 8000, 8), (16, 32, 1200, 3), (16, 32, 100, 2)):
            with mock.patch.object(bootworker.scan, "physical_cores", return_value=cores), \
                    mock.patch.object(bootworker.os, "cpu_count", return_value=threads), \
                    mock.patch.object(bootworker, "free_memory_mb", return_value=free):
                self.assertEqual(bootworker.worker_count(), want, (cores, threads, free))
        for value, want in (("1", 1), ("12", 12), ("99", bootworker.MAX_PROCS)):
            with mock.patch.dict(os.environ, {"MODMANAGER_BOOT_WORKERS": value}), \
                    mock.patch.object(bootworker, "free_memory_mb", return_value=100):
                self.assertEqual(bootworker.worker_count(), want, value)
        with mock.patch.dict(os.environ, {"MODMANAGER_BOOT_WORKERS": "lots"}), \
                mock.patch.object(bootworker.scan, "physical_cores", return_value=8), \
                mock.patch.object(bootworker.os, "cpu_count", return_value=8), \
                mock.patch.object(bootworker, "free_memory_mb", return_value=0):
            self.assertEqual(bootworker.worker_count(), 8, "a value that is not a number is ignored")

    def test_boot_does_nothing_for_a_game_never_used(self):
        from modmanager.server import boot
        hub = Hub(settings=GlobalSettings(self.r / "g.json"), gamelist=[games.CK3])
        said = []
        boot(hub, said.append)   # no last game, no folder for it yet
        self.assertEqual(said, [])
        self.assertNotIn("ck3", hub.apps)

    def test_after_boot_changes_are_worked_out_in_the_background_again(self):
        hub = self._hub()
        app = hub.app("vic3")
        self.assertIsNone(app.prewarm_lock)
        hub.enable_prewarm()
        self.assertIs(app.prewarm_lock, hub.lock)


class SavedAnswers(_Base):
    """A start where a playset's mods did not change takes the answer saved at the last start; any change to what the check
    reads (a file changed, added or removed, the load order, the checking code) means it is checked again."""

    def setUp(self):
        super().setUp()
        hub = Boot._hub(self)
        hub.settings.update(last_game="vic3")
        app = hub.app("vic3")
        for ps in list(app.store.data["playsets"]):
            app.store.delete(ps)
        self.a, self.b = app.store.create("one", self.ids), app.store.create("two", self.ids[:2])   # "two" has no mod C

    def _start(self):
        """A fresh app start: -> (what it said, the answers of both playsets)"""
        from modmanager.server import boot
        hub = Boot._hub(self)
        hub.settings.update(last_game="vic3")
        said = []
        boot(hub, said.append)
        app = hub.app("vic3")
        with mock.patch("modmanager.scan.find_conflicts", side_effect=AssertionError("not worked out at start-up")):
            return "\n".join(said), [app.conflicts_job(p)() for p in (self.a, self.b)]

    def _mod(self, n):
        return self.user / "mod" / n

    def test_an_unchanged_start_takes_the_saved_answers_and_they_are_the_same(self):
        said, first = self._start()
        self.assertIn('playset "one" checked', said)
        said, again = self._start()
        self.assertIn("2 of 2 playsets unchanged", said)
        self.assertNotIn("checked (", said)
        self.assertEqual(again, first, "an answer read back is the very same as the one worked out")
        self.assertTrue(any(c["kind"] == "definition" for c in again[0]["conflicts"]))

    def test_a_changed_added_or_removed_file_is_checked_again(self):
        _, first = self._start()
        t = self._mod("C") / "common" / "traits" / "t.txt"
        changes = [
            ("same size, new time", lambda: (t.write_text(t.read_text().replace("only_C", "only_D")),
                                             os.utime(t, ns=(t.stat().st_atime_ns, t.stat().st_mtime_ns + 10 ** 9)))),
            ("added file", lambda: (self._mod("C") / "common" / "traits" / "more.txt").write_text("only_A = { }\n")),
            ("added file the check does not read", lambda: (self._mod("C") / "gfx").mkdir() or (self._mod("C") / "gfx" / "x.dds").write_text("x")),
            ("removed file", lambda: (self._mod("C") / "events" / "C.txt").unlink()),
        ]
        for what, change in changes:
            change()
            said, now = self._start()
            self.assertIn('playset "one" checked', said, what)
            self.assertNotIn('playset "two" checked', said, f"{what}: the playset without mod C is unchanged")
            self.assertIn("1 of 2 playsets unchanged", said, what)
            self.assertEqual(now[1], first[1], what)
        keys = {c["path"] for c in now[0]["conflicts"]}
        self.assertIn("common/traits: only_A", keys, "the added file's clash is in the new answer")

    def test_a_new_load_order_or_other_checking_code_is_checked_again(self):
        self._start()
        hub = Boot._hub(self)
        app = hub.app("vic3")
        app.store.update(self.b, mods=list(reversed(self.ids[:2])))
        said, _ = self._start()
        self.assertIn('playset "two" checked', said)
        self.assertNotIn('playset "one" checked', said)
        with mock.patch.object(scan, "_code_stamp", "other code"):
            said, _ = self._start()
        self.assertIn('playset "one" checked', said)
        self.assertIn('playset "two" checked', said)

    def test_a_mod_new_since_the_last_start_is_hashed_too(self):
        self._start()
        roots = self.r / "cfg" / "parse-cache" / "fingerprint-folders.json"
        self.assertEqual(len(json.loads(roots.read_text(encoding="utf-8"))), 3, "the folders hashed are kept for the next start")
        mkmod(self.user, "D", files={"common/traits/d.txt": "only_A = { }\n"})
        hub = Boot._hub(self)
        app = hub.app("vic3")
        new = [m for m in app.mods if m not in self.ids]
        app.store.update(self.a, mods=self.ids + new)
        said, now = self._start()
        self.assertIn('playset "one" checked', said)
        self.assertIn("1 of 2 playsets unchanged", said)
        self.assertIn("common/traits: only_A", {c["path"] for c in now[0]["conflicts"]})
        self.assertEqual(len(json.loads(roots.read_text(encoding="utf-8"))), 4)
        said, _ = self._start()
        self.assertIn("2 of 2 playsets unchanged", said)

    def test_a_damaged_answers_file_is_a_normal_start(self):
        self._start()
        for f in (self.r / "cfg" / "parse-cache").glob("answers-*.json.gz"):
            f.write_bytes(b"not gzip")
        said, now = self._start()
        self.assertIn('playset "one" checked', said)
        self.assertTrue(now[0]["conflicts"])


class ParseCache(unittest.TestCase):
    NAMES = ("_parse_cache", "_shard_loaded", "_shard_members", "_root_of", "_dirty_shards")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        saved = {n: (getattr(scan, n).copy()) for n in self.NAMES}
        saved["_shard_members"] = {k: set(v) for k, v in scan._shard_members.items()}
        old_dir = scan._cache_dir

        def restore():
            for n, v in saved.items():
                cur = getattr(scan, n)
                cur.clear()
                cur.update(v)
            scan._cache_dir = old_dir
        self.addCleanup(restore)
        for n in self.NAMES:
            getattr(scan, n).clear()
        self.cache = self.r / "c.gz"   # where an older version kept its single file; the new files go in a folder next to it
        scan.load_cache(self.cache)
        (self.r / "mod1").mkdir()
        (self.r / "mod2").mkdir()
        self.k1, self.k2 = scan.shard_key(self.r / "mod1"), scan.shard_key(self.r / "mod2")
        self.f = self.r / "mod1" / "a.txt"
        self.f.write_text("k = { }\nREPLACE:r = { }\n")
        self.g = self.r / "mod2" / "b.txt"
        self.g.write_text("x = { }\n")
        scan._register((str(self.f), "top_level_keys"), self.k1)
        scan._register((str(self.g), "top_level_keys"), self.k2)

    def _restart(self):
        for n in self.NAMES:
            getattr(scan, n).clear()

    def test_what_was_parsed_comes_back_after_a_restart(self):
        want = scan._cached(str(self.f), scan.top_level_keys)
        scan.save_cache()
        self._restart()
        self.assertEqual(scan.ensure_loaded([self.k1]), 1)
        with mock.patch("modmanager.scan._read", side_effect=AssertionError("read the file again")):
            # read back as plain lists (no copy into tuples: they are only ever iterated)
            self.assertEqual({tuple(k) for k in scan._cached(str(self.f), scan.top_level_keys)}, set(want))
        self.assertIn(("r", "REPLACE"), want)

    def test_only_the_mods_that_changed_are_written_again(self):
        scan._cached(str(self.f), scan.top_level_keys)
        scan._cached(str(self.g), scan.top_level_keys)
        scan.save_cache()
        files = sorted(scan._cache_dir.glob("*.json.gz"))
        self.assertEqual(len(files), 2, "one small file per mod")
        before = {p: p.stat().st_mtime_ns for p in files}
        self.g.write_text("x = { }\ny = { }\n")
        scan._cached(str(self.g), scan.top_level_keys)
        scan.save_cache()
        after = {p: p.stat().st_mtime_ns for p in files}
        self.assertEqual(sum(before[p] != after[p] for p in files), 1, "only the changed mod's file is written")
        self._restart()
        scan.ensure_loaded([self.k1, self.k2])
        self.assertEqual({k for k, _ in scan._parse_cache[(str(self.g), "top_level_keys")][2]}, {"x", "y"})
        self.assertIn((str(self.f), "top_level_keys"), scan._parse_cache, "the other mod's parses are still there")

    def test_a_scan_reads_only_the_files_of_the_mods_it_compares(self):
        scan._cached(str(self.f), scan.top_level_keys)
        scan._cached(str(self.g), scan.top_level_keys)
        scan.save_cache()
        self._restart()
        scan.ensure_loaded([self.k2])
        self.assertEqual(list(scan._parse_cache), [(str(self.g), "top_level_keys")])

    def test_a_file_changed_since_it_was_saved_is_read_again(self):
        scan._cached(str(self.f), scan.top_level_keys)
        scan.save_cache()
        self._restart()
        scan.ensure_loaded([self.k1])
        self.f.write_text("changed = { }\n# longer than before\n")
        self.assertEqual({k for k, _ in scan._cached(str(self.f), scan.top_level_keys)}, {"changed"})

    def test_a_trusted_file_is_not_looked_at_again_until_the_mods_are_read_again(self):
        trusted = set()
        scan._cached(str(self.f), scan.top_level_keys, trusted)
        with mock.patch("os.stat", side_effect=AssertionError("stat-ed again")):
            scan._cached(str(self.f), scan.top_level_keys, trusted)

    def test_a_damaged_or_foreign_cache_file_is_a_cold_start_not_an_error(self):
        import gzip
        scan._cached(str(self.f), scan.top_level_keys)
        scan.save_cache()
        shard = scan._shard_file(self.k1)
        for data in (b"not gzip", b""):
            shard.write_bytes(data)
            self._restart()
            self.assertEqual(scan.ensure_loaded([self.k1]), 0)
        for text in ('{"format": 99, "entries": []}', '{"format": 2, "key": ["x", []], "entries": []}',
                     '{"format": 2, "key": [%s, []], "entries": [["p", "top_level_keys"]]}' % __import__("json").dumps(self.k1[0])):
            with gzip.open(shard, "wt") as f:
                f.write(text)
            self._restart()
            self.assertEqual(scan.ensure_loaded([self.k1]), 0)

    def test_the_old_single_file_is_split_per_mod_once_and_removed(self):
        import gzip
        import json
        rows = [[str(self.f), "top_level_keys", 1, 2, [["k", None]]], [str(self.g), "top_level_keys", 3, 4, [["x", None]]],
                [str(self.r / "elsewhere" / "z.txt"), "top_level_keys", 5, 6, [["z", None]]]]
        with gzip.open(self.cache, "wt") as f:
            json.dump({"format": 1, "entries": rows}, f)
        self._restart()
        scan.load_cache(self.cache, {self.k1, self.k2})
        self.assertFalse(self.cache.exists())
        self.assertEqual(scan.ensure_loaded([self.k1, self.k2]), 2, "what belongs to a mod in use is kept, the rest dropped")
        self.assertEqual(scan._parse_cache[(str(self.g), "top_level_keys")][:2], (3, 4))

    def test_localization_is_kept_as_one_string_with_the_same_keys(self):
        text = 'l_english:\n a:0 "x"\n b: "y"\nl_french:\n a:0 "z"\n'
        self.assertEqual(scan.loc_flat(text).split("\n"), [f"{lang}:{k}" for lang, k in scan.loc_keys(text)])
        self.assertEqual(scan.loc_flat(""), "")
        empty = self.r / "mod1" / "e_l_english.yml"
        empty.write_text("")
        self.assertEqual(scan._cached(str(empty), scan.loc_flat), "")

    def test_an_older_cache_folder_is_upgraded_once_and_marked(self):
        import gzip
        import json
        row = [str(self.f), "loc_keys", 1, 2, [["l_english", "k1"], ["l_english", "k2"]]]
        scan._cache_dir.mkdir(parents=True, exist_ok=True)
        with gzip.open(scan._shard_file(self.k1), "wt", encoding="utf-8") as f:
            json.dump({"format": 2, "key": [self.k1[0], []], "entries": [row]}, f)
        self._restart()
        scan.load_cache(self.cache, {self.k1})
        self.assertEqual((scan._cache_dir / "format").read_text(encoding="utf-8"), str(scan.CACHE_FORMAT))
        self.assertEqual(scan.ensure_loaded([self.k1]), 1)
        self.assertEqual(scan._parse_cache[(str(self.f), "loc_flat")], (1, 2, "l_english:k1\nl_english:k2"))
        before = scan._shard_file(self.k1).stat().st_mtime_ns
        with mock.patch("modmanager.scan._write_shard", side_effect=AssertionError("upgraded twice")):
            scan.load_cache(self.cache, {self.k1})
        self.assertEqual(scan._shard_file(self.k1).stat().st_mtime_ns, before)

    def test_the_check_for_changes_uses_what_the_folder_listing_said(self):
        self.addCleanup(scan._listed.clear)
        with mock.patch("modmanager.scan._FREE_STAT", True):
            scan.list_files(self.r / "mod1")
        self.assertIn(str(self.f), scan._listed)
        scan._cached(str(self.f), scan.top_level_keys)
        with mock.patch("os.stat", side_effect=AssertionError("stat-ed again")):
            scan.prefetch([(str(self.f), scan.top_level_keys)], trusted=set())
        self.f.write_text("changed = { }\n# longer than before\n")   # changed after the listing: the listing is out of date
        scan._listed[str(self.f)] = (1, 1)
        scan.prefetch([(str(self.f), scan.top_level_keys)], trusted=set())
        self.assertEqual({k for k, _ in scan._parse_cache[(str(self.f), "top_level_keys")][2]}, {"changed"})

    def test_a_localization_clash_is_still_found_from_the_saved_cache(self):
        files = {1: 'l_english:\n k1:0 "a"\n only1:0 "a"\n', 2: 'l_english:\n k1:0 "b"\n only2:0 "b"\n'}
        mods = {}
        for i, txt in files.items():
            p = self.r / f"m{i}" / "localization" / "english" / f"m{i}_l_english.yml"
            p.parent.mkdir(parents=True)
            p.write_text(txt, encoding="utf-8")
            mods[f"m{i}"] = {"exists": True, "root": str(self.r / f"m{i}"), "replace_path": []}

        def loc_paths():
            return sorted(c["path"] for c in scan.find_conflicts(mods, ["m1", "m2"], trusted=set())
                          if c["kind"] == "localization")
        first = loc_paths()
        self.assertEqual(first, ["l_english: k1"])
        scan.save_cache()
        self._restart()
        with mock.patch("modmanager.scan._read", side_effect=AssertionError("read the file again")):
            self.assertEqual(loc_paths(), first)


if __name__ == "__main__":
    unittest.main()


class FullRescan(_Base):
    """The Rescan button: start-up's work again, for every game used, while the app runs."""

    def _hub(self):
        from modmanager.server import Hub as H
        hub = H(settings=GlobalSettings(self.r / "g.json"), gamelist=[games.VIC3],
                factory=lambda g, **kw: GameApp(g, user_dir=str(self.user), workshop_dir=str(self.r / "ws"), autodetect=False))
        hub.settings.update(last_game="vic3")
        return hub

    def test_new_mods_are_found_and_every_playset_is_worked_out_again(self):
        from modmanager.server import full_rescan
        hub = self._hub()
        app = hub.app("vic3")
        hub.enable_prewarm()
        app._prewarm and app._prewarm.join(20)
        mkmod(self.user, "D", files={"common/traits/d.txt": "shared = { }"})
        r = full_rescan(hub)
        g = r["games"][0]
        self.assertEqual((g["id"], g["mods"], g["added"]), ("vic3", 4, 1))
        self.assertIn("local:D", app.mods)
        for pid in app.warm_order():
            self.assertIn(app._scan_inputs(pid)[2], app._results, "worked out by the rescan")
        self.assertIs(app.prewarm_lock, hub.lock, "background work is back on afterwards")
        app._prewarm and app._prewarm.join(20)

    def test_folders_that_are_gone_are_forgotten_and_the_game_found_again(self):
        from modmanager.server import full_rescan
        hub = self._hub()
        app = hub.app("vic3")
        app.store.update_settings(workshop_dir=str(self.r / "moved-away"), game_dir=str(self.r / "old-install"))
        found = [{"path": str(self.r / "new-install")}]
        with mock.patch("modmanager.detect.detect_all", return_value=found) as det:
            notes = full_rescan(hub)["games"][0]["notes"]
        det.assert_called_once()
        s = app.store.settings()
        self.assertEqual((s["workshop_dir"], s["game_dir"]), ("", str(self.r / "new-install")))
        text = " / ".join(notes)
        self.assertIn("moved-away is gone", text)
        self.assertIn("found the game in", text)

    def test_folders_that_exist_are_kept(self):
        from modmanager.server import full_rescan
        hub = self._hub()
        app = hub.app("vic3")
        keep = self.r / "my-ws"
        keep.mkdir()
        app.store.update_settings(workshop_dir=str(keep))
        with mock.patch("modmanager.detect.detect_all", return_value=[]):
            full_rescan(hub)
        self.assertEqual(app.store.settings()["workshop_dir"], str(keep))

    def test_one_rescan_at_a_time(self):
        from modmanager.server import full_rescan
        hub = self._hub()
        hub.full_rescan_lock.acquire()
        try:
            with self.assertRaisesRegex(ValueError, "already running"):
                full_rescan(hub)
        finally:
            hub.full_rescan_lock.release()
