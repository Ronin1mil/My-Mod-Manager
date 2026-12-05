import struct
import sys
import tempfile
import unittest
from pathlib import Path

from modmanager import wrinject


def fake_pe(exports):
    """Minimal PE64 with one section holding an export directory."""
    b = bytearray(0x400)
    b[:2] = b"MZ"
    struct.pack_into("<I", b, 0x3C, 0x80)
    b[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HH", b, 0x84, 0x8664, 1)                  # machine, 1 section
    struct.pack_into("<H", b, 0x94, 240)                          # size of optional header
    opt = 0x98
    struct.pack_into("<H", b, opt, 0x20B)
    struct.pack_into("<I", b, opt + 112, 0x1000)                  # export dir rva
    sec = opt + 240
    struct.pack_into("<IIII", b, sec + 8, 0x200, 0x1000, 0x200, 0x200)
    e, names = 0x200, list(exports)
    nf, na, no, strs = e + 40, e + 40 + 4 * len(names), e + 40 + 8 * len(names), e + 40 + 10 * len(names)
    struct.pack_into("<IIIII", b, e + 20, len(names), len(names), nf - 0x200 + 0x1000, na - 0x200 + 0x1000, no - 0x200 + 0x1000)
    for i, n in enumerate(names):
        struct.pack_into("<I", b, nf + 4 * i, exports[n])
        struct.pack_into("<I", b, na + 4 * i, strs - 0x200 + 0x1000)
        struct.pack_into("<H", b, no + 2 * i, i)
        b[strs:strs + len(n) + 1] = n.encode() + b"\0"
        strs += len(n) + 1
    return bytes(b)


class FakeWin:
    def __init__(self, path, created=1000.0, window=True, load_ok=True, base=0x7FF000000000, code=0):
        self.path, self.t, self.window, self.load_ok, self.base, self.code = path, created, window, load_ok, base, code
        self.calls = []

    def pids(self, name): return [42]
    def open(self, pid): return "H"
    def alive(self, h): return True
    def close(self, h): self.calls.append("close")
    def image_path(self, h): return self.path
    def created(self, h): return self.t
    def has_window(self, pid): return self.window
    def load_library(self, h, dll): self.calls.append("load"); return self.load_ok
    def module_base(self, h, dll): return self.base

    def run_remote(self, h, addr, arg, timeout):
        self.calls.append(("run", addr))
        return self.code


class T(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.dll = self.d / "Speed256x.dll"
        self.dll.write_bytes(fake_pe({"TsmPluginInit": 0x1100, "Speed256xAttach": 0x1234}))
        self.game = self.d / "game"
        self.exe = str(self.game / "SOVIET64.exe")
        self.log = []

    def run_inject(self, win, **kw):
        return wrinject.inject(self.dll, self.game, 1000.0, self.log.append, win=win, wait_s=2, sleep=lambda s: None, **kw)

    def test_export_rva(self):
        self.assertEqual(wrinject.export_rva(self.dll), 0x1234)
        self.assertEqual(wrinject.export_rva(self.dll, "TsmPluginInit"), 0x1100)
        self.assertIsNone(wrinject.export_rva(self.dll, "Nope"))

    def test_real_build_if_present(self):
        p = Path(r"G:\Claude Code\W&R mods\speed-256x\build\Speed256x.dll")
        if not p.is_file():
            self.skipTest("Speed256x not built here")
        self.assertTrue(wrinject.export_rva(p))

    def test_off_without_dll(self):
        self.assertIsNone(wrinject.dll_path(self.d))
        (self.d / "speed256x").mkdir()
        (self.d / "speed256x" / "Speed256x.dll").write_bytes(b"x")
        self.assertTrue(wrinject.dll_path(self.d))

    @unittest.skipUnless(sys.maxsize > 2 ** 32, "64-bit Python")
    def test_attach_ok(self):
        w = FakeWin(self.exe)
        msg = self.run_inject(w)
        self.assertIn("attach code 0", msg)
        self.assertIn(("run", 0x7FF000000000 + 0x1234), w.calls)
        self.assertEqual(w.calls[-1], "close")

    @unittest.skipUnless(sys.maxsize > 2 ** 32, "64-bit Python")
    def test_refusals(self):
        w = FakeWin(str(self.d / "other" / "SOVIET64.exe"))
        self.assertIn("no SOVIET64.exe", self.run_inject(w))
        self.assertNotIn("load", w.calls)
        w = FakeWin(self.exe, created=500.0)   # already running before Play
        self.assertIn("no SOVIET64.exe", self.run_inject(w))
        self.assertNotIn("load", w.calls)
        w = FakeWin(self.exe, window=False)
        self.assertIn("window never appeared", self.run_inject(w))
        self.assertNotIn("load", w.calls)
        w = FakeWin(self.exe, code=1)
        self.assertIn("unsupported game build", self.run_inject(w))

    def test_dll_without_export(self):
        self.dll.write_bytes(fake_pe({"TsmPluginInit": 0x1100}))
        w = FakeWin(self.exe)
        self.assertIn("no Speed256xAttach export", self.run_inject(w))
        self.assertEqual(w.calls, [])

    @unittest.skipUnless(sys.maxsize > 2 ** 32, "64-bit Python")
    def test_an_unopenable_process_is_skipped_not_fatal(self):
        class Mixed(FakeWin):
            def pids(self, name): return [7, 42]
            def open(self, pid):
                if pid == 7:
                    raise OSError("OpenProcess failed (error 5)")
                return "H"
        w = Mixed(self.exe)
        self.assertIn("attach code 0", self.run_inject(w))

    @unittest.skipUnless(sys.maxsize > 2 ** 32, "64-bit Python")
    def test_only_unopenable_processes_say_so(self):
        class Denied(FakeWin):
            def open(self, pid): raise OSError("OpenProcess failed (error 5)")
        msg = self.run_inject(Denied(self.exe))
        self.assertIn("could not open SOVIET64.exe (pid 42)", msg)
        self.assertIn("administrator", msg)

    @unittest.skipUnless(sys.maxsize > 2 ** 32, "64-bit Python")
    def test_a_process_that_ends_is_replaced_by_the_next_one(self):
        class Restart(FakeWin):
            """pid 1 starts, ends before its window shows (Steam restart); pid 2 is the real game."""
            def __init__(s, *a, **k):
                super().__init__(*a, **k)
                s.ticks = 0
            def pids(s, name): return [1] if s.ticks < 2 else [2]
            def open(s, pid): return pid
            def alive(s, h):
                s.ticks += 1
                return h == 2 or s.ticks < 2
            def has_window(s, pid): return pid == 2
            def load_library(s, h, dll):
                s.calls.append(("load", h))
                return True
        w = Restart(self.exe)
        msg = self.run_inject(w, )
        self.assertIn("attach code 0", msg)
        self.assertEqual([c for c in w.calls if c[0] == "load"], [("load", 2)])
        self.assertTrue(any("pid 1 ended" in m for m in self.log))

    @unittest.skipUnless(sys.maxsize > 2 ** 32, "64-bit Python")
    def test_load_timeout_and_dll_missing_after_load(self):
        w = FakeWin(self.exe, load_ok=False)
        self.assertIn("did not finish within 30 s", self.run_inject(w))
        w = FakeWin(self.exe, base=None)
        msg = self.run_inject(w)
        self.assertIn("LoadLibrary failed inside the game", msg)
        self.assertNotIn(("run", None), w.calls)

    def test_install_needs_a_source_folder(self):
        for bad in ("", None, "  "):
            with self.assertRaises(ValueError) as e:
                wrinject.check_source(bad)
            self.assertIn("Pick the folder", str(e.exception))

    def test_never_raises(self):
        class Boom(FakeWin):
            def pids(self, name): raise OSError("access denied")
        self.assertIn("access denied", self.run_inject(Boom(self.exe)))


class Ini(unittest.TestCase):
    def setUp(self):
        self.p = Path(tempfile.mkdtemp()) / "Speed256x.ini"

    def test_edit_keeps_every_other_byte(self):
        src = (b"; top comment\r\n[Other]\r\nspeed=7\r\n\r\n[Speed256x]\r\nenabled=1\r\nspeed = 256 ; default\r\n"
               b"stop_month=1\r\nkey_turbo=CTRL+SHIFT+T\r\n\r\n[Tail]\r\nx=1\r\n")
        self.p.write_bytes(src)
        got = wrinject.write_ini(self.p, {"speed": 100, "stop_month": False, "stop_year": True})
        self.assertEqual((got["speed"], got["stop_month"], got["stop_year"]), (100, False, True))
        self.assertEqual(self.p.read_bytes(),
                         b"; top comment\r\n[Other]\r\nspeed=7\r\n\r\n[Speed256x]\r\nenabled=1\r\nspeed = 100 ; default\r\n"
                         b"stop_month=0\r\nkey_turbo=CTRL+SHIFT+T\r\nstop_year=1\r\n\r\n[Tail]\r\nx=1\r\n")

    def test_no_change_is_byte_identical_and_missing_file(self):
        src = b"[Speed256x]\nspeed=256\nturbo=1\n"
        self.p.write_bytes(src)
        wrinject.write_ini(self.p, {"speed": 256, "turbo": True})
        self.assertEqual(self.p.read_bytes(), src)
        q = self.p.with_name("new.ini")
        self.assertEqual(wrinject.read_ini(q), wrinject.INI_DEFAULTS)
        wrinject.write_ini(q, {"turbo": False})
        self.assertEqual(q.read_bytes(), b"[Speed256x]\r\nturbo=0\r\n")

    def test_rejects_bad_values(self):
        for bad in ({"speed": 0}, {"speed": 301}, {"speed": True}, {"turbo": 1}, {"key_turbo": "x"}):
            with self.assertRaises(ValueError):
                wrinject.write_ini(self.p, bad)
        self.assertFalse(self.p.exists())


class AppRoute(unittest.TestCase):
    def setUp(self):
        import os
        from unittest import mock
        from modmanager import games
        from modmanager.library import Library
        from modmanager.server import GameApp
        from modmanager.store import Store
        r = Path(tempfile.mkdtemp())
        p = mock.patch.dict(os.environ, {"MODMANAGER_CONFIG_DIR": str(r / "cfg")})
        p.start()
        self.addCleanup(p.stop)
        from tests.test_wrsr import mkinstall
        root, ws = mkinstall(r / "lib")
        self.app = GameApp(games.WRSR, game_dir=str(root), workshop_dir=str(ws), autodetect=False,
                           store=Store(r / "playsets.json"), library=Library(r / "library.json"))
        self.src = r / "build"
        self.src.mkdir()
        (self.src / "Speed256x.dll").write_bytes(fake_pe({"Speed256xAttach": 0x1234}))
        (self.src / "Speed256x.ini").write_bytes(b"[Speed256x]\r\nspeed=256\r\n")
        self.r = r

    def test_off_by_default_install_keep_ini_and_launch_gate(self):
        from unittest import mock
        s = self.app.speed256x({})
        self.assertEqual((s["on"], s["installed"], s["last"]), (False, False, None))
        pid = self.app.store.create("T", [], [])
        with mock.patch("modmanager.launch.webbrowser.open"), mock.patch("modmanager.wrinject.start_background") as bg:
            self.assertFalse(self.app.launch(pid)["speed256x"])          # off: never injects
            self.app.speed256x({"action": "set", "on": True})
            res = self.app.launch(pid)                                   # on but not installed: a note, no injection
            self.assertFalse(res["speed256x"])
            self.assertTrue(any("not installed" in n for n in res["notes"]))
            bg.assert_not_called()
            self.app.speed256x({"action": "set", "source": str(self.src)})
            s = self.app.speed256x({"action": "install"})
            self.assertTrue(s["installed"])
            self.assertEqual(s["sha256"], wrinject.sha256(self.src / "Speed256x.dll"))
            bg.return_value.is_alive.return_value = True
            self.assertTrue(self.app.launch(pid)["speed256x"])
            bg.assert_called_once()
            self.assertIn("started_after", bg.call_args.kwargs)
            res = self.app.launch(pid)                                   # Play again while it still waits: not twice
            self.assertFalse(res["speed256x"])
            self.assertTrue(any("not started twice" in n for n in res["notes"]))
            bg.assert_called_once()
            bg.return_value.is_alive.return_value = False
            self.assertTrue(self.app.launch(pid)["speed256x"])           # the last one finished: starts again
            self.assertEqual(bg.call_count, 2)
        s = self.app.speed256x({"action": "ini", "values": {"speed": 100}})
        self.assertEqual(s["ini"]["speed"], 100)
        (self.src / "Speed256x.ini").write_bytes(b"[Speed256x]\r\nspeed=3\r\n")
        s = self.app.speed256x({"action": "install"})                   # update keeps the user's ini
        self.assertEqual(s["ini"]["speed"], 100)

    def test_refuses_workshop_and_bad_input(self):
        ws = self.r / "steamapps" / "workshop" / "content" / "784150" / "1"
        ws.mkdir(parents=True)
        (ws / "Speed256x.dll").write_bytes(fake_pe({"Speed256xAttach": 1}))
        for b in ({"action": "set", "source": str(ws)}, {"action": "set", "source": "relative\\dir"},
                  {"action": "set", "on": "yes"}, {"action": "nope"}, {"action": "ini", "values": {"speed": 999}}):
            with self.assertRaises(ValueError):
                self.app.speed256x(b)
        self.assertFalse(self.app.speed256x({})["on"])


if __name__ == "__main__":
    unittest.main()
