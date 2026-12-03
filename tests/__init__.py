"""Tests never touch the real config folder: everything goes to one throwaway directory."""
import atexit
import os
import shutil
import tempfile
import webbrowser

_cfg = tempfile.mkdtemp(prefix="modmanager-test-cfg-")
os.environ["MODMANAGER_CONFIG_DIR"] = _cfg
atexit.register(shutil.rmtree, _cfg, ignore_errors=True)
os.environ["MODMANAGER_LOG_DIR"] = _cfg
os.environ["MODMANAGER_FOLLOW_UP"] = "0"   # no timers that look at the game files later

# Never open a real link: on a PC with Steam, a test that presses Play on a fake game would otherwise send
# steam://run/<app id> to the real Steam client and start the real game's launcher. Tests that check the URL patch
# webbrowser.open themselves; everything else lands here.
OPENED = []


def _no_browser(url, *a, **k):
    OPENED.append(url)
    return True


webbrowser.open = webbrowser.open_new = webbrowser.open_new_tab = _no_browser

# A Rescan looks for steamcmd in the usual places on this PC; tests must not pick up (and save) a real one.
# Tests of the search itself call REAL_FIND_STEAMCMD or steamcmd_candidates with their own folders.
from modmanager import workshop as _workshop  # noqa: E402

REAL_FIND_STEAMCMD = _workshop.find_steamcmd
_workshop.find_steamcmd = lambda: None

# The desktop shortcut goes to a throwaway "desktop", never the real one.
os.environ["MODMANAGER_DESKTOP_DIR"] = os.path.join(_cfg, "Desktop")

# Nor may a test read or change the real Steam's list of non-Steam games.
from modmanager import steamshortcut as _steamshortcut  # noqa: E402

REAL_STEAM_ROOT = _steamshortcut.steam_root
_steamshortcut.steam_root = lambda: None

# Nor may a test find the real Steam libraries, games or logos. Besides steam_roots() (whose list starts with the real
# C:/Program Files (x86)/Steam), the search also reads Steam's path from the Windows registry and guesses
# <drive>:/SteamLibrary on every local drive; on a PC with Steam that found the real installs and the real logo cache.
# Tests that need a Steam folder patch steam_roots themselves; the real functions stay reachable below.
from modmanager import paths as _paths  # noqa: E402

REAL_STEAM_ROOTS, REAL_REGISTRY_STEAM_ROOTS, REAL_DRIVE_GUESSES = _paths.steam_roots, _paths.registry_steam_roots, _paths.drive_guesses
_paths.steam_roots = lambda: []
_paths.registry_steam_roots = lambda: []
_paths.drive_guesses = lambda: []
