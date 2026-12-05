"""A playset change no longer waits for the game's files: request_sync runs sync_game after the answer, once per burst."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from modmanager import games
from modmanager.library import Library
from modmanager.server import GameApp
from modmanager.store import Store


class DelayedSync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        r = Path(self.tmp.name)
        p = mock.patch.dict(os.environ, {"MODMANAGER_CONFIG_DIR": str(r / "cfg")})
        p.start()
        self.addCleanup(p.stop)
        (r / "user/mod").mkdir(parents=True)
        (r / "ws").mkdir()
        self.app = GameApp(games.VIC3, user_dir=r / "user", workshop_dir=r / "ws", game_version_="1.0.0", autodetect=False,
                           store=Store(r / "playsets.json"), library=Library(r / "library.json"))
        self.calls = []
        self.app.sync_game = lambda: self.calls.append(time.monotonic())

    def test_no_delay_syncs_at_once(self):
        self.app.request_sync(0)
        self.assertEqual(len(self.calls), 1)

    def test_a_burst_of_changes_is_written_once_after_the_delay(self):
        for _ in range(5):
            self.app.request_sync(0.15)
        self.assertEqual(self.calls, [])          # the click was answered without waiting
        deadline = time.monotonic() + 3
        while not self.calls and time.monotonic() < deadline:
            time.sleep(0.02)
        time.sleep(0.3)
        self.assertEqual(len(self.calls), 1)

    def test_play_flushes_a_waiting_sync(self):
        self.app.request_sync(30)
        self.app.flush_sync()
        self.assertEqual(len(self.calls), 1)
        self.app.flush_sync()                     # nothing waiting: nothing more
        self.assertEqual(len(self.calls), 1)


if __name__ == "__main__":
    unittest.main()
