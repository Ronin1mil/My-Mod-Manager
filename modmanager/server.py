"""Local HTTP server: JSON API + static UI for every supported game. Binds to 127.0.0.1 only.

URLs:  /api/games, /api/settings, /api/update-check          app-wide
       /api/<game>/state, /api/<game>/playsets/..., ...      one game (ck3 / eu5 / vic3)
"""
import contextlib
import json
import os
import pickle
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import APP_NAME, BUILD, __version__, backup, collections, compare, crash, detect, games as gamesmod, install, launch, order, presets, rnw, saves, scan, smartsort, update, updates
from . import wrsr, githubmods, gameversions, groups as groupsmod, launcher, bootworker, pickfolder, thumbs, customgames, errorlog, gamelog, launcherdb, launchersync, perflog, selfupdate, shortcut, steamshortcut, workshop
from .library import Library
from .paths import LOGO_TYPES, config_dir, fetch_best_logo, find_first, find_logo, game_version, launcher_exe, user_dirs, workshop_dirs
from .store import NO_MODS_ID, GlobalSettings, Store, mod_entry, shared_to_text, text_to_shared, validate_saves_folder, write_load_file

STATIC = Path(__file__).parent / "static"
STATIC_TYPES = {"index.html": "text/html; charset=utf-8", "app.js": "text/javascript; charset=utf-8",
                "style.css": "text/css; charset=utf-8"}
MAX_JSON = 1024 * 1024
MAX_UPLOAD = 1024**3
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


MAX_TREE, MAX_RESULT = 5000, 30000
LIVE_SYNC = ("ck3", "vic3")   # games whose own files follow every change to the active playset (others: at Play)
SYNC_ACTIONS = ("update", "activate", "autosort", "smartsort", "winner", "enable", "enable_all", "disable_all", "prune", "delete", "merge", "duplicate",
                "undo", "redo", "restore", "swap-mod")
RESULT_CACHE = 64   # conflict answers kept per game (one per load order recently looked at)


class TooLarge(ValueError):
    pass


class GameApp:
    """Everything for one game. Paths resolve as: command-line flag > saved setting > auto-detection."""

    def __init__(self, game, user_dir=None, workshop_dir=None, game_dir=None, game_version_=None, game_exe=None,
                 store=None, library=None, logo=None, detect_libraries=(), opener=None, autodetect=True,
                 fetch_logos=False, auto_import_launcher=False, github=None, groups=None):
        self.game = game
        self.auto_import_launcher = auto_import_launcher
        self.cfg = config_dir(game)
        self.github = github or githubmods.GitHubMods(self.cfg, lambda: self.user_dir)   # GitHub as a mod source (docs/27)
        self.store = store or Store(game=game)
        self.groups = groups or groupsmod.Groups(self.cfg / groupsmod.FILE)   # named groups of the playset list: the app's own file only
        self.store.prune_empty_defaults()
        self.store.no_mods_provider = lambda: self.starting_mods([])
        self.library = library or Library(game=game)
        self.cli = {"user_dir": user_dir, "workshop_dir": workshop_dir, "game_dir": game_dir,
                    "game_version": game_version_}
        self.game_exe = game_exe
        self.logo_arg = logo
        self.fetch_logos = fetch_logos
        self.logo_pending = False
        self.extra_libraries = tuple(detect_libraries)
        self.opener = opener  # tests inject a fake "open this URL" (Steam)
        self.downloads = workshop.Downloads(game)
        self.lock = threading.RLock()
        self.live_sync = game.id in LIVE_SYNC
        self.last_sync = None        # what sync_game did last (shown next to Play)
        self._sync_timer = None      # a sync_game waiting to run (request_sync with a delay)
        self._sync_guard = threading.Lock()
        self.state_lock = None       # set by a Hub: the lock its requests hold (background work that changes state takes it)
        self.mods, self.files, self.diff = {}, {}, {}
        self.scan_gen = 0            # grows whenever the mods on disk changed: everything computed from them is then stale
        self._results = {}           # conflict results by (load order, base game, scan_gen): switching playsets is a lookup
        self._trusted = set()        # parsed files already checked for changes since the last disk read
        self._scan_token = None      # the newest scan the user asked for; an older one stops
        self._prewarm = None
        self.prewarm_lock = None     # set by a Hub that wants the background pre-scan (the lock guarding app state)
        s = self.store.data["settings"]
        self.first_boot = not s.get("game_dir") and not game_dir and not s.get("setup_done")
        if self.first_boot and autodetect:
            found = detect.detect_all(game, self.extra_libraries)
            if found:  # take the first install; the UI asks the user to confirm it
                self.store.update_settings(game_dir=found[0]["path"])
        with perflog.timed(f"{game.id}: start-up scan"):
            self.apply_settings()
        if not self.first_boot:
            self.auto_import()
        try:
            self._log_start()
        except Exception as e:   # the log is a help, never a reason for the game not to open
            errorlog.write_exception("gamelog", e, self.game.id)

    def _log_start(self):
        by = {}
        for m in self.mods.values():
            by[m["source"]] = by.get(m["source"], 0) + 1
        g = self.game
        gamelog.log(g.id, f"{g.name} opened in the app", [
            f"game folder: {self.game_root or 'not set'}  (version {self.game_version or 'unknown'})",
            f"user folder: {self.user_dir or 'not found'}",
            f"workshop folder: {self.workshop_dir or 'not found'}",
            "mods found: " + (", ".join(f"{n} {k}" for k, n in sorted(by.items())) or "none"),
            f"playsets in the app: {', '.join(repr(p['name']) for p in self.store.data['playsets'].values()) or 'none'}",
            f"Play starts the game through: {self._play_via()}",
            *(["the game's own files:"] + ["  " + l for l in gamelog.snapshot(g, self.user_dir)] if g.kind == "paradox" else [])])

    # ---- paths ----
    def apply_settings(self):
        s, g = self.store.settings(), self.game
        gd = self.cli["game_dir"] or s["game_dir"]
        self.game_root = detect.find_install_root(gd, g) if gd else None
        self.game_dir = self.game_root / g.vanilla_dir_name if self.game_root else None
        pick = lambda cli, key, auto: Path(cli) if cli else (Path(s[key]) if s[key] else auto)
        if g.kind == "wrsr":   # W&R keeps its config, saves and local mods in the install's media_soviet folder
            auto_user = self.game_root / g.vanilla_dir_name if self.game_root else None
        else:
            auto_user = find_first(user_dirs(g))
        self.user_dir = pick(self.cli["user_dir"], "user_dir", auto_user)
        self.workshop_dir = pick(self.cli["workshop_dir"], "workshop_dir",
                                 (detect.workshop_dir_for(self.game_root, g) if self.game_root else None)
                                 or find_first(workshop_dirs(g, self.extra_libraries)))
        self.game_version = self.cli["game_version"] or game_version(self.game_root, self.game, self.user_dir)
        self.logo = find_logo(g, self.logo_arg, self.game_root, self.extra_libraries)
        if not self.logo and not self.logo_arg and self.fetch_logos and not self.logo_pending and self.game.app_id != "0":
            self.logo_pending = True
            threading.Thread(target=self._fetch_logo, daemon=True, name="logo").start()
        self.rescan()

    def _fetch_logo(self):
        """No logo on this PC yet: get Steam's public art for the game once, in the background."""
        try:
            self.logo = fetch_best_logo(self.game)
        except Exception as e:  # offline or not on the CDN: the page keeps its neutral crest, nothing else breaks
            self.logo_error = f"{type(e).__name__}: {e}"
        finally:
            self.logo_pending = False

    def configure(self, b):
        """Save the setup dialog. The game folder may be any path inside the install."""
        if not isinstance(b, dict):
            raise ValueError("Invalid settings.")
        new = {}
        if b.get("game_dir"):
            root = detect.find_install_root(b["game_dir"], self.game)
            if not root:
                raise ValueError(f"That folder is not a {self.game.name} install "
                                 f"(expected a '{'/'.join(self.game.install_marker)}' folder inside it)")
            new["game_dir"] = str(root)
        for k in ("user_dir", "workshop_dir", "steamcmd"):
            if k in b:
                v = b[k]
                if not isinstance(v, str):
                    raise ValueError(f"'{k}' must be text.")
                v = v.strip()
                if v and not (Path(v).is_file() if k == "steamcmd" else Path(v).is_dir()):
                    raise ValueError(f"{'File' if k == 'steamcmd' else 'Folder'} does not exist: {v}")
                new[k] = v
        if "steam_user" in b:
            if not isinstance(b["steam_user"], str) or (b["steam_user"] and not workshop.USER_RE.match(b["steam_user"])):
                raise ValueError("The Steam account name may only contain letters, digits and _ . -")
            new["steam_user"] = b["steam_user"]
        if "include_vanilla" in b:
            if not isinstance(b["include_vanilla"], bool):
                raise ValueError("'include_vanilla' must be true or false.")
            new["include_vanilla"] = b["include_vanilla"]
        new["setup_done"] = True
        self.store.update_settings(**new)
        for k in ("game_dir", "user_dir", "workshop_dir"):
            if k in new:
                self.cli[k] = None
        self.apply_settings()
        self.auto_import()

    def starting_mods(self, mods):
        """What a new playset starts with: what was asked for, else the official modules a Bannerlord-style game needs."""
        if mods or not self.game.seed_mods:
            return mods
        have = {m["meta_id"]: mid for mid, m in self.mods.items() if m.get("meta_id")}
        return [have[i] for i in self.game.seed_mods if i in have and i != "Multiplayer"]

    # ---- the game's own launcher ----
    def launcher_info(self):
        """What the game's launcher has, for the Import menu."""
        what = "LauncherData.xml" if self.game.kind == "modules" else "launcher-v2.sqlite or playsets.json"
        try:
            src = self._launcher_source()
        except ValueError as e:
            return {"found": True, "db": "", "error": str(e), "playsets": [], "message": str(e)}
        if not src or not src[1]:
            return {"found": False, "db": "", "error": "", "playsets": [],
                    "message": f"No launcher playsets found for {self.game.name} (looked for {what} in {self.user_dir or 'its user folder'})."}
        files, sets = [src[0]], src[1]
        have = {ps.get("origin") for ps in self.store.data["playsets"].values()}
        seen = self.store.launcher_seen()
        mine = {ps["name"] for ps in self.store.data["playsets"].values()}   # the app's own playsets, which it also writes into the launcher
        have |= {f"launcher:{s['id']}" for s in sets if s["name"] in mine}
        return {"found": True, "db": str(files[0]), "error": "", "message": "",
                "playsets": [{"id": s["id"], "name": s["name"], "mods": len(s["mods"]), "active": s["active"],
                              "imported": f"launcher:{s['id']}" in have, "offered": f"launcher:{s['id']}" in seen} for s in sets]}

    def launcher_import(self, ids=None, only_unseen=False):
        """Create playsets from the launcher's. Without `ids` all of them are considered; one that is already here (it
        has the origin of that launcher playset) is skipped, so pressing the button again adds only what is new or what
        was deleted since. `only_unseen` (the automatic import) skips every playset that was ever imported before."""
        src = self._launcher_source()
        if not src:
            return {"imported": [], "skipped": 0, "lost": []}
        sets = src[1]
        have = {ps.get("origin") for ps in self.store.data["playsets"].values()}
        seen = self.store.launcher_seen()
        was_blank = all(not ps["mods"] for ps in self.store.data["playsets"].values())
        names = {ps["name"] for ps in self.store.data["playsets"].values()}
        mine = set(names)   # playsets that were here before this import
        done, skipped, lost, activate = [], 0, [], None
        for s in sets:
            origin = f"launcher:{s['id']}"
            if (ids is not None and s["id"] not in ids) or origin in have or (only_unseen and origin in seen):
                skipped += 1
                continue
            if s["name"] in mine:   # the launcher's copy of a playset that is already here: the app writes its playsets into the
                self.store.mark_launcher_seen(origin)   # launcher by name, so importing it back only made "<name> (launcher)" copies
                skipped += 1
                continue
            order_, off, gone = launcherdb.convert(s, self.mods)
            name = numbered_name(s["name"], names)   # two launcher playsets with one name: "<name> (2)", never a word that says where it came from
            pid = self.store.create(name, order_, off)
            self.store.set_origin(pid, origin)
            names.add(name)
            lost += [f"{s['name']}: {n}" for n in gone]
            done.append({"id": pid, "name": name, "mods": len(order_), "missing": sum(1 for m in order_ if m not in self.mods)})
            if s["active"]:
                activate = pid
        if done and was_blank and activate:
            self.store.data["active"] = activate
            self.store.save()
        return {"imported": done, "skipped": skipped, "lost": lost[:50]}

    def auto_import(self):
        """When the game opens: bring in launcher playsets that were never imported (never raises)."""
        if not self.auto_import_launcher:
            return
        try:
            with perflog.timed(f"{self.game.id}: import launcher playsets"):
                self.launcher_import(only_unseen=True)
        except Exception as e:
            errorlog.write_exception("launcher-import", e, self.game.id)

    def _launcher_source(self):
        """(where it was read, playsets) from the game's launcher, or None when it has none here."""
        if self.game.kind == "wrsr":   # no launcher, no playsets of its own
            return None
        if self.game.kind == "modules":
            f = Path(self.user_dir) / "Configs" / "LauncherData.xml" if self.user_dir else None
            return (f, launcherdb.read_bannerlord(self.user_dir)) if f and f.is_file() else None
        files = launcherdb.db_files(self.user_dir)
        if files:
            return files[0], launcherdb.read_playsets(files[0])
        sets = launcherdb.read_playsets_json(self.user_dir)  # EU5's launcher keeps its playsets in a plain JSON file
        return (Path(self.user_dir) / "playsets.json", sets) if sets else None

    def read_mods(self):
        """Read the mod folders. Slow on a big mod list, and touches no app state, so callers need not hold the lock."""
        with perflog.timed(f"{self.game.id}: read mod folders") as t:
            if self.game.kind == "wrsr":
                mods = wrsr.scan(self.game_root, self.workshop_dir)
            elif self.game.kind == "modules":
                mods = scan.scan_modules(self.game_root, self.workshop_dir)
            else:
                mods = scan.scan_mods(self.user_dir, self.workshop_dir)
            t.note(mods=len(mods))
        return mods

    def apply_mods(self, mods, light=False):
        """Adopt a fresh mod list. Light (the window got focus): if nothing was added, changed or removed, everything
        worked out so far stays valid, so coming back to the window costs nothing. A full rescan (the button, a new
        path, an install) forgets the file listings too, so files edited inside a mod are seen."""
        changed = mods != self.mods
        self.mods = mods
        old = getattr(self, "unread", [])
        self.unread = scan.unread_folders(self.workshop_dir, mods) if self.game.kind == "paradox" else []
        if [u["id"] for u in self.unread] != [u["id"] for u in old] and self.unread:
            gamelog.log(self.game.id, f"{len(self.unread)} Workshop folder(s) exist but were not read as a mod", [
                f"{u['id']}: " + ("empty (Steam has not downloaded it)" if u["empty"] else "no descriptor.mod or metadata.json; files: " + ", ".join(u["files"])) for u in self.unread])
        if changed or not light:
            self.files = {}
            self._results = {}
            self._trusted = set()
            self.scan_gen += 1
        with perflog.timed(f"{self.game.id}: update library file", quiet=True):
            self.diff = self.library.merge(self.mods)
        if changed or not light:
            self.start_prewarm()
        return changed

    def rescan(self, light=False):
        return self.apply_mods(self.read_mods(), light)

    def sync_game(self):
        """CK3: right after a change to the playsets, the game gets the app's active playset without pressing Play.
        dlc_load.json is written (a game started directly reads it), and the Paradox launcher's database gets a playset
        of the same name with the same mods, made its active one (starting from Steam goes through the launcher, which
        writes its own active playset over dlc_load.json). Never raises; the result is shown next to Play."""
        if not self.live_sync or not self.user_dir or self.store.retired:
            return None
        pid = self.store.data["active"]
        res = {"at": int(time.time()), "playset": ""}
        try:
            ps = self.store.get(pid)
            res["playset"] = ps["name"]
            ids, _ = self._chosen(pid, None)
            write_load_file(self.game, self.user_dir, self.mods, ids, ps["name"])
            off = [m for m in ps["mods"] if m in ps["disabled"]]
            others = [(q["name"], self.store.export(k, self.mods), [m for m in q["mods"] if m in q["disabled"]])
                      for k, q in self.store.data["playsets"].items() if k != pid]
            res.update(launchersync.sync(self.user_dir, ps["name"], ids, off, self.mods, lambda m: mod_entry(self.game, m), others=others))
        except Exception as e:   # the app keeps working; Play still writes the files
            res.update(status="error", message=f"{type(e).__name__}: {e}")
            errorlog.write_exception("game sync", e, self.game.id)
        gamelog.log(self.game.id, f"SYNC: playset {res['playset']!r} -> {res.get('status')}" +
                    (f", not known to the launcher yet: {', '.join(res['missing'])}" if res.get("missing") else "") +
                    (f" ({res['message']})" if res.get("message") else ""))
        self.last_sync = res
        return res

    def request_sync(self, delay=0.0):
        """sync_game for a change that was just made. With a delay (the real app) it runs on its own thread after the answer
        went out, and changes made within `delay` seconds share one write: a click no longer waits about half a second for
        the load file and the launcher's database. 0 (tests, --play) = now."""
        if delay <= 0:
            return self.sync_game()
        with self._sync_guard:
            if self._sync_timer is not None:
                self._sync_timer.cancel()
            t = threading.Timer(delay, self._sync_later)
            t.daemon, t.name = True, f"sync-{self.game.id}"
            self._sync_timer = t
            t.start()
        return None

    def _sync_later(self):
        with self.state_lock or self.lock:
            with self._sync_guard:
                self._sync_timer = None
            self.sync_game()

    def flush_sync(self):
        """A sync still waiting (Play, closing): do it now so the launcher's database has the last change too."""
        with self._sync_guard:
            t, self._sync_timer = self._sync_timer, None
        if t is not None:
            t.cancel()
            self.sync_game()

    def redetect(self):
        """Part of the full Rescan: folders in Settings that are gone are forgotten and looked for again (the game install
        on every Steam library of every drive, the user and Workshop folders next to it), the mods are read again, and
        steamcmd is looked for. Folders that still exist are kept, even when they are not the detected ones.
        -> {game, mods, added, updated, removed, notes: [what changed]}"""
        s, g, notes = self.store.settings(), self.game, []
        forget = {}
        if s["game_dir"] and not detect.find_install_root(s["game_dir"], g):
            forget["game_dir"] = ""
            notes.append(f"the game folder {s['game_dir']} is gone")
        for k, what in (("user_dir", "user folder"), ("workshop_dir", "Workshop folder")):
            if s[k] and not Path(s[k]).is_dir():
                forget[k] = ""
                notes.append(f"the {what} {s[k]} is gone")
        if not forget.get("game_dir", s["game_dir"]) and not self.cli["game_dir"]:
            found = detect.detect_all(g, self.extra_libraries)
            if found:
                forget["game_dir"] = found[0]["path"]
                notes.append(f"found the game in {found[0]['path']}")
        if forget:
            self.store.update_settings(**forget)
        before = (self.game_root, self.user_dir, self.workshop_dir)
        self.apply_settings()
        for label, old, new in zip(("game folder", "user folder", "Workshop folder"), before, (self.game_root, self.user_dir, self.workshop_dir)):
            if str(old or "") != str(new or "") and new:
                notes.append(f"{label}: {new}")
        sc = self.look_for_steamcmd()
        if sc:
            notes.append(f"found steamcmd: {sc['steamcmd']}")
        d = self.diff or {}
        return {"game": g.name, "id": g.id, "mods": len(self.mods), "added": d.get("added", 0), "updated": d.get("updated", 0),
                "removed": d.get("removed", 0), "notes": notes}

    def look_for_steamcmd(self, find=None, accounts=None):
        """Part of a Rescan: when Settings has no steamcmd (or one that is gone), look in the usual places and fill it in,
        plus the account name when steamcmd has exactly one cached login and none is set. Never runs steamcmd.
        -> {"steamcmd": path, "steam_user": name or ""} when something was filled in, else None."""
        s = self.store.settings()
        if s["steamcmd"] and Path(s["steamcmd"]).is_file():
            return None
        exe = (find or workshop.find_steamcmd)()
        if not exe:
            return None
        new = {"steamcmd": str(exe)}
        if not s["steam_user"]:
            names = (accounts or workshop.steamcmd_accounts)(exe)
            if len(names) == 1:
                new["steam_user"] = names[0]
        self.store.update_settings(**new)
        return {"steamcmd": new["steamcmd"], "steam_user": new.get("steam_user", "")}

    # ---- conflicts: kept per load order, worked out ahead of the click ----
    def parse_cache_file(self):
        return config_dir() / "parse-cache.json.gz"

    def start_prewarm(self):
        """Work out the conflicts of every playset in the background (only when a Hub asked for it), so a click on a
        playset finds its answer ready. Its file parses are saved to disk, so later runs only re-read changed files;
        the comparing itself is not saved and is done again."""
        if self.prewarm_lock is None or (self._prewarm and self._prewarm.is_alive()):
            return
        self._prewarm = threading.Thread(target=self._prewarm_run, daemon=True, name=f"prewarm-{self.game.id}")
        self._prewarm.start()

    def warm(self, say=None, lock=None):
        """Work out, now and in order, everything a click would otherwise wait for: the conflicts of every playset (the
        active one first). Used at start-up, before the window opens; `say(text)` reports how far it is."""
        say = say or (lambda _t: None)
        scan.load_cache(self.parse_cache_file())
        data = self.store.data
        ids = self.warm_order()
        for n, pid in enumerate(ids, 1):
            name = data["playsets"][pid]["name"]
            head = f"playset {n} of {len(ids)} \"{name}\""
            say(head + " ...")
            with lock or contextlib.nullcontext():   # only the snapshot needs the app lock; the scan itself runs outside it
                job = self.conflicts_job(pid, progress=lambda text, head=head: say(f"{head}: {text}"))
            job()
        if scan.cache_dirty():
            with perflog.timed(f"{self.game.id}: save parse cache", quiet=True):
                scan.save_cache(self.parse_cache_file())

    def _prewarm_run(self):
        try:
            scan.load_cache(self.parse_cache_file())
            for _ in range(30):   # a round per interruption: the user's own request always goes first
                with self.prewarm_lock:
                    gen, data = self.scan_gen, self.store.data
                    ids = [data["active"]] + [p for p in data["playsets"] if p != data["active"]]
                    jobs = [self.conflicts_job(p, background=True) for p in ids if p in data["playsets"]]
                interrupted = False
                for job in jobs:
                    if self.scan_gen != gen:
                        break
                    if job().get("cancelled"):
                        interrupted = True
                        break
                else:
                    if self.scan_gen == gen:
                        break
                time.sleep(1.0 if interrupted else 0.1)
            if scan.cache_dirty():
                with perflog.timed(f"{self.game.id}: save parse cache", quiet=True):
                    scan.save_cache(self.parse_cache_file())
        except Exception as e:   # background help only: never take the app down
            errorlog.write_exception("prewarm", e, self.game.id)

    def diagnose(self):
        """The 'Check this game' report (beta): what the app found, step by step, and what it was looking for, so a game
        that does not work can be fixed by changing one folder or one field. -> {"checks": [{ok, label, detail}]}"""
        g, out = self.game, []
        add = lambda ok, label, detail: out.append({"ok": ok, "label": label, "detail": detail})
        marker = "/".join(g.install_marker)
        if self.game_root:
            add(True, "Game install", f"{self.game_root}  (found by its '{marker}' folder)")
        else:
            add(False, "Game install", f"Not found. The app looks for a folder that contains '{marker}' (Settings > Game). "
                                       f"It also searched the Steam libraries for '{g.install_dir_name}'.")
        if self.game_root:
            cd = Path(self.game_dir)
            add(cd.is_dir(), "Base game content", f"{cd}" + ("" if cd.is_dir() else "  (missing: check 'content folder' in the game definition)"))
        add(bool(self.game_version), "Game version", self.game_version or "Not read (optional). Only used for warnings.")
        ud = Path(self.user_dir) if self.user_dir else None
        add(bool(ud and ud.is_dir()), "User folder", f"{ud}" if ud and ud.is_dir() else
            f"Not found. Expected Documents/{(g.user_parent + '/') if g.user_parent else ''}{g.user_dir_name}. Set it in Settings > Storage.")
        if g.kind == "paradox" and ud and ud.is_dir():
            lf = ud / g.load_file
            add(True, f"Load file ({g.load_file})", f"{lf}" if lf.is_file() else "Not there yet. That is normal: it is written when you press Play, and the game reads it from here.")
            md = ud / "mod"
            add(md.is_dir(), "Local mods folder", f"{md}" if md.is_dir() else "No 'mod' folder in the user folder (no local mods yet).")
        ws = Path(self.workshop_dir) if self.workshop_dir else None
        if ws and ws.is_dir():
            try:
                n = sum(1 for _ in ws.iterdir())
            except OSError:
                n = 0
            add(True, "Steam Workshop folder", f"{ws}  ({n} item{'' if n == 1 else 's'})")
        else:
            add(False, "Steam Workshop folder", f"Not found (optional). Steam keeps Workshop mods in steamapps/workshop/content/{g.app_id}." if g.app_id != "0"
                else "Not found (optional). This game has no Steam app id.")
        by = {}
        for m in self.mods.values():
            by[m["source"]] = by.get(m["source"], 0) + 1
        add(bool(self.mods), "Mods found", ", ".join(f"{n} {k}" for k, n in sorted(by.items())) or
            "None. Mods are read from the local mod folders and the Workshop folder above.")
        src = None
        try:
            src = self._launcher_source()
        except Exception as e:  # a broken launcher file is a finding, not a crash
            add(False, "Launcher playsets", f"Could not be read: {type(e).__name__}: {e}")
        else:
            add(bool(src), "Launcher playsets", f"{src[0]}  ({len(src[1])} playset{'' if len(src[1]) == 1 else 's'})" if src
                else "Nothing to import (the game's own launcher file was not found; optional).")
        via = self._play_via()
        add(not via.startswith("nothing"), "Play starts the game through", via)
        return {"game": g.name, "checks": out, "beta": g.custom}

    # ---- views ----
    def state(self):
        d = self.store.data
        for pid in d["playsets"]:
            self.store.get(pid)
        self.groups.sync(d["playsets"])   # a playset made or imported since the last look goes into the default group
        s = self.store.settings()
        times = self._ws_times()
        mods = [{**m, "change": self.library.change(m["id"]),
                 **({"updated": times[str(m.get("remote_id"))]} if m.get("source") == "workshop" and str(m.get("remote_id")) in times else {})}
                for m in self.mods.values()]
        return {"game": self.game.public(), "mods": mods, "removed": self.library.removed(), "tag_counts": self.library.tag_counts(), "diff": self.diff, "scan_gen": self.scan_gen,
                "playsets": [self.store.with_history(ps) for ps in d["playsets"].values()], "trash": self.store.trash(), "no_mods": self.store.no_mods(), "fav_mods": list(self.store.data.get("fav_mods", [])), "active": d["active"], "groups": self.groups.view(d["playsets"]), "github": self.github.summary(self.mods),
                "user_dir": str(self.user_dir or ""), "workshop_dir": str(self.workshop_dir or ""),
                "game_root": str(self.game_root or ""), "game_version": self.game_version,
                "game_log": str(gamelog.log_path(self.game.id)), "unread": getattr(self, "unread", []), "has_logo": bool(self.logo), "logo_pending": self.logo_pending, "include_vanilla": s["include_vanilla"],
                "ui_scheme": s["ui_scheme"], "ui_text": s["ui_text"], "ui_img": s["ui_img"], "setup_done": s["setup_done"], "save_version_check": s["save_version_check"], "steamcmd": s["steamcmd"], "steam_user": s["steam_user"],
                "setup_needed": not s["setup_done"] and not (self.game_root and self.user_dir)}

    def analyse(self, pid, conflicts=True):
        """Problems with the load order (fast) and, unless conflicts=False, the file/definition conflicts (slow:
        reads every mod's files). The page asks for the fast part first and the conflicts afterwards."""
        ps = self.store.get(pid)
        enabled = [m for m in ps["mods"] if m not in ps["disabled"]]
        with perflog.timed(f"{self.game.id}: load-order check", quiet=True) as t:
            res = order.compute_order(self.mods, enabled, ps["auto_sort"], self.game_version)
            t.note(mods=len(enabled))
        gh = {f"local:{k}" for k in self.github.records()}
        label = lambda i: "the GitHub copy" if i in gh else "the Steam copy" if (self.mods.get(i) or {}).get("source") == "workshop" else "the local copy"
        for i in res["issues"]:
            if i["code"] == "same_id":   # say which one is the GitHub copy
                i["message"] = order.same_id_message(self.mods[i["module"]]["name"], label(i["module"]), label(i["related"]))
        out = {"issues": res["issues"], "notes": res["notes"], "conflicts": [], "counts": {}, "truncated": False,
               "pending": not conflicts, "game_sync": self.last_sync}
        if conflicts:
            out.update(self.conflicts_job(pid, res["order"])())
        return out

    def conflicts_job(self, pid, ordr=None, background=False, progress=None):
        """Snapshot what the scan needs (quick, done under the app lock) and return the slow part as a function
        that can run without holding it, so switching games or editing a playset never waits for a scan.
        An answer worked out before is returned as it was. A request from the user stops any older scan (so clicks
        cannot pile up); the background pre-scan (`background=True`) is the one that gives way to the user."""
        ordr, van, key = self._scan_inputs(pid, ordr)
        mods, files, defs, gen, trusted = dict(self.mods), self.files, self.game.def_dirs, self.scan_gen, self._trusted
        hit = self._results.get(key)
        if hit is not None:
            return lambda: hit
        if progress:   # the start-up pass: nobody else is asking, so no giving way; report how far it is instead
            stop = lambda: False
        elif background:
            start = self._scan_token
            stop = lambda: time.sleep(0.002) or self._scan_token is not start   # also yields, so the page stays quick
        else:
            token = self._scan_token = object()
            stop = lambda: self._scan_token is not token

        def run():
            if not self.game.has_conflicts:  # Bannerlord modules do not share script folders: nothing meaningful to compare
                return {"conflicts": [], "counts": {}, "truncated": False, "pending": False}
            with perflog.timed(f"{self.game.id}: conflict scan", mods=len(ordr), base_game=bool(van)) as t:
                try:
                    conflicts = scan.find_conflicts(mods, ordr, files, defs, van, trusted=trusted, should_stop=stop, progress=progress)
                except scan.ScanCancelled:
                    t.note(cancelled=True)
                    return {"conflicts": [], "counts": {}, "truncated": False, "pending": True, "cancelled": True}
                t.note(found=len(conflicts))
            res = scan.summarize(conflicts)
            if gen == self.scan_gen:   # the mods changed meanwhile: this answer is already out of date
                self._keep_result(key, res)
            return res
        return run

    def _scan_inputs(self, pid, ordr=None):
        """(load order, base game or None, result key) of a playset's conflict scan."""
        if ordr is None:
            ps = self.store.get(pid)
            enabled = [m for m in ps["mods"] if m not in ps["disabled"]]
            ordr = order.compute_order(self.mods, enabled, ps["auto_sort"], self.game_version)["order"]
        van = None
        if self.game_dir and self.game_dir.is_dir() and self.store.settings()["include_vanilla"]:
            van = (self.game_dir, self.game.vanilla_only)
        return ordr, van, (tuple(ordr), str(van[0]) if van else "", self.scan_gen)

    def _keep_result(self, key, res):
        if len(self._results) >= RESULT_CACHE:
            self._results.pop(next(iter(self._results)), None)
        self._results[key] = res

    def cache_keys(self):
        """The mod folders (and the base game's) this game's saved parses are filed under (see scan.shard_key)."""
        keys = {scan.shard_key(m["root"], m.get("only", ())) for m in self.mods.values() if m.get("exists") and m.get("root")}
        if self.game_dir and Path(self.game_dir).is_dir():
            keys.add(scan.shard_key(self.game_dir, self.game.vanilla_only))
        return keys

    def warm_order(self):
        """The playsets the start-up pass works out, the active one first."""
        data = self.store.data
        return list(dict.fromkeys(p for p in [data["active"], *data["playsets"]] if p in data["playsets"]))

    def warm_job(self):
        """What a start-up worker process needs to work out every playset's conflicts on its own (see bootworker), or
        None when there is nothing to compare. Only plain data: the worker reads files, it never writes."""
        if not self.game.has_conflicts or not self.mods:
            return None
        names = self.store.data["playsets"]
        todo = []
        for pid in self.warm_order():
            ordr, van, key = self._scan_inputs(pid)
            if key not in self._results:
                todo.append({"key": key, "name": names[pid]["name"], "order": ordr, "vanilla": van})
        if not todo:
            return None
        return {"mods": dict(self.mods), "defs": self.game.def_dirs, "cache": str(self.parse_cache_file()), "playsets": todo}

    def adopt_warm(self, job, answer):
        """Take a worker's answers (made for `job`) as if this process had worked them out. Answers for mods that changed
        since the job was made are dropped. Returns how many playsets were taken."""
        if job["mods"] != self.mods:
            return 0
        scan.add_entries(answer["entries"], answer.get("roots"))
        self.files.update(answer["files"])
        self._trusted.update(answer["trusted"])
        n = 0
        for ps, res in zip(job["playsets"], answer["results"]):
            if ps["key"][2] == self.scan_gen:
                self._keep_result(ps["key"], res)
                n += 1
        return n

    def adopt_saved(self, job, answer):
        """Take a playset's answer saved at an earlier start (its mods have not changed since: see bootworker.playset_fingerprint)."""
        if job["mods"] != self.mods:
            return 0
        ps = job["playsets"][0]
        if ps["key"][2] != self.scan_gen:
            return 0
        self._keep_result(ps["key"], answer)
        return 1

    def compare(self, a, b):
        res = compare.compare_playsets(self.mods, self.store.get(a), self.store.get(b))
        res["summary"] = {}
        for key, pid in (("a", a), ("b", b)):
            an = self.analyse(pid)
            res["summary"][key] = {"errors": sum(i["severity"] == "error" for i in an["issues"]),
                                   "warnings": sum(i["severity"] != "error" for i in an["issues"]),
                                   "conflicts": len([c for c in an["conflicts"] if c["kind"] != "patch"
                                                     and not c.get("vanilla")])}
        return res

    # ---- playsets ----
    def update(self, pid, fields):
        if isinstance(fields.get("saves_folder"), str):
            self.check_saves_folder(fields["saves_folder"].strip().strip('"').strip())
        ps = self.store.update(pid, **fields)
        if ps["auto_sort"] and {"mods", "disabled", "auto_sort"} & set(fields):
            ps = self.store.update(pid, record=False, mods=order.sort_playset(self.mods, ps["mods"], ps["disabled"],
                                                                              self.game_version))   # part of the same edit for Undo
        if {"mods", "disabled"} & set(fields) and "winners" not in fields:
            ps = self._prune_winners(pid, ps)
        return ps

    def _prune_winners(self, pid, ps):
        """Forget "A wins over B" choices that no longer hold: a mod left the playset or was disabled, or the order was
        changed by hand so that B now loads after A (the user's newer decision stands)."""
        win = ps.get("winners") or []
        if not win:
            return ps
        pos = {m: i for i, m in enumerate(m for m in ps["mods"] if m not in ps["disabled"])}
        keep = [x for x in win if x[0] in pos and x[1] in pos and pos[x[0]] > pos[x[1]]]
        return self.store.update(pid, record=False, winners=keep) if len(keep) != len(win) else ps

    def choose_winners(self, pid, pairs, forget=False):
        """"This mod should win over that one": the winner is moved to load right after the loser (only as far as needed),
        and the choice is kept, so Sort now keeps honouring it. `forget` removes the choices instead."""
        if not isinstance(pairs, list) or not all(isinstance(x, list) and len(x) == 2 and all(isinstance(i, str) for i in x) for x in pairs):
            raise ValueError("Say which mod should win over which.")
        ps = self.store.get(pid)
        now = [tuple(x) for x in ps.get("winners", [])]
        pairs = [(w, l) for w, l in pairs if w != l]
        if forget:
            gone = set(pairs)
            return self.store.update(pid, winners=[list(x) for x in now if x not in gone])
        enabled = [m for m in ps["mods"] if m not in ps["disabled"]]
        for w, l in pairs:
            if w not in enabled or l not in enabled:
                raise ValueError("Both mods must be enabled in this playset.")
        opposite = {(l, w) for w, l in pairs}
        new = list(dict.fromkeys([x for x in now if x not in opposite] + pairs))
        hard = {}
        for a, b in order._edges(self.mods, enabled):
            hard.setdefault(a, set()).add(b)
        name = lambda i: self.mods[i]["name"] if i in self.mods else i
        for w, l in pairs:
            if smartsort._reaches(hard, w, l):
                raise ValueError(f"{name(l)} needs {name(w)} (a dependency), so {name(w)} has to load first and cannot win.")
        for w, l in pairs:
            adj = {a: set(b) for a, b in hard.items()}
            for w2, l2 in new:
                if (w2, l2) != (w, l):
                    adj.setdefault(l2, set()).add(w2)
            if smartsort._reaches(adj, w, l):
                raise ValueError(f"{name(w)} cannot win over {name(l)}: it would go against another choice you made. Forget that choice first.")
        soft = [(l, w, f"you chose {name(w)} to win over {name(l)}") for w, l in new]
        mods = order.sort_playset(self.mods, ps["mods"], ps["disabled"], self.game_version, soft)
        return self.store.update(pid, mods=mods, winners=[list(x) for x in new])

    def crash_job(self, pid):
        """Crash help (beta): read the game's logs and rank the likely culprits (see crash.py). Snapshot here, under the
        app lock; the returned function reads the log files and runs without it."""
        ps = self.store.get(pid)
        enabled = [m for m in ps["mods"] if m not in ps["disabled"] and m in self.mods]
        issues = order.compute_order(self.mods, enabled, False, self.game_version)["issues"]
        label = {"new": "added since the app last looked at your mods", "updated": "updated since the app last looked at your mods"}
        changed = {m: label[c] for m in enabled if (c := self.library.change(m)) in label}
        mods, game, user_dir, gid = dict(self.mods), self.game, self.user_dir, self.game.id

        def run():
            res = crash.analyse(game, mods, enabled, issues, changed, crash.log_files(game, user_dir))
            gamelog.log(gid, f"Crash help: {len(res['logs'])} log files read, {len(res['reasons'])} known causes, suspects: "
                             + (", ".join(f"{s['name']} ({s['score']})" for s in res["suspects"][:5]) or "none"))
            return res
        return run

    def rnw_manager(self):
        """Random New World (beta), Europa Universalis V only (see rnw.py)."""
        if self.game.id != "eu5":
            raise ValueError("Random New World only works with Europa Universalis V.")
        if getattr(self, "_rnw", None) is None:
            self._rnw = rnw.Manager(self)
        return self._rnw

    def smart_sort_job(self, pid):
        """Sort by dependencies AND by who overwrites whom (see smartsort). Snapshot here (quick, under the app lock);
        the returned function reads the mods' files, which can take a while, and runs without it. Its answer goes to
        smart_sort_apply, under the lock again."""
        ps = self.store.get(pid)
        enabled = [m for m in ps["mods"] if m not in ps["disabled"]]
        base = order.compute_order(self.mods, enabled, True, self.game_version)["order"]   # valid by dependencies
        mods, files, defs, trusted, has = dict(self.mods), self.files, self.game.def_dirs, self._trusted, self.game.has_conflicts
        winners = [list(x) for x in ps.get("winners", [])]

        def run():
            if not has:   # Bannerlord modules do not share script folders: nothing to compare
                return {"enabled": enabled, "edges": [], "report": {"rules": [], "ties": [], "tie_count": 0, "dropped": 0, "no_conflicts": True}}
            conflicts = scan.find_conflicts(mods, base, files, defs, None, trusted=trusted)
            sizes = {m: len(files.get((mods[m]["root"], tuple(mods[m].get("only", ()))), ())) for m in base if m in mods}
            return {"enabled": enabled, **smartsort.plan(mods, base, conflicts, sizes, winners)}
        return run

    def smart_sort_apply(self, pid, res):
        ps = self.store.get(pid)
        if [m for m in ps["mods"] if m not in ps["disabled"]] != res["enabled"]:
            raise ValueError("The playset changed while it was being sorted. Press Sort now again.")
        before = [m for m in ps["mods"] if m not in ps["disabled"]]
        new = order.sort_playset(self.mods, ps["mods"], ps["disabled"], self.game_version, res["edges"])
        ps = self._prune_winners(pid, self.store.update(pid, mods=new))
        after = [m for m in ps["mods"] if m not in ps["disabled"]]
        rep = dict(res["report"])
        rep["moved"] = sum(1 for a, b in zip(before, after) if a != b)
        rep["rules"] = [{**r, "first_name": self.mods[r["first"]]["name"], "second_name": self.mods[r["second"]]["name"]}
                        for r in rep["rules"] if r["first"] in self.mods and r["second"] in self.mods]
        rep["ties"] = [{**t, "a_name": self.mods[t["a"]]["name"], "b_name": self.mods[t["b"]]["name"]}
                       for t in rep["ties"] if t["a"] in self.mods and t["b"] in self.mods]
        gamelog.log(self.game.id, f"Sort: {rep['moved']} moved by {len(rep['rules'])} overwrite rules, {rep['tie_count']} clashing pairs left in your order")
        return {"playset": ps, "report": rep}

    def enable(self, pid, mid):
        ps = self.store.get(pid)
        if mid not in self.mods:
            raise ValueError("Unknown mod.")
        enabled = [m for m in ps["mods"] if m not in ps["disabled"]]
        wanted = order.missing_required(self.mods, [mid]) + [mid]
        mods = ps["mods"] + [m for m in wanted if m not in ps["mods"]]
        return self.update(pid, {"mods": mods, "disabled": [m for m in ps["disabled"] if m not in wanted]}) \
            if set(wanted) - set(enabled) else ps

    def bulk(self, pid, act):
        ps = self.store.get(pid)
        if act == "enable_all":
            return self.update(pid, {"disabled": []})
        if act == "disable_all":
            return self.store.update(pid, disabled=list(ps["mods"]))
        keep = [m for m in ps["mods"] if m in self.mods]  # prune: drop mods that are no longer installed
        return self.store.update(pid, mods=keep, disabled=[m for m in ps["disabled"] if m in keep])

    def import_playset(self, doc):
        if isinstance(doc, dict) and "text" in doc and "format" not in doc:   # a plain text mod list (pasted or a .txt file)
            doc = text_to_shared(doc["text"], str(doc.get("name") or "Imported"))
        pid, missing = self.store.import_shared(doc, self.mods, self.game.id)
        if self.store.get(pid)["auto_sort"]:
            self.update(pid, {"auto_sort": True})
        return {"id": pid, "missing": missing}

    # ---- presets / downloads ----
    def list_presets(self):
        return [presets.summarize(p, self.mods) for p in presets.load_all(self.game).values()]

    def apply_preset(self, preset_id):
        p = presets.load_all(self.game).get(preset_id)
        if not p:
            raise KeyError(preset_id)
        ids, off, missing = presets.to_playset_args(p, self.mods)
        official = [i for i in self.starting_mods([]) if i not in ids]   # Workshop presets never list Native & co.
        ids = official + ids
        pid = self.store.create(p["name"], ids, off, notes=(p["description"] or "")[:2000])
        self.update(pid, {"auto_sort": self.store.get(pid)["auto_sort"]})
        return {"id": pid, "missing": missing, "status": p["status"]}

    def save_preset(self, pid, preset_id, name):
        doc = presets.from_playset(self.game, self.store.get(pid), self.mods, preset_id, name)
        return presets.save_user_preset(self.game, doc)

    def import_collection(self, text, post=None):
        doc = collections.import_collection(self.game, text, post or collections.default_post)
        return presets.save_user_preset(self.game, doc)

    MOD_UPDATE_EVERY = 20 * 3600   # the daily check asks Steam at most this often per game

    _ws_times_cache = (None, {})

    def _ws_times(self):
        """{Workshop id: when the installed version was published} from Steam's appworkshop_<app id>.acf (no network),
        read again only when that file changes. Gives the Library's "Up to date only" filter its dates."""
        if not self.workshop_dir or not self.game.app_id:
            return {}
        acf = Path(self.workshop_dir).parent.parent / f"appworkshop_{self.game.app_id}.acf"
        try:
            key = (str(acf), acf.stat().st_mtime_ns)
        except OSError:
            return {}
        if self._ws_times_cache[0] != key:
            self._ws_times_cache = (key, updates.local_times(self.workshop_dir, self.game.app_id))
        return self._ws_times_cache[1]

    def game_versions(self, get=None):
        """[{version, date, title}] newest first, from the game's Steam announcements (gameversions.py)."""
        return {"versions": gameversions.fetch(self.game.app_id, get)}

    def mod_updates(self, post=None, auto=False, now=None):
        """Which Workshop mods Steam has a newer version of. `auto` is the daily check the page makes when a game opens
        (only with the setting "Tell me when Workshop mods were updated" on): it asks at most once per MOD_UPDATE_EVERY
        and answers {"skipped": true} in between, else {"items": [...]}. Pressing the button always asks."""
        now = time.time() if now is None else now
        if auto:
            last = self.store.settings()["mod_updates_checked"]
            if 0 <= now - last < self.MOD_UPDATE_EVERY:
                return {"skipped": True, "items": []}
        gh = [] if auto else self.github.check(self.mods)   # GitHub mods only on the button, never in the daily Steam check
        try:
            items = updates.check(self.mods, self.workshop_dir, self.game.app_id, post or collections.default_post)
        except (ValueError, OSError) as e:
            if not gh:
                raise
            items = [{"id": "", "name": "Steam Workshop", "kind": "steam-error", "status": "error", "error": str(e)}]   # GitHub's answers still count
        items = items + gh
        if auto:
            with self.state_lock or self.lock:
                self.store.update_settings(mod_updates_checked=int(now))
            return {"skipped": False, "items": items}
        return items

    def _files_of(self, mid):
        m = self.mods.get(mid)
        if not m or not m["exists"]:
            return {}
        key = (m["root"], tuple(m.get("only", ())))
        if key not in self.files:
            self.files[key] = scan.list_files(m["root"], m.get("only", ()))
        return self.files[key]

    def _load_order(self, pid):
        ps = self.store.get(pid)
        enabled = [m for m in ps["mods"] if m not in ps["disabled"] and m in self.mods]
        return order.compute_order(self.mods, enabled, ps["auto_sort"], self.game_version)["order"]

    def tree_job(self, pid, mid=None):
        """Snapshot the load order now; the file listing (slow on first use) runs outside the lock."""
        ordr = self._load_order(pid)
        if mid is not None and mid not in self.mods:
            raise ValueError("Unknown mod.")
        mods = dict(self.mods)
        return (lambda: self.mod_tree(pid, mid, ordr, mods)) if mid is not None else (lambda: self.result_tree(pid, ordr, mods))

    def mod_tree(self, pid, mid, ordr=None, mods=None):
        """Files of one mod, each with the other enabled mods that also provide it (later in order wins)."""
        if mid not in self.mods:
            raise ValueError("Unknown mod.")
        ordr = ordr if ordr is not None else self._load_order(pid)
        pos = {m: i for i, m in enumerate(ordr)}
        mine = self._files_of(mid)
        others = {}
        for o in ordr:
            if o != mid:
                for rel in self._files_of(o):
                    if rel in mine:
                        others.setdefault(rel, []).append(o)
        out = []
        for rel in sorted(mine)[:MAX_TREE]:
            oth = others.get(rel, [])
            later = [o for o in oth if pos[o] > pos.get(mid, -1)]
            out.append({"path": rel, "overridden_by": later[-1] if later else None,
                        "overrides": [o for o in oth if o not in later]})
        return {"files": out, "total": len(mine), "truncated": len(mine) > MAX_TREE}

    def result_tree(self, pid, ordr=None, mods=None):
        """The merged file list of the whole playset: for each path, which mod supplies the winning copy."""
        ordr = ordr if ordr is not None else self._load_order(pid)
        win, count = {}, {}
        for i, m in enumerate(ordr):
            for rel in self._files_of(m):
                win[rel] = i
                count[rel] = count.get(rel, 0) + 1
        paths = sorted(win)[:MAX_RESULT]
        return {"mods": ordr, "files": [[r, win[r], count[r]] for r in paths],
                "total": len(win), "truncated": len(win) > MAX_RESULT}

    def download(self, ids, method):
        ids = workshop.clean_ids(ids)
        if method == "steam":
            return {"method": "steam", "opened": workshop.open_pages(ids, self.opener, delay=0.3)}
        if method == "steamcmd":
            s = self.store.settings()
            after = self._install_download if self.game.kind == "modules" else None
            job = self.downloads.start(s["steamcmd"], s["steam_user"], ids, after=after)
            return {"method": "steamcmd", "job": job}
        raise ValueError("Unknown download method.")

    def _install_download(self, wid, folder):
        """A steamcmd download for a Bannerlord-style game (runs on the download thread): the game only loads modules
        from its Modules folder or Steam's own subscriptions, so the item is copied into Modules, and playsets listing
        the Workshop item now list that copy. Steam never updates it; while it is there the game loads it, not a
        subscribed copy (a way to keep a version that works)."""
        rep = install.install_module_folder(folder, self.game_root, wid, self.cfg)
        with self.state_lock or self.lock:
            self.rescan()
            self.store.replace_mod(f"ws:{wid}", rep["id"])
        return rep

    # ---- install / launch ----
    def install_zip(self, path, name):
        if self.game.kind == "wrsr":
            raise ValueError(f"{self.game.name}: put the mod's folder into media_soviet/workshop_wip in the game folder, then press Rescan.")
        if self.game.kind == "modules":
            rep = install.install_modules_archive(path, self.game_root, name, self.cfg)
            self.rescan()
            return rep
        if not self.user_dir:
            raise ValueError(f"{self.game.name} user directory not found")
        rep = install.install_archive(path, self.user_dir, name, self.cfg)
        self.rescan()
        return rep

    def uninstall(self, mid):
        if self.game.kind == "wrsr":
            raise ValueError(f"{self.game.name}: unsubscribe in Steam, or delete the mod's folder from media_soviet/workshop_wip.")
        if self.game.kind == "modules":
            if mid not in self.mods or not self.game_root:
                raise ValueError("Unknown mod.")
            where = install.uninstall_module(self.game_root, self.mods[mid], self.cfg)
            self.rescan()
            return {"backup": where}
        if not self.user_dir or mid not in self.mods:
            raise ValueError("Unknown mod.")
        where = install.uninstall(self.user_dir, self.mods[mid], self.cfg)
        self.github.forget(mid.split(":", 1)[1])   # no longer tracked (the files are in the backup folder)
        self.rescan()
        return {"backup": where}

    # ---- playset groups (docs/28) ----
    def group_action(self, act, b):
        """Change the playset groups (the app's own file; no game file, launcher or playset is touched). -> {groups, id?}"""
        ids = list(self.store.data["playsets"])
        g, out = self.groups, {}
        if act == "create":
            out["id"] = g.create(b.get("name"), b.get("icon") or "", b.get("color") or "")
        elif act == "edit":   # name, icon and colour in one go; what is left out stays
            g.edit(str(b.get("id", "")), b.get("name"), b.get("icon"), b.get("color"))
        elif act == "rename":
            g.rename(str(b.get("id", "")), b.get("name"))
        elif act == "delete":
            g.delete(str(b.get("id", "")))
        elif act == "collapse":
            g.collapse(str(b.get("id", "")), b.get("collapsed"))
        elif act == "reorder":
            g.reorder(b.get("ids"))
        elif act == "move":
            g.move(str(b.get("playset", "")), str(b.get("group", "")), ids, b.get("index"))
        else:
            raise KeyError(act)
        return {**out, "groups": g.view(ids)}

    # ---- GitHub mods (docs/27) ----
    def _github_ok(self):
        if self.game.kind != "paradox":
            raise ValueError(f"GitHub mods are for games with a mod folder; {self.game.name} keeps its mods in its Modules folder.")

    def _github_done(self, job):
        """Runs at the end of a GitHub job (on its thread): the mod list is read again under the app's lock."""
        with self.state_lock or self.lock:
            self.rescan()

    def github_lookup(self, b):
        self._github_ok()
        return self.github.lookup(str(b.get("repo", "")), str(b.get("branch") or ""))

    def github_add(self, b):
        self._github_ok()
        return {"job": self.github.start_add(str(b.get("repo", "")), str(b.get("branch") or ""), str(b.get("folder") or ""), self._github_done)}

    def github_update(self, b):
        self._github_ok()
        return {"job": self.github.start_update(str(b.get("id", "")), b.get("discard_changes") is True, self._github_done)}

    def github_undo(self, b):
        self._github_ok()
        return {"job": self.github.start_undo(str(b.get("id", "")), self._github_done)}

    def github_skip(self, b):
        """Skip the version a check found: it is not offered again until a newer one appears."""
        self._github_ok()
        self.github.skip(str(b.get("id", "")), str(b.get("commit", "")))
        return self.github.summary(self.mods)

    def github_unskip(self, b):
        self._github_ok()
        self.github.unskip(str(b.get("id", "")))
        return self.github.summary(self.mods)

    def github_forget(self, b):
        mid = str(b.get("id", ""))
        if not mid.startswith("local:") or not self.github.forget(mid.split(":", 1)[1]):
            raise ValueError("That mod is not tracked as a GitHub mod.")
        return self.github.summary(self.mods)

    def swap_mod(self, pid, old, new):
        """In one playset, the GitHub copy of a mod takes the place of another copy of it (same metadata id), at the same
        position and with the same on/off state; the playset's notes and "this wins" choices follow. Nothing on disk is
        touched: the Steam subscription and the Workshop folder stay as they are. One Undo step."""
        ps = self.store.get(pid)
        m_old, m_new = self.mods.get(old), self.mods.get(new)
        if not m_old or not m_new or old == new:
            raise ValueError("Unknown mod.")
        if not m_new.get("exists"):
            raise ValueError(f"The files of {m_new['name']} were not found.")
        if not new.startswith("local:") or new.split(":", 1)[1] not in self.github.records():
            raise ValueError("The copy to switch to must be a mod added from GitHub.")
        if not m_old.get("meta_id") or m_old.get("meta_id") != m_new.get("meta_id"):
            raise ValueError("These are not two copies of the same mod (their ids differ), so one cannot replace the other.")
        if old not in ps["mods"]:
            raise ValueError(f"{m_old['name']} is not in this playset.")
        had, off_old = new in ps["mods"], old in ps["disabled"]
        mods = [m for m in ps["mods"] if m != old] if had else [new if m == old else m for m in ps["mods"]]
        disabled = [m for m in ps["disabled"] if m not in (old, new)]
        if had and new in ps["disabled"] and off_old:
            disabled.append(new)       # both were off: stays off
        elif not had and off_old:
            disabled.append(new)       # the old copy was switched off: so is the new one
        notes = dict(ps.get("mod_notes") or {})
        if old in notes:
            n = notes.pop(old)
            notes.setdefault(new, n)
        winners = []
        for w in ps.get("winners") or []:
            a, b2 = (new if x == old else x for x in w)
            if a != b2 and [a, b2] not in winners:
                winners.append([a, b2])
        return self.update(pid, {"mods": mods, "disabled": disabled, "mod_notes": notes, "winners": winners})

    def saves_location(self, pid):
        """(folder the game will read saves from, key for the launch record)."""
        ps = self.store.get(pid)
        if ps["separate_saves"]:
            return self.playset_saves_dir(pid, ps), f"playset:{pid}"
        game_saves = self.user_dir / self.game.saves_dir_name
        aside = saves.shared_dir(game_saves)   # the game's own saves wait here while another playset's are linked in
        return (aside if saves.is_link(game_saves) and aside.is_dir() else game_saves), "shared"

    def saves_home(self, pid):
        """Make `pid` the one playset that plays with the game's own save folder; every other playset of this game
        gets (or keeps) a save folder of its own. Nothing is moved: the game's saves simply stay with `pid`."""
        if not self.game.has_saves:
            raise ValueError(f"{self.game.name} keeps its saves itself; this app does not switch them.")
        self.store.get(pid)
        for other in list(self.store.data["playsets"]):
            self.store.update(other, record=False, separate_saves=other != pid)
        return {"home": pid, "own": [p for p in self.store.data["playsets"] if p != pid]}

    # ---- bringing saves in from another playset, the game's own saves or a folder (copies only) ----
    def game_saves_folder(self):
        """Where the game's own saves are right now: its save folder, or `<save folder> (shared)` while a playset's own
        folder is linked in. None when there is nothing of its own."""
        game_saves = self.user_dir / self.game.saves_dir_name
        aside = saves.shared_dir(game_saves)
        if saves.is_link(game_saves):
            return aside if aside.is_dir() and not saves.is_link(aside) else None
        return game_saves if game_saves.is_dir() else None

    def _saves_source_dir(self, pid, source):
        """The folder an import reads from: {kind: 'playset', id} | {kind: 'game'} | {kind: 'folder', path}."""
        if not self.game.has_saves or not self.user_dir:
            raise ValueError(f"{self.game.name} keeps its saves itself; this app does not switch them.")
        kind = source.get("kind") if isinstance(source, dict) else None
        if kind == "playset":
            other = str(source.get("id", ""))
            if other == pid:
                raise ValueError("That is this playset's own save folder. Choose another source.")
            return self.playset_saves_dir(other, self.store.get(other))
        if kind == "game":
            folder = self.game_saves_folder()
            if folder is None:
                raise ValueError("The game has no saves of its own to bring in.")
            return folder
        if kind == "folder":
            path = validate_saves_folder(source.get("path", ""))
            if not path:
                raise ValueError("Choose the folder that holds the saves.")
            return Path(path)
        raise ValueError("Choose where the saves come from: another playset, the game's own saves, or a folder.")

    def saves_sources(self, pid):
        """What the import menu can offer: every other playset that has saves of its own, and the game's own saves."""
        ps = self.store.get(pid)
        out = []
        if not (self.game.has_saves and self.user_dir):
            return {"sources": out, "own": 0}
        for oid, ops in self.store.data["playsets"].items():
            if oid == pid or not ops.get("separate_saves", True):
                continue
            n = saves.list_files(self.playset_saves_dir(oid, self.store.get(oid)), limit=0)["count"]
            if n:
                out.append({"kind": "playset", "id": oid, "name": ops["name"], "count": n})
        g = self.game_saves_folder()
        n = saves.list_files(g, limit=0)["count"] if g else 0
        if n:
            out.append({"kind": "game", "name": "The game's existing saves", "count": n})
        # `own` = saves already in this playset's own folder. Play asks where saves come from when it is 0 and there is
        # somewhere to take them from: switching to an empty folder otherwise looks like every save was deleted.
        own = saves.list_files(self.playset_saves_dir(pid, ps), limit=0)["count"] if ps.get("separate_saves", True) else 0
        return {"sources": out, "own": own}

    def saves_files(self, pid, source):
        """The save files in one source (newest first), for the tick list."""
        folder = self._saves_source_dir(pid, source)
        return {"folder": str(folder), **saves.list_files(folder)}

    def import_saves(self, pid, source, files=None, on_clash="skip"):
        """Copy saves into this playset's own save folder. Nothing in the source changes; a save that is replaced goes to
        `<config>/saves-replaced/<playset>/<date>/` first. The playset always keeps a save folder of its own."""
        ps = self.store.get(pid)
        if pid == NO_MODS_ID:
            raise ValueError("The playset with no mods has no saves of its own.")
        src = self._saves_source_dir(pid, source)
        if files is not None and not (isinstance(files, list) and all(isinstance(f, str) for f in files)):
            raise ValueError("'files' must be a list of file names.")
        self.check_saves_folder(ps.get("saves_folder"))
        if not ps["separate_saves"]:
            self.store.update(pid, record=False, separate_saves=True)
        res = saves.import_saves(src, self.playset_saves_dir(pid, ps), files, on_clash,
                                 backup_dir=self.cfg / "saves-replaced" / pid, stamp=time.strftime("%Y-%m-%d %H-%M-%S"))
        gamelog.log(self.game.id, f"SAVES: playset {ps['name']!r}: copied {res['copied']} from {src} "
                    f"(skipped {res['skipped']}, replaced {res['replaced']}, kept both {res['both']})", [])
        return {**res, "into": str(self.playset_saves_dir(pid, ps))}

    def check_save_version(self, pid):
        """Raise SaveVersionWarning when the saves about to be used were made on another minor release."""
        if not self.store.settings()["save_version_check"] or not self.game_version or not self.user_dir:
            return
        folder, key = self.saves_location(pid)
        saved, source = saves.saved_on(self.cfg, key, folder)
        a, b = saves.minor_of(saved), saves.minor_of(self.game_version)
        if a and b and a != b:
            raise SaveVersionWarning(a, b, source)

    def _play_exe(self):
        """(executable, its fixed arguments) Play starts for a Paradox game: the one set with --game-exe, else the one
        the game's launcher starts (launcher-settings.json). Going through Steam would open the Paradox launcher, which
        writes its own playset over the load file. (None, []) = start through Steam (EU5 has no launcher folder)."""
        if self.game_exe:
            return self.game_exe, []
        exe, args = launcher_exe(self.game_root) if self.game.kind == "paradox" else (None, [])
        return (str(exe), args) if exe else (None, [])

    def _play_via(self):
        if self.game.kind == "wrsr" and not self.game_exe:
            exe = self._wrsr_exe()
            return (f"{exe} (directly, without the game's setup menu; Graphics settings changes it)" if exe
                    else "Steam (steam://run/%s), which shows the game's setup menu" % self.game.app_id)
        if self.game.kind == "modules" or self.game_exe:
            return "the game executable you set" if self.game_exe else "the game executable"
        exe, args = self._play_exe()
        if exe:
            return " ".join([exe, *args]) + " (directly, not through the Paradox launcher)"
        return "Steam (steam://run/%s)" % self.game.app_id if self.game.app_id != "0" else "nothing: set a game executable"

    def _chosen(self, pid, only):
        """Enabled mod ids (optionally a subset of them) and how many errors that subset has (None for no subset)."""
        ids = self.store.export(pid, self.mods)
        problems = None
        if only is not None:
            if not isinstance(only, list) or not all(isinstance(i, str) for i in only):
                raise ValueError("'only' must be a list of mod ids.")
            want = set(only)
            if not want <= set(ids):
                raise ValueError("Some chosen mods are not enabled in this playset.")
            if not want:
                raise ValueError("Choose at least one mod to launch with.")
            ids = [i for i in ids if i in want]
            problems = sum(1 for i in order.compute_order(self.mods, ids, False, self.game_version)["issues"]
                           if i["severity"] == "error")
        return ids, problems

    def playset_saves_dir(self, pid, ps):
        """Where a playset with its own saves keeps them: the folder the user chose, else one in the app's data folder."""
        return Path(ps["saves_folder"]) if ps.get("saves_folder") else self.cfg / "saves" / pid

    def check_saves_folder(self, folder):
        """Refuse a chosen save folder that would loop into the game's own save folder (checked when it is set and at Play)."""
        if folder and self.game.has_saves and self.user_dir:
            saves.check_target(self.user_dir / self.game.saves_dir_name, folder)

    def _switch_saves(self, pid, ps):
        """Point the game's save folder at this playset's own folder, or back at the game's normal one."""
        if not self.game.has_saves or not self.user_dir:
            return None
        game_saves = self.user_dir / self.game.saves_dir_name
        chosen = [p["saves_folder"] for p in self.store.data["playsets"].values() if p.get("saves_folder")]
        if ps["separate_saves"]:
            self.check_saves_folder(ps.get("saves_folder"))
            try:   # a start that cannot ask (shortcut, --play): at least say in the log why the saves look gone
                info = self.saves_sources(pid)
                if not info["own"] and info["sources"]:
                    gamelog.log(self.game.id, f"SAVES: playset {ps['name']!r} has an empty save folder of its own; the game will show no saves. "
                                f"Saves exist in: {', '.join(s['name'] for s in info['sources'])}. Bring them in from the playset's Play or settings menu.", [])
            except Exception:
                pass
            return saves.activate(game_saves, self.playset_saves_dir(pid, ps))
        return saves.deactivate(game_saves, [self.cfg / "saves", *chosen])   # shared: undo a playset link left by an earlier launch

    def _launch_modules(self, pid, ps, only):
        """Bannerlord-style start: no load file; the game is run with the module list on its command line."""
        if not self.game_root:
            raise ValueError(f"The {self.game.name} install folder is not set. Open Settings → Game.")
        exe = Path(self.game_exe) if self.game_exe else self.game_root.joinpath(*self.game.exe_rel)
        if not exe.is_file():
            raise ValueError(f"{self.game.name} was not found at {exe}. Set the game folder in Settings, or start it from Steam.")
        ids, problems = self._chosen(pid, only)
        modules = [self.mods[i]["meta_id"] for i in ids if i in self.mods and self.mods[i].get("meta_id")]
        if not modules:
            raise ValueError("Nothing to launch: no module in this playset can be found.")
        args = [*self.game.launch_prefix, module_list_argument(modules), *launch.validate_launch_args(ps["launch_args"])]
        gamelog.log(self.game.id, f"PLAY: playset {ps['name']!r}, {len(modules)} modules", [
            f"{i}. {mid}  {self.mods[mid]['name']!r}  {self.mods[mid]['root']}" for i, mid in enumerate(ids, 1) if mid in self.mods
        ] + [f"start: {exe} {' '.join(args)}"])
        saves_note = self._switch_saves(pid, ps)
        res = launch.start(self.game, str(exe), args)
        gamelog.log(self.game.id, f"started the game: {res}; saves: {saves_note or 'shared'}")
        return {"written": len(modules), "file": "command line", "saves": saves_note, "partial": only is not None,
                "problems": problems, "modules": modules, **res}

    def _launch_wrsr(self, pid, ps, only):
        """Workers & Resources: move local mod folders in or out of workshop_wip to match the playset (wrsr.apply), then
        start the game's program directly (_wrsr_exe), so the game's own setup menu does not show."""
        if not self.game_root:
            raise ValueError(f"The {self.game.name} install folder is not set. Open Settings → Game.")
        ids, problems = self._chosen(pid, only)
        res = wrsr.apply(self.game_root, self.mods, ids)
        notes = [f"could not switch: {s}" for s in res["skipped"]]
        if res["workshop_off"]:
            notes.append(f"Workshop: {len(res['workshop_on'])} items on, {len(res['workshop_off'])} off "
                         "(subscribed items switched off in config.ini; the ones on are linked into workshop_wip)")
        gamelog.log(self.game.id, f"PLAY: playset {ps['name']!r}, {len(res['on'])} local mods on, {len(res['off'])} off, "
                    f"{len(res['moved'])} folders moved; Workshop {len(res['workshop_on'])} on, "
                    f"{len(res['workshop_off'])} off, subscribed items {res['subscribed']}",
                    [f"{mid} -> {to}" for mid, to in res["moved"] + res["links"]] + notes)
        if res["moved"]:
            self.rescan()
        played_at = time.time()
        exe = self._wrsr_exe()
        out = launch.start(self.game, exe, launch.validate_launch_args(ps["launch_args"]))
        gamelog.log(self.game.id, f"started the game: {out}" + (f" ({exe})" if exe else ""))
        from . import wrinject
        s256 = False
        if self.store.settings()["speed256x"]:   # off by default; Settings → Playing → Speed256x
            dll = wrinject.dll_path(self.cfg)
            running = getattr(self, "_s256_thread", None)
            if dll and exe and Path(exe).name.lower() != wrinject.EXE_NAME.lower():
                notes.append(f"Speed256x works with {wrinject.EXE_NAME} (DirectX 11.1) only; not started. "
                             "Graphics settings → DirectX 11.1 to use it.")
            elif dll and running is not None and running.is_alive():
                notes.append("Speed256x: still waiting for the game from the last Play; not started twice.")
            elif dll:
                self.speed256x_last = {"at": time.time(), "msg": "waiting for the game window", "done": False}
                self._s256_thread = wrinject.start_background(
                    dll, self.game_root, lambda m: gamelog.log(self.game.id, m),
                    lambda m: setattr(self, "speed256x_last", {"at": time.time(), "msg": m, "done": True}),
                    started_after=played_at)
                s256 = True
            else:
                notes.append("Speed256x is on but not installed: Settings → Playing → Install.")
        return {"written": len(res["on"]), "file": "workshop_wip", "saves": None, "partial": only is not None,
                "problems": problems, "notes": notes, "speed256x": s256, **out}

    def selfcheck(self):
        """What works for this game and what does not, without changing anything (GET /api/selfcheck).
        -> [{name, status: ok | warn | fail, detail}]"""
        out = []

        def add(name, status, detail):
            out.append({"name": name, "status": status, "detail": detail})

        def folder(name, p, need, why):
            if p and Path(p).is_dir():
                add(name, "ok", str(p))
            else:
                add(name, "fail" if need else "warn", f"{why}: {p}" if p else f"not set ({why})")

        g = self.game
        folder("install folder", self.game_root, g.kind in ("wrsr", "modules"),
               "needed to play" if g.kind in ("wrsr", "modules") else "only for the version and base-game comparison")
        if g.kind != "wrsr":
            folder("user folder", self.user_dir, True, "where the game reads its mod list")
        folder("Workshop folder", self.workshop_dir, False, "Workshop mods are not listed without it")
        add("mods found", "ok" if self.mods else "warn", f"{len(self.mods)} mods" if self.mods else "no mods found")
        if g.kind == "paradox" and self.user_dir:
            lf = Path(self.user_dir) / g.load_file
            add("load file", "ok" if lf.is_file() else "warn",
                str(lf) if lf.is_file() else f"{lf} is not there yet (written at the first Play)")
        try:
            n = len(self.store.data["playsets"])
            add("playsets file", "ok", f"{n} playsets in {self.store.path}")
        except Exception as e:   # pragma: no cover - a broken store would have failed at start-up
            add("playsets file", "fail", str(e))
        if g.kind == "wrsr" and self.game_root:
            from . import wrgraphics, wrinject
            cfg = wrgraphics.config_path(self.game_root)
            add("config.ini", "ok" if cfg.is_file() else "warn",
                str(cfg) if cfg.is_file() else f"{cfg} is not there yet (the game makes it at its first start)")
            exe = self._wrsr_exe()
            add("Play starts", "ok" if exe else "warn", exe or "the game program is not in the install folder: Play goes through Steam")
            if self.store.settings()["speed256x"]:
                dll = wrinject.dll_path(self.cfg)
                add("Speed256x", "ok" if dll else "fail", str(dll) if dll else "on but not installed (Settings → Playing)")
        elif g.kind == "paradox" or self.game_exe:
            exe, args = self._play_exe()
            add("Play starts", "ok", " ".join([exe, *args]) if exe else self._play_via())
            if exe and not Path(exe).is_file():
                out[-1].update(status="fail", detail=f"{exe} does not exist")
        return out

    def _wrsr_exe(self):
        """The program W&R's Play starts: the one set with --game-exe, else the one chosen in Graphics settings
        (SOVIET64.exe, DirectX 11.1, unless changed) started directly, so the game's setup menu does not show.
        None (start through Steam) only when that program is not in the game folder."""
        if self.game_exe:
            return self.game_exe
        from . import wrgraphics
        name = self.store.settings().get("wrsr_exe") or wrgraphics.DEFAULT_EXE
        for n in (name, wrgraphics.DEFAULT_EXE):
            p = Path(self.game_root) / n if self.game_root else None
            if p and p.is_file():
                return str(p)
        return None

    def wrsr_graphics(self, b):
        """W&R Graphics settings (the choices of the game's own setup menu): {action: read | save, values, exe}."""
        from . import wrgraphics
        if self.game.kind != "wrsr":
            raise ValueError("Graphics settings are only for Workers & Resources.")
        if not self.game_root:
            raise ValueError(f"The {self.game.name} install folder is not set. Open Settings → Game.")
        if b.get("action", "read") == "save":
            if "exe" in b:
                if b["exe"] not in wrgraphics.EXES:
                    raise ValueError("Pick DirectX 11.1 or 11.0.")
                self.store.update_settings(wrsr_exe=b["exe"])
            changed = wrgraphics.write(self.game_root, b.get("values") or {})
            gamelog.log(self.game.id, f"graphics settings saved to config.ini: {', '.join(changed) or 'nothing changed'}; "
                        f"Play starts {self.store.settings()['wrsr_exe']}")
        return wrgraphics.read(self.game_root, self.store.settings().get("wrsr_exe"))

    def speed256x(self, b):
        """W&R Speed256x panel: {action: status | set | install | ini}."""
        from . import wrinject
        if self.game.kind != "wrsr":
            raise ValueError("Speed256x is only for Workers & Resources.")
        act = b.get("action", "status")
        if act == "set":
            new = {}
            if "on" in b:
                if not isinstance(b["on"], bool):
                    raise ValueError("'on' must be true or false.")
                new["speed256x"] = b["on"]
            if "source" in b:
                src = str(b["source"] or "").strip().strip('"')
                if src:
                    wrinject.check_source(src)
                new["speed256x_source"] = src
            self.store.update_settings(**new)
        elif act == "install":
            res = wrinject.install(self.cfg, self.store.settings()["speed256x_source"])
            gamelog.log(self.game.id, f"Speed256x installed from {res['source']} (sha256 {res['sha256']}"
                        f"{', existing settings kept' if res['ini_kept'] else ''})")
        elif act == "ini":
            if not isinstance(b.get("values"), dict):
                raise ValueError("'values' must be an object.")
            wrinject.write_ini(wrinject.install_dir(self.cfg) / wrinject.INI_NAME, b["values"])
        elif act != "status":
            raise ValueError("Unknown Speed256x action.")
        s = self.store.settings()
        d = wrinject.install_dir(self.cfg)
        dll = wrinject.dll_path(self.cfg)
        return {"on": s["speed256x"], "source": s["speed256x_source"], 
                "folder": str(d), "installed": bool(dll), "sha256": wrinject.sha256(dll) if dll else "",
                "ini": wrinject.read_ini(d / wrinject.INI_NAME), "speeds": list(wrinject.SPEEDS),
                "last": getattr(self, "speed256x_last", None)}

    def launch(self, pid, only=None, ack_version=False):
        """Start the game. `only` = a subset of this playset's enabled mods to launch with (the playset itself
        is not changed); the reply says how many problems that subset has so the UI can warn."""
        self.flush_sync()   # a change made just before Play reaches the launcher's database first
        ps = self.store.get(pid)
        if self.game.kind == "wrsr":
            return self._launch_wrsr(pid, ps, only)
        if self.game.kind == "modules":
            return self._launch_modules(pid, ps, only)
        if not self.user_dir:
            raise ValueError(f"{self.game.name} user directory not found")
        if self.game.saves_prompt and self.game.has_saves and pid in self.store.data["playsets"] and not ps["separate_saves"]:
            self.store.update(pid, record=False, separate_saves=True)   # this game always plays with the playset's own save folder; Play only switches the link
            ps = self.store.get(pid)
        if not ack_version:
            self.check_save_version(pid)
        ids, problems = self._chosen(pid, only)
        gid = self.game.id
        gamelog.log(gid, f"PLAY: playset {ps['name']!r} ({pid}), {len(ids)} enabled mods" + (" (a chosen part of it)" if only is not None else ""), [
            f"{i}. {mid}  {self.mods[mid]['name']!r}  [{self.mods[mid]['source']}]  {self.mods[mid]['root']}" for i, mid in enumerate(ids, 1)])
        gamelog.log(gid, "before writing, the game's files say", gamelog.snapshot(self.game, self.user_dir))
        try:
            with perflog.timed(f"{gid}: write load file", mods=len(ids)):
                f = write_load_file(self.game, self.user_dir, self.mods, ids, ps["name"])
            gamelog.log(gid, f"wrote {f.name}" + (f" and {self.game.playsets_file} (playset {ps['name']!r} made the active one)" if self.game.playsets_file else ""),
                        gamelog.snapshot(self.game, self.user_dir))
            saves_note = self._switch_saves(pid, ps)
            exe, base_args = self._play_exe()
            res = launch.start(self.game, exe, [*base_args, *launch.validate_launch_args(ps["launch_args"])])
        except Exception as e:
            gamelog.log(gid, f"PLAY FAILED: {type(e).__name__}: {e}")
            raise
        gamelog.log(gid, f"started the game: {res}; saves: {saves_note or 'shared'}")
        gamelog.follow_up(self.game, self.user_dir)
        saves.record_launch(self.cfg, self.saves_location(pid)[1], self.game_version)
        return {"written": len(ids), "file": f.name, "saves": saves_note, "partial": only is not None,
                "problems": problems, **res}


def numbered_name(name, taken):
    """`name`, or "<name> (2)", "<name> (3)"... when it is taken; the base is cut so the result stays within a playset name's length."""
    if name not in taken:
        return name
    n = 2
    while True:
        suffix = f" ({n})"
        cand = name[:60 - len(suffix)].rstrip() + suffix
        if cand not in taken:
            return cand
        n += 1


def find_playset(store, wanted):
    """A playset by its id or, failing that, its name (any letter case). -> id. Raises ValueError naming the choices."""
    wanted = str(wanted or "").strip()
    if wanted in store.data["playsets"]:
        return wanted
    by_name = [k for k, ps in store.data["playsets"].items() if ps["name"].casefold() == wanted.casefold()]
    if len(by_name) == 1:
        return by_name[0]
    names = ", ".join(sorted(repr(ps["name"]) for ps in store.data["playsets"].values())) or "none"
    raise ValueError(f"No playset {wanted!r}{' (more than one has that name)' if by_name else ''}. Playsets: {names}.")


def play_playset(game_id, wanted, overrides=None, hub=None):
    """`--game <id> --play <playset>` (a playset's own shortcut): write what the game needs and start it, without
    opening the app's window. -> what launch() answered. Raises ValueError / SaveVersionWarning with a readable message."""
    hub = hub or Hub(overrides=overrides)
    app = hub.app(game_id)
    pid = find_playset(app.store, wanted)
    with hub.lock:
        res = app.launch(pid)
        app.store.data["active"] = pid   # the app opens on the playset that was played last
        app.store.save()
    hub.settings.update(last_game=game_id)
    return {**res, "playset": app.store.get(pid)["name"]}


def module_list_argument(module_ids):
    """The argument that tells a Bannerlord-style game which modules to load, in order."""
    return "_MODULES_*" + "*".join(module_ids) + "*_MODULES_"


class SaveVersionWarning(Exception):
    """Saves were made with a different game release than the one about to start. Needs the user's OK."""

    def __init__(self, saved, current, source):
        self.info = {"code": "save_version", "saved_on": saved, "game_version": current, "source": source}
        newer = tuple(map(int, saved.split("."))) > tuple(map(int, current.split(".")))
        self.message = (f"Your saves were made on game version {saved} but {('an older ' if newer else 'a newer ')}"
                        f"version ({current}) is about to start. Saves from {'newer' if newer else 'older'} versions can fail "
                        "to load or be damaged. Back them up, or launch anyway.")
        super().__init__(self.message)


class Hub:
    """All games plus app-wide state (settings, update check). Games are created on first use."""

    def __init__(self, overrides=None, settings=None, gamelist=None, factory=None, custom=None, prewarm=False):
        # Games the user added (beta) are only read for a normal start; a Hub built around given games has none unless asked
        self.custom = custom or (customgames.CustomGames.default() if gamelist is None else customgames.CustomGames())
        self.games = {g.id: g for g in (gamelist or gamesmod.GAMES.values())}
        self.games.update({g.id: g for g in self.custom.games()})
        self.overrides = overrides or {}  # {game id: GameApp kwargs from the command line}
        self.prewarm = prewarm            # work out every playset's conflicts in the background (the real app; not tests)
        self.settings = settings or GlobalSettings()
        self.apps = {}
        self.factory = factory or (lambda g, **kw: GameApp(g, **kw))
        self.lock = threading.RLock()  # one request at a time touches state; uploads/network stream outside it
        self.full_rescan_lock = threading.Lock()   # one Rescan (every game, every drive) at a time
        self._cache_lock = threading.Lock()
        self._update_cache = None
        self.update_pending = False
        self.rescan_progress = None   # while Rescan runs: {step, of, text} for the page's bar
        self.client_errors = 0
        self.updater = selfupdate.Updater()
        self.ready = True      # False while the start-up pass runs (a copy that was just updated is not yet the one to switch to)
        self.last_ping = None  # when a page last said it is open (only used for a window this process cannot watch)
        self.updater_forced = False  # tests
        self.update_fetch = None  # tests inject a fake GitHub here
        self._installs = None          # {game id: on this PC?} once scan_installs ran; None = not known (every game opens)
        self._installs_done = threading.Event()
        self._installs_started = False  # tests and embedded hubs never scan unless asked
        self.sync_delay = 0.0           # seconds a playset change waits before the game's files are written (main(): 0.4)

    # ---- which games are on this PC (start-up scan; a game that is not shows "you don't own this game") ----
    def _has_install(self, g):
        """Found on a Steam library, a folder set for it (Settings or --game-dir) is still an install of it, or the game's
        program or user folder set for it (--game-exe, --user-dir) is there. Games the user added count as there. When unsure the answer is True: a game is never hidden because a check failed."""
        if g.custom:
            return True
        try:
            ov = self.overrides.get(g.id) or {}
            exe = ov.get("game_exe") or (g.id in self.apps and self.apps[g.id].game_exe)
            if exe and Path(exe).is_file():   # the user pointed the app at the game's program (--game-exe)
                return True
            if ov.get("user_dir") and Path(ov["user_dir"]).is_dir():   # or at its user folder (--user-dir): set up by hand
                return True
            gd = (self.overrides.get(g.id) or {}).get("game_dir")
            if not gd and g.id in self.apps:
                gd = self.apps[g.id].game_root
            if not gd:
                f = Path(config_dir()) / g.id / "playsets.json"   # the game's saved settings, read without opening the game
                if f.is_file():
                    gd = ((json.loads(f.read_text(encoding="utf-8-sig")) or {}).get("settings") or {}).get("game_dir")
            if gd and detect.find_install_root(gd, g):
                return True
            return bool(detect.detect_all(g))
        except Exception as e:
            errorlog.write_exception("install scan", e, g.id)
            return True

    def scan_installs(self):
        """Look for every game on this PC (start-up, and again at the end of a full Rescan). -> {game id: bool}"""
        t0 = time.time()
        found = {gid: self._has_install(g) for gid, g in list(self.games.items())}
        self._installs = found
        self._installs_done.set()
        perflog.log(f"install scan: {sum(found.values())} of {len(found)} games on this PC ({time.time() - t0:.2f} s): "
                    + ", ".join(f"{gid} {'yes' if v else 'no'}" for gid, v in found.items()))
        return dict(found)

    def start_install_scan(self):
        self._installs_started = True
        threading.Thread(target=self.scan_installs, daemon=True, name="install-scan").start()

    def installs(self, wait=3.0):
        """{game id: bool}, waiting a moment for the start-up scan; {} while it is still running (every game opens)."""
        if self._installs is None and wait:
            self._installs_done.wait(wait)
        return dict(self._installs or {})

    def enable_prewarm(self):
        """From now on a game that changed is worked out again in the background (the start-up pass is over)."""
        self.prewarm = True
        for a in self.apps.values():
            a.prewarm_lock = self.lock

    @classmethod
    def single(cls, app, **kw):
        """A hub around one ready-made GameApp (tests, embedding)."""
        h = cls(gamelist=[app.game], **kw)
        h.apps[app.game.id] = app
        return h

    def app(self, game_id):
        if game_id not in self.games:
            raise KeyError(game_id)
        with self.lock:
            if game_id not in self.apps:
                self.apps[game_id] = self.factory(self.games[game_id], fetch_logos=self.settings.get()["fetch_logos"] and os.environ.get("MODMANAGER_FETCH_LOGOS") != "0",
                                                  auto_import_launcher=self.settings.get()["auto_import_launcher"] and os.environ.get("MODMANAGER_AUTO_IMPORT") != "0",
                                                  **self.overrides.get(game_id, {}))
                self.apps[game_id].state_lock = self.lock
                if self.prewarm:
                    self.apps[game_id].prewarm_lock = self.lock
                    self.apps[game_id].start_prewarm()
            return self.apps[game_id]

    def index(self):
        s = self.settings.get()
        return {"log_file": str(errorlog.log_path()), "can_self_update": selfupdate.can_self_update() or self.updater_forced, "games": [g.public() for g in self.games.values()], "last_game": s["last_game"],
                "installed": self.installs(wait=3.0 if self._installs_started else 0),
                "custom_games": self.custom.defs, "game_templates": customgames.TEMPLATES,
                "version": __version__, "build": BUILD, "mode": os.environ.get("MODMANAGER_MODE", ""), "ready": self.ready, "settings": s, "update": self._update_cache[1] if self._update_cache else None,
                "update_pending": self.update_pending, "shortcut": self.shortcut_info(), "launcher": self.launcher_info()}

    def selfcheck(self):
        """GET /api/selfcheck: one report of what works, changing nothing. Games not opened yet are not opened (that
        reads every mod folder); for them only "on this PC" from the install scan is given."""
        import sys
        checks = []
        cfg = config_dir()
        try:
            cfg.mkdir(parents=True, exist_ok=True)
            probe = cfg / ".selfcheck-probe"
            probe.write_text("x", encoding="utf-8")
            probe.unlink()
            checks.append({"name": "app data folder", "status": "ok", "detail": str(cfg)})
        except OSError as e:
            checks.append({"name": "app data folder", "status": "fail", "detail": f"{cfg} is not writable: {e}"})
        checks.append({"name": "Python", "status": "ok" if sys.version_info >= (3, 8) else "fail", "detail": sys.version.split()[0]})
        inst = dict(self._installs or {})
        games = []
        for gid, g in list(self.games.items()):
            row = {"id": gid, "name": g.name, "on_this_pc": inst.get(gid), "opened": gid in self.apps}
            if gid in self.apps:
                try:
                    row["checks"] = self.apps[gid].selfcheck()
                except Exception as e:
                    row["checks"] = [{"name": "self-check", "status": "fail", "detail": f"{type(e).__name__}: {e}"}]
            games.append(row)
        every = checks + [c for r in games for c in r.get("checks", [])]
        count = {k: sum(1 for c in every if c["status"] == k) for k in ("ok", "warn", "fail")}
        return {"version": __version__, "build": BUILD, "status": "fail" if count["fail"] else "warn" if count["warn"] else "ok",
                "count": count, "checks": checks, "games": games, "errors_logged": self.client_errors,
                "errors_log": str(errorlog.log_path())}

    def shortcut_info(self):
        return {"supported": shortcut.supported(), "exists": shortcut.supported() and shortcut.exists(), "path": str(shortcut.path()),
                "steam": steamshortcut.status() if shortcut.supported() else {"available": False, "added": False}}

    def launcher_info(self):
        py = selfupdate.pyz_path()
        return {"supported": launcher.supported(), "can_install": bool(py), "installed": launcher.installed(),
                "here": launcher.running_installed(py), "folder": str(launcher.app_dir()), "bat": str(launcher.bat_path())}

    def install_launcher(self):
        """Settings > Install on this PC: copy the running app file and write the .bat. Turns on install-on-start."""
        if not launcher.supported():
            raise ValueError("The start file is for Windows.")
        launcher.install(selfupdate.pyz_path())
        self.settings.update(update_first=True)
        return {**self.launcher_info(), "settings": self.settings.get()}

    def desktop_shortcut(self, make):
        """The start-up question's answer (or the Settings button): make the shortcut or not; either way it is not asked again."""
        if make:
            shortcut.create(config_dir())
        self.settings.update(shortcut_asked=True)
        return self.shortcut_info()

    def save_custom_game(self, b):
        """Add a game, or replace the one named by b['id'] (beta). -> the page's game list."""
        gid = b.get("id") or None
        if gid is not None and (not isinstance(gid, str) or gid not in self.custom.defs):
            raise ValueError("That game was not added by you, so it cannot be changed.")
        with self.lock:
            gid, game = self.custom.save(b.get("game"), gid, taken=self.games)
            self.games[gid] = game
            self.apps.pop(gid, None)   # rebuilt from the new definition on first use
        return {"id": gid, **self.index()}

    def remove_custom_game(self, gid, erase_data=False):
        """Forget an added game. Its playsets and settings stay in the app folder (and come back if a game with the same
        id is added again) unless erase_data is true. The game's own files are never touched."""
        if not isinstance(gid, str) or gid not in self.custom.defs:
            raise ValueError("That game was not added by you, so it cannot be removed.")
        with self.lock:
            self.custom.remove(gid)
            self.games.pop(gid, None)
            self.apps.pop(gid, None)
            if erase_data:
                shutil.rmtree(config_dir() / gid, ignore_errors=True)
        return self.index()

    def erase_all(self, confirm):
        """Experimental: delete everything this app saved (playsets, library, settings, backups, logos, presets of every
        game) so the next start is a fresh one. Only the app's own folders are removed; the games' folders, mods, saves
        and load files are never touched, and neither is the error log. -> {"erased": [names], "failed": [names]}"""
        if confirm != "ERASE":
            raise ValueError("Type ERASE to confirm.")
        base = config_dir()
        targets = [base / g for g in self.games] + [self.settings.path, base / "parse-cache.json.gz"]
        erased, failed = [], []
        with self.lock:
            self._retire_apps()  # GameApps are rebuilt (and rescan) on first use
            self.settings.data = {}
            for gid in list(self.custom.defs):
                self.games.pop(gid, None)
            self.custom.clear()
            for t in targets:
                try:
                    if t.is_symlink() or t.is_file():
                        t.unlink()
                    elif t.is_dir():
                        shutil.rmtree(t)
                    else:
                        continue
                    erased.append(t.name)
                except OSError as e:
                    failed.append(f"{t.name} ({e.strerror or e})")
        return {"erased": erased, "failed": failed}

    def playset_shortcut(self, app, pid, run=None):
        """A desktop shortcut that starts the game with this playset straight away (`--game <id> --play <playset id>`),
        without opening the app. Windows only; elsewhere the answer gives the command line to use instead."""
        ps = app.store.get(pid)
        if ps.get("virtual"):
            raise ValueError("Make a playset of your own first; the built-in 'No mods' playset has no shortcut.")
        if app.game.custom:
            raise ValueError("Playset shortcuts are not made for games you added yourself (yet).")
        extra = shortcut.play_args(app.game.id, pid)
        if not shortcut.supported():
            return {"made": False, "command": shortcut.command(config_dir(), extra)}
        lnk = shortcut.create(config_dir(), run=run, extra=extra, name=shortcut.playset_name(app.game.name, ps["name"]),
                              description=f"Start {app.game.name} with the playset {ps['name']} (Ronin Mod Manager)")
        gamelog.log(app.game.id, f"made a desktop shortcut for playset {ps['name']!r}: {lnk}")
        return {"made": True, "path": str(lnk)}

    def _retire_apps(self):
        """Forget every GameApp after its files were replaced (Restore) or deleted (Erase). A request still running on one
        (a window-focus rescan that read the mods outside the lock, say) finishes on it, but it can no longer write its
        old playsets or library over the new files."""
        for a in self.apps.values():
            for part in (getattr(a, "store", None), getattr(a, "library", None), getattr(a, "groups", None)):
                if part is not None:
                    part.retired = True
        self.apps.clear()

    def make_backup(self):
        """Settings > App: one .zip of this app's data (backup.py). -> (bytes, file name)"""
        with self.lock:
            data, _ = backup.make(config_dir())
        return data, backup.filename()

    def restore_backup(self, data):
        """Put a backup's data in place (a copy of the current data is saved first), then start every game afresh from
        it, as after Erase all data: playsets, settings and added games are read again on first use."""
        with self.lock:
            res = backup.restore(config_dir(), data)
            self._retire_apps()
            self.settings = GlobalSettings(self.settings.path)
            if self.custom.path is not None:
                for gid in list(self.custom.defs):
                    self.games.pop(gid, None)
                self.custom = customgames.CustomGames(self.custom.path)
                self.games.update({g.id: g for g in self.custom.games()})
        return {**res, "games": [g.public() for g in self.games.values()]}

    def check_update(self, force=False):
        """One GitHub request per 10 minutes at most. Network I/O happens outside the request lock."""
        import time
        with self._cache_lock:
            if not force and self._update_cache and time.time() - self._update_cache[0] < 600:
                return self._update_cache[1]
        with perflog.timed("check GitHub for a new version"):
            res = update.check_for_update(update.stable_current(), self.update_fetch)
            if BUILD and res["status"] != "update":   # a nightly build follows the nightly builds, unless an official release with a higher version number exists: that is always offered, as "Version X"
                nightly = update.check_nightly(BUILD, self.update_fetch)
                if nightly["status"] in ("update", "current"):
                    res = nightly
        if res["status"] in ("update", "current", "no_releases"):
            with self._cache_lock:
                self._update_cache = (time.time(), res)
        return res

    def client_error(self, b):
        """The web page reports a script error or a failed request; it goes into the same log file."""
        if self.client_errors >= 200:  # a broken page must not be able to fill the disk
            return {"logged": False}
        self.client_errors += 1
        f = lambda k, n: str(b.get(k, ""))[:n] if isinstance(b, dict) else ""
        path = errorlog.write("page", f("message", 1000), f("stack", 8000), f"{f('game', 20)} {f('where', 200)}".strip())
        return {"logged": bool(path), "log_file": path}

    def check_on_launch(self):
        """If (and only if) the user turned the setting on, check in the background; returns the thread."""
        if not self.settings.get()["auto_update_check"]:
            return None
        self.update_pending = True

        def run():
            try:
                self.check_update()
            finally:
                self.update_pending = False
        t = threading.Thread(target=run, daemon=True)
        t.start()
        return t


def make_handler(hub):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json", headers=()):
            app, self._sync_app = getattr(self, "_sync_app", None), None
            hist, self._hist_app = getattr(self, "_hist_app", None), None
            if hist is not None and code < 400 and isinstance(body, dict):   # a changed playset says whether Undo/Redo can be used
                if "mods" in body and body.get("id") in hist.store.data["playsets"]:
                    body = hist.store.with_history(body)
                elif isinstance(body.get("playset"), dict):
                    body = {**body, "playset": hist.store.with_history(body["playset"])}
            if app is not None and code < 400:
                app.request_sync(hub.sync_delay)   # real app: just after the answer (one write for a burst of clicks); tests: before it
            self._status = code
            try:
                self._send_now(code, body, ctype, headers)
            except (ConnectionError, TimeoutError):  # the window or tab went away mid-answer: nothing to report
                self.close_connection = True

        def _send_now(self, code, body, ctype, headers):
            b = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            if not any(k.lower() == "cache-control" for k, _ in headers):
                self.send_header("Cache-Control", "no-store")
            for k, v in headers:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(b)

        def _length(self, limit):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise ValueError("Bad Content-Length.")
            if n < 0 or n > limit:
                raise TooLarge("Request too large.")
            return n

        def _body(self):
            b = json.loads(self.rfile.read(self._length(MAX_JSON)) or b"{}")
            if not isinstance(b, dict):
                raise ValueError("Expected a JSON object.")
            return b

        def _drain(self):
            """Read (and drop) a small request body before answering without using it. Closing a connection that still
            has unread data makes Windows reset it, and the client then sees an abort instead of the answer."""
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if 0 < n <= MAX_JSON:
                    self.rfile.read(n)
            except (ValueError, OSError):
                pass

        def _host_ok(self):
            # guards against DNS rebinding: only answer for our own loopback host name
            return self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

        def _cross_site(self):
            """True for an /api/ request that another website made (an <img>, a link, a form or a script on any page the
            user has open). Edge and Chrome say so in Sec-Fetch-Site; such a request must not even start work: a GET like
            /api/<game>/inspect?path=\\\\host\\share would make Windows try to log in to that host."""
            return self.path.startswith("/api/") and self.headers.get("Sec-Fetch-Site", "").lower() in ("cross-site", "same-site")

        def _route(self):
            """-> (parts, GameApp or None). Raises KeyError for an unknown game."""
            parts = self.path.split("?")[0].strip("/").split("/")
            if len(parts) >= 2 and parts[0] == "api" and parts[1] in hub.games:
                return ["api"] + parts[2:], hub.app(parts[1])
            return parts, None

        QUIET = ("/api/self-update", "/api/downloads")  # polled every second: log only when slow

        def _timed(self, method, run):
            path = self.path.split("?")[0]
            self._status = 0
            quiet = path.startswith(self.QUIET) or path.endswith("/rnw/job") or path.endswith("/github/job") or not path.startswith("/api/")
            if quiet and not path.startswith("/api/"):
                return run()  # the page itself and its files: not worth a line
            with perflog.timed(f"{method} {path}", quiet=quiet) as t:
                try:
                    return run()
                finally:
                    t.note(status=self._status)

        def do_GET(self):
            if hub.last_ping is not None:   # any request from a page shows it is open
                hub.last_ping = time.monotonic()
            self._timed("GET", self._do_get)

        def do_POST(self):
            self._timed("POST", self._do_post)

        def _do_get(self):
            if self._cross_site():
                return self._send(403, {"error": "cross-site request"})
            p = self.path.split("?")[0].strip("/").split("/")
            if len(p) == 5 and p[0] == "api" and p[2] == "rnw" and p[3] == "map" and p[1] == "eu5":
                return self._rnw_map(p[4])
            if len(p) >= 4 and p[0] == "api" and p[2] in ("conflicts", "tree", "crash", "rnw") and p[1] in hub.games:
                return self._heavy_get(p)
            if p == ["api", "ping"]:   # "this page is still open": no lock, no work
                if not self._host_ok():
                    return self._send(403, {"error": "bad host"})
                hub.last_ping = time.monotonic()
                return self._send(200, {})
            if len(p) == 3 and p[0] == "api" and p[1] in hub.games and p[2] == "logo":
                return self._logo(p[1])
            if len(p) == 4 and p[0] == "api" and p[1] in hub.games and p[2] == "thumb":
                return self._thumb(p[1], p[3])
            if p in (["api", "games"], ["api", "installs"]):   # app-wide reads: never wait behind a game's start-up work
                return self._get()
            with hub.lock:
                self._get()

        def _logo(self, game_id):
            """The game's logo. Answered without creating the game (that reads every mod folder), from the PC's own files;
            only when none is there is the game created and, if it is fetching the logo from Steam, waited for. The browser
            keeps it (revalidated by ETag, so a new logo.png shows at once and an unchanged one costs nothing)."""
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            try:
                app = hub.apps.get(game_id)
                logo = app.logo if app else None
                if not logo:
                    logo = find_logo(hub.games[game_id], hub.overrides.get(game_id, {}).get("logo"))
                if not logo:
                    app = hub.app(game_id)
                    deadline = time.time() + 8
                    while not app.logo and app.logo_pending and time.time() < deadline:
                        time.sleep(0.1)
                    logo = app.logo
                if not logo:
                    return self._send(404, {"error": "no logo"})
                st = logo.stat()
                tag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
                head = [("ETag", tag), ("Cache-Control", "no-cache")]
                if self.headers.get("If-None-Match") == tag:
                    return self._send(304, b"", LOGO_TYPES[logo.suffix.lower()], head)
                return self._send(200, logo.read_bytes(), LOGO_TYPES[logo.suffix.lower()], head)
            except OSError:
                return self._send(404, {"error": "no logo"})
            except Exception as e:
                errorlog.write_exception("server", e, self.path.split("?")[0])
                return self._send(500, {"error": f"{type(e).__name__}: {e}", "log_file": str(errorlog.log_path())})

        def _thumb(self, game_id, mod_id):
            """A mod's own picture (thumbnail.png and the like), read from its folder only. Answered without the lock: it
            only looks the mod up. 204 (nothing) when the mod has none; the page then draws a coloured tile instead."""
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            try:
                app = hub.apps.get(game_id)
                m = app.mods.get(urllib.parse.unquote(mod_id)) if app else None
                pic = thumbs.find(m["root"]) if m and m.get("exists") else None
                if not pic:
                    return self._send(204, b"", "image/png", [("Cache-Control", "max-age=60")])   # not 404: the browser logs those as errors, one per mod
                st = pic.stat()
                tag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
                head = [("ETag", tag), ("Cache-Control", "max-age=300")]   # a mod's picture rarely changes; 800 mods must not ask again on every redraw
                if self.headers.get("If-None-Match") == tag:
                    return self._send(304, b"", thumbs.TYPES[pic.suffix.lower()], head)
                return self._send(200, pic.read_bytes(), thumbs.TYPES[pic.suffix.lower()], head)
            except OSError:
                return self._send(204, b"", "image/png")

        def _rnw_map(self, name):
            """The picture (`<key>.png`) or the data (`<key>`) of an imported .rnworld map. Read from the app's own data folder; no lock."""
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            try:
                with hub.lock:
                    maps = hub.app("eu5").rnw_manager().maps
                key, png = (name[:-4], True) if name.endswith(".png") else (name, False)
                if png:
                    return self._send(200, maps.png(key), "image/png", [("Cache-Control", "max-age=300")])
                return self._send(200, maps.atlas(key))
            except ValueError as e:
                return self._send(404, {"error": str(e)})
            except Exception as e:
                errorlog.write_exception("server", e, self.path.split("?")[0])
                return self._send(500, {"error": f"{type(e).__name__}: {e}", "log_file": str(errorlog.log_path())})

        def _heavy_get(self, p):
            """Slow read-only views: snapshot under the lock, compute outside it."""
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            try:
                with hub.lock:
                    app = hub.app(p[1])
                    if p[2] == "conflicts":
                        job = app.conflicts_job(p[3])
                    elif p[2] == "crash":
                        job = app.crash_job(p[3])
                    elif p[2] == "rnw":
                        mgr = app.rnw_manager()
                        if p[3] == "job":   # polled every second or two while a world is being made
                            return self._send(200, {"job": mgr.jobs.status()})
                        job = mgr.list_job(use_cli=p[3] != "files")   # "files": read the mod folder only, start no program
                    elif len(p) == 4:
                        job = app.tree_job(p[3])
                    else:
                        job = app.tree_job(p[3], urllib.parse.unquote(p[4]))
                return self._send(200, job())
            except KeyError:
                return self._send(404, {"error": "no such playset"})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                errorlog.write_exception("server", e, self.path.split("?")[0])
                return self._send(500, {"error": f"{type(e).__name__}: {e}", "log_file": str(errorlog.log_path())})

        def _do_post(self):
            if self._cross_site():
                self._drain()
                return self._send(403, {"error": "cross-site request"})
            parts = self.path.strip("/").split("/")
            if parts[-1] in ("install", "update-check", "downloads", "import-collection", "mod-updates", "game-versions", "self-update", "full-rescan", "smartsort",
                             "restore-backup", "pick-saves-folder"):
                return self._post()  # slow network/disk work must not hold the lock
            if len(parts) == 3 and parts[0] == "api" and parts[1] in hub.games and parts[2] == "rescan":
                return self._rescan(parts[1])
            if len(parts) == 4 and parts[0] == "api" and parts[2] == "github" and parts[3] in ("lookup", "add", "update"):
                return self._post()   # these ask GitHub (or run git status) first: not under the lock; the job they start takes the lock when it finishes
            if len(parts) == 4 and parts[0] == "api" and parts[2] == "rnw" and parts[3] in ("new", "remove", "pick"):
                return self._post()   # these first run one of the generator's commands (or wait for the folder window): not under the lock
            with hub.lock:
                self._post()

        def _get(self):
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            try:
                parts, app = self._route()
                if parts == ["api", "games"]:
                    return self._send(200, hub.index())
                if parts == ["api", "selfcheck"]:
                    return self._send(200, hub.selfcheck())
                if parts == ["api", "installs"]:   # "Look again" on the not-on-this-PC page
                    return self._send(200, hub.scan_installs())
                if parts == ["api", "rescan-progress"]:
                    return self._send(200, dict(hub.rescan_progress or {"step": 0, "of": 0, "text": ""}))
                if parts == ["api", "self-update"]:
                    return self._send(200, hub.updater.status())
                if parts == ["api", "backup"]:
                    data, name = hub.make_backup()
                    return self._send(200, data, "application/zip", [("Content-Disposition", f'attachment; filename="{name}"')])
                if parts == ["api", "nightly"]:
                    return self._send(200, update.check_nightly(BUILD, hub.update_fetch))
                if app is not None:
                    if parts == ["api", "state"]:
                        return self._send(200, app.state())
                    if parts[:2] == ["api", "analyse"] and len(parts) == 3:
                        fast = "fast=1" in self.path.partition("?")[2].split("&")
                        return self._send(200, app.analyse(parts[2], conflicts=not fast))
                    if parts[:2] == ["api", "tree"] and len(parts) == 3:
                        return self._send(200, app.result_tree(parts[2]))
                    if parts[:2] == ["api", "tree"] and len(parts) == 4:
                        return self._send(200, app.mod_tree(parts[2], urllib.parse.unquote(parts[3])))
                    if parts[:2] == ["api", "compare"] and len(parts) == 4:
                        return self._send(200, app.compare(parts[2], parts[3]))
                    if parts[:2] == ["api", "playsets"] and len(parts) == 4 and parts[3] == "share":
                        doc = app.store.share(parts[2], app.mods, app.game.id)
                        return self._send(200, doc)
                    if parts[:2] == ["api", "playsets"] and len(parts) == 4 and parts[3] == "share-text":
                        doc = app.store.share(parts[2], app.mods, app.game.id)
                        return self._send(200, {"name": doc["name"], "text": shared_to_text(doc)})
                    if parts == ["api", "github", "job"]:
                        return self._send(200, {"job": app.github.status()})
                    if parts == ["api", "launcher"]:
                        return self._send(200, app.launcher_info())
                    if parts == ["api", "diagnose"]:
                        return self._send(200, app.diagnose())
                    if parts == ["api", "presets"]:
                        return self._send(200, app.list_presets())
                    if parts == ["api", "downloads"]:
                        return self._send(200, app.downloads.status())
                    if parts == ["api", "detect"]:
                        return self._send(200, {"installs": detect.detect_all(app.game, app.extra_libraries)})
                    if parts == ["api", "inspect"]:
                        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("path", [""])[0]
                        root = detect.find_install_root(q, app.game)
                        return self._send(200, {"install": detect.describe(root, app.game) if root else None})
                    if parts == ["api", "logo"]:
                        if not app.logo:
                            return self._send(404, {"error": "no logo"})
                        return self._send(200, app.logo.read_bytes(), LOGO_TYPES[app.logo.suffix.lower()])
            except KeyError:
                return self._send(404, {"error": "no such playset"})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:  # never drop the connection: tell the page and keep a log entry
                where = self.path.split("?")[0]
                errorlog.write_exception("server", e, where)
                return self._send(500, {"error": f"{type(e).__name__}: {e}", "log_file": str(errorlog.log_path())})
            name = "index.html" if parts == [""] else parts[0] if len(parts) == 1 else None
            if name in STATIC_TYPES:  # fixed allow-list, never a path from the request
                return self._send(200, (STATIC / name).read_bytes(), STATIC_TYPES[name])
            self._send(404, {"error": "not found"})

        def _rescan(self, game_id):
            """Read the mod folders without holding the lock (seconds on a big list), then adopt the result under it.
            {"light": true} (window focus) keeps everything worked out so far when no mod changed."""
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            if not self._host_ok() or (origin and origin.split("//", 1)[-1] != host):
                self._drain()
                return self._send(403, {"error": "bad origin"})
            try:
                light = self._body().get("light") is True
                with hub.lock:
                    app = hub.app(game_id)
                mods = app.read_mods()
                with hub.lock:
                    app.apply_mods(mods, light)
                    found = None if light else app.look_for_steamcmd()   # only a Rescan the user pressed, not window focus
                    return self._send(200, {**app.state(), "steamcmd_found": found})
            except TooLarge as e:
                self.close_connection = True
                self._send(413, {"error": str(e)})
            except ValueError as e:
                self._send(400, {"error": str(e)})
            except Exception as e:
                errorlog.write_exception("server", e, f"POST {self.path.split('?')[0]}")
                self._send(500, {"error": f"{type(e).__name__}: {e}", "log_file": str(errorlog.log_path())})

        def _post(self):
            # reject cross-site requests: only same-origin requests from our own page
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            if not self._host_ok() or (origin and origin.split("//", 1)[-1] != host):
                self._drain()
                return self._send(403, {"error": "bad origin"})
            self._sync_app = self._hist_app = None
            try:
                parts, app = self._route()
                new_set = parts in (["api", "playsets"], ["api", "import"], ["api", "launcher", "import"]) or (
                    parts[:2] == ["api", "presets"] and parts[-1:] in (["apply"], ["import-collection"]))   # a playset was made or brought in
                if app is not None and len(parts) == 4 and parts[1] == "playsets":
                    self._hist_app = app
                if app is not None and app.live_sync and (new_set or (len(parts) == 4 and parts[:2] == ["api", "playsets"] and parts[3] in SYNC_ACTIONS)):
                    self._sync_app = app   # just before the answer goes out: the game's own files get the change (see GameApp.sync_game)
                if app is None:  # app-wide routes
                    if parts == ["api", "self-update"]:
                        ch = self._body().get("channel", "stable")
                        if ch not in ("stable", "nightly", "release"):
                            raise ValueError("Unknown update channel.")
                        return self._send(200, hub.updater.start(channel=ch))
                    if parts == ["api", "client-error"]:
                        return self._send(200, hub.client_error(self._body()))
                    if parts == ["api", "update-check"]:
                        return self._send(200, hub.check_update(bool(self._body().get("force"))))
                    if parts == ["api", "settings"]:
                        return self._send(200, hub.settings.update(**self._body()))
                    if parts == ["api", "custom-games"]:
                        b = self._body()
                        return self._send(200, hub.save_custom_game(b))
                    if parts == ["api", "custom-games", "remove"]:
                        b = self._body()
                        return self._send(200, hub.remove_custom_game(b.get("id"), b.get("erase_data") is True))
                    if parts == ["api", "desktop-shortcut"]:
                        return self._send(200, hub.desktop_shortcut(self._body().get("make") is True))
                    if parts == ["api", "install-launcher"]:
                        return self._send(200, hub.install_launcher())
                    if parts == ["api", "add-to-steam"]:
                        return self._send(200, {**steamshortcut.add(config_dir()), "shortcut": hub.shortcut_info()})
                    if parts == ["api", "full-rescan"]:
                        return self._send(200, full_rescan(hub, lambda t: perflog.log("rescan: " + t)))
                    if parts == ["api", "erase-all"]:
                        return self._send(200, hub.erase_all(self._body().get("confirm")))
                    if parts == ["api", "restore-backup"]:   # the raw .zip is the body (read here, outside the lock)
                        n = self._length(backup.MAX_TOTAL)
                        data = self.rfile.read(n)
                        if len(data) != n:
                            raise ValueError("The backup file was cut off.")
                        return self._send(200, hub.restore_backup(data))
                    return self._send(404, {"error": "not found"})
                if parts == ["api", "install"]:
                    return self._send(200, self._install(app))
                b = self._body()
                if parts == ["api", "paths"]:
                    app.configure(b)
                    return self._send(200, app.state())
                if parts == ["api", "speed256x"]:
                    return self._send(200, app.speed256x(b))
                if parts == ["api", "wrsr-graphics"]:
                    return self._send(200, app.wrsr_graphics(b))
                if len(parts) == 3 and parts[:2] == ["api", "rnw"]:
                    return self._send(200, self._rnw(app, parts[2], b))
                if parts == ["api", "fav-mod"]:
                    if not isinstance(b.get("on"), bool):
                        raise ValueError("'on' must be true or false.")
                    return self._send(200, {"fav_mods": app.store.set_favorite_mod(b.get("id", ""), b["on"])})
                if parts == ["api", "ui"]:
                    app.store.update_settings(**{k: b[k] for k in ("ui_scheme", "ui_text", "ui_img") if k in b})
                    return self._send(200, app.state())
                if parts == ["api", "skip-setup"]:
                    app.store.update_settings(setup_done=True)
                    app.auto_import()
                    return self._send(200, app.state())
                if parts == ["api", "rescan"]:
                    app.rescan()
                    return self._send(200, app.state())
                if parts == ["api", "playsets"]:
                    extra = {"separate_saves": b["separate_saves"]} if isinstance(b.get("separate_saves"), bool) else {}
                    if b.get("saves_folder"):
                        app.check_saves_folder(str(b["saves_folder"]).strip().strip('"').strip())
                        extra.update(separate_saves=True, saves_folder=b["saves_folder"])
                    pid = app.store.create(b.get("name") or "New playset", app.starting_mods(b.get("mods")), **extra)
                    return self._send(200, {"id": pid})
                if parts == ["api", "import"]:
                    return self._send(200, app.import_playset(b))
                if parts == ["api", "launcher", "import"]:
                    ids = b.get("ids")
                    if ids is not None and not (isinstance(ids, list) and all(isinstance(x, str) for x in ids)):
                        raise ValueError("'ids' must be a list of launcher playset ids.")
                    return self._send(200, app.launcher_import(ids))
                if parts[:2] == ["api", "presets"] and len(parts) == 4 and parts[3] == "apply":
                    return self._send(200, app.apply_preset(parts[2]))
                if parts == ["api", "presets", "import-collection"]:
                    return self._send(200, app.import_collection(str(b.get("url", "")), getattr(self.server, "collection_post", None)))
                if parts == ["api", "pick-saves-folder"]:   # the system's folder window; waits for the user (no lock)
                    return self._send(200, (getattr(self.server, "pick_folder", None) or pickfolder.pick_folder)(
                        str(b.get("title") or "Choose the folder for this playset's saves")[:100], str(b.get("start") or "")))
                if parts == ["api", "game-versions"]:   # asks Steam: only when the user turns the Library's filter on
                    return self._send(200, app.game_versions(getattr(self.server, "news_get", None)))
                if parts == ["api", "mod-updates"]:
                    auto = b.get("auto") is True
                    if auto and not hub.settings.get()["mod_update_alerts"]:
                        return self._send(200, {"skipped": True, "items": []})   # the setting is off: no network
                    return self._send(200, app.mod_updates(getattr(self.server, "collection_post", None), auto=auto))
                if parts[:2] == ["api", "playset-groups"] and len(parts) == 3:
                    try:
                        return self._send(200, app.group_action(parts[2], b))
                    except KeyError:
                        return self._send(404, {"error": "unknown group action"})
                if parts[:2] == ["api", "github"] and len(parts) == 3:
                    act = parts[2]
                    if act in ("lookup", "add", "update", "undo", "forget", "skip", "unskip"):
                        return self._send(200, getattr(app, "github_" + act)(b))
                    if act == "cancel":
                        return self._send(200, {"job": app.github.cancel()})
                if parts == ["api", "downloads"]:
                    return self._send(200, app.download(b.get("ids"), str(b.get("method", "steam"))))
                if parts == ["api", "downloads", "retry"]:
                    return self._send(200, app.downloads.retry_now(str(b.get("id", ""))))
                if len(parts) == 4 and parts[:2] == ["api", "mods"] and parts[3] == "uninstall":
                    return self._send(200, app.uninstall(urllib.parse.unquote(parts[2])))
                if len(parts) == 4 and parts[:2] == ["api", "playsets"]:
                    pid, act = parts[2], parts[3]
                    if act == "update":
                        return self._send(200, app.update(pid, b))
                    if act == "merge":
                        return self._send(200, {"id": app.store.merge(pid, str(b.get("with", "")), str(b.get("name") or "Merged"))})
                    if act == "duplicate":
                        return self._send(200, {"id": app.store.duplicate(pid, b.get("name") or "Copy")})
                    if act == "delete":
                        app.store.delete(pid)
                        return self._send(200, {})
                    if act == "shortcut":
                        return self._send(200, hub.playset_shortcut(app, pid))
                    if act in ("undo", "redo"):
                        return self._send(200, app.store.step(pid, act))
                    if act == "restore":   # pid is a deleted playset's id (state.trash)
                        return self._send(200, {"id": app.store.restore(pid)})
                    if act == "activate":
                        app.store.get(pid)
                        app.store.data["active"] = pid
                        app.store.save()
                        return self._send(200, {})
                    if act == "autosort":
                        ps = app.store.get(pid)
                        new = order.sort_playset(app.mods, ps["mods"], ps["disabled"], app.game_version)
                        return self._send(200, app.store.update(pid, mods=new))
                    if act == "winner":   # {pairs: [[winner, loser], ...], forget: bool}
                        return self._send(200, app.choose_winners(pid, b.get("pairs"), b.get("forget") is True))
                    if act == "smartsort":   # reads the mods' files: not under the lock, like a conflict scan
                        with hub.lock:
                            job = app.smart_sort_job(pid)
                        res = job()
                        with hub.lock:
                            return self._send(200, app.smart_sort_apply(pid, res))
                    if act == "swap-mod":   # {from, to}: the GitHub copy takes the other copy's place in this playset
                        return self._send(200, app.swap_mod(pid, str(b.get("from", "")), str(b.get("to", ""))))
                    if act == "enable":
                        return self._send(200, app.enable(pid, str(b.get("id"))))
                    if act in ("enable_all", "disable_all", "prune"):
                        return self._send(200, app.bulk(pid, act))
                    if act == "saves-home":
                        return self._send(200, app.saves_home(pid))
                    if act == "saves-sources":
                        return self._send(200, app.saves_sources(pid))
                    if act == "saves-files":
                        return self._send(200, app.saves_files(pid, b.get("source")))
                    if act == "import-saves":
                        return self._send(200, app.import_saves(pid, b.get("source"), b.get("files"), str(b.get("on_clash", "skip"))))
                    if act == "save-preset":
                        return self._send(200, app.save_preset(pid, str(b.get("id", "")), str(b.get("name", ""))))
                    if act == "launch":
                        res = app.launch(pid, b.get("only"), b.get("ack_version") is True)
                        hub.settings.update(last_game=app.game.id)
                        return self._send(200, res)
                self._send(404, {"error": "not found"})
            except KeyError:
                self._send(404, {"error": "no such playset"})
            except SaveVersionWarning as e:
                self._send(409, {"error": e.message, **e.info})
            except TooLarge as e:
                self.close_connection = True  # the unread body is never consumed
                self._send(413, {"error": str(e)})
            except collections.RateLimited as e:   # the page shows a countdown until Steam may be asked again
                self._send(429, {"error": str(e), "retry_in": e.seconds, "rate_limit": "steam"})
            except githubmods.Dirty as e:   # the page asks, then repeats the request with discard_changes
                self._send(409, {"error": str(e), "dirty": e.files[:20], "needs_discard": True})
            except (ValueError, install.UnsafeArchive) as e:
                self._send(400, {"error": str(e)})
            except Exception as e:  # surface to UI rather than hang the request
                errorlog.write_exception("server", e, f"POST {self.path.split('?')[0]}")
                self._send(500, {"error": f"{type(e).__name__}: {e}", "log_file": str(errorlog.log_path())})

        def _rnw(self, app, act, b):
            """Random New World (beta) actions. `new` and `remove` arrive without the lock (they run a command first)."""
            m = app.rnw_manager()
            if act == "open":
                return m.open_generator()
            if act == "pick":   # the system's folder window; waits for the user
                what = b.get("what") if b.get("what") in ("generator", "file") else "map"
                return m.pick_folder(what, str(b.get("start") or ""))
            if act == "folder":
                return m.check_folder(b.get("path"))
            if act == "new":
                return m.new_world(b.get("preset"), b.get("seed"), b.get("code"), b.get("settings"))
            if act == "add":
                return m.add_world(str(b.get("id", "")))
            if act == "remove":
                return m.remove_world(str(b.get("id", "")))
            if act == "import":
                if b.get("code"):
                    return m.import_code(b.get("code"))
                return m.import_any(b.get("path"))
            if act == "cancel":
                return {"job": m.cancel()}
            if act == "use":
                return m.use(str(b.get("playset", "")), str(b.get("folder", "")), b.get("on") is not False)
            raise ValueError("Unknown Random New World action.")

        def _install(self, app):
            n = self._length(MAX_UPLOAD)
            name = os.path.basename(self.headers.get("X-Filename", "mod.zip"))
            if name.lower().endswith(rnw.RNWORLD_EXT) and n > 64 * 1024 * 1024:
                raise ValueError("That file is much larger than a Random New World map file.")
            stage = app.cfg / "staging"
            stage.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=stage, suffix=".upload")
            try:
                with os.fdopen(fd, "wb") as f:  # stream to disk, never hold the upload in memory
                    left = n
                    while left > 0:
                        chunk = self.rfile.read(min(left, 1024 * 256))
                        if not chunk:
                            raise ValueError("Upload was cut off.")
                        f.write(chunk)
                        left -= len(chunk)
                with hub.lock:
                    if name.lower().endswith(rnw.RNWORLD_EXT):   # a dropped map file is not a mod: it goes to Random New World
                        if app.game.id != "eu5":
                            raise ValueError("Random New World map files are for Europa Universalis V. Switch to that game first.")
                        return {"worlds": [app.rnw_manager().import_rnworld(tmp, name)], "rnworld": True}
                    return app.install_zip(tmp, name)
            finally:
                os.unlink(tmp)

    return H


def boot(hub, say=print, first=None, defer=False):
    """Everything slow, done once before the window opens: read the mod folders of every game that has been used, load what
    was read last time, and work out the conflicts of every playset. Only the file reads are saved between starts; the
    comparing is done again every time. The playsets are shared out over a few worker processes (bootworker) so they
    are compared side by side on separate cores; a game whose workers cannot start or fail is checked here instead, one
    playset after another as before. Progress goes to `say` (the terminal, when there is one)."""
    t0 = time.time()
    used = used_games(hub, first)
    if not used:
        return
    say("Getting ready: reading mods and checking every playset for conflicts.")
    pre = _prestart_workers()   # Python starts in them while the mod folders are read here
    early = None
    if pre:   # and they list and hash the folders the playsets used last time (see _Fingerprints)
        early = _Fingerprints(pre, bootworker.load_roots(bootworker.roots_file(hub_cache_file())))
    try:
        apps = {}
        for gid in used:
            name = hub.games[gid].name
            t = time.time()
            say(f"{name}: reading mods ...")
            app = hub.app(gid)
            say(f"{name}: {len(app.mods)} mods ({time.time() - t:.1f} s)")
            if app.mods:
                apps[gid] = app
        check_playsets(hub, apps, say, defer=defer, procs=pre, early=early)
    finally:
        if early is not None:
            early.join()   # a worker given no playset may still be answering its share of the folders
        _close_workers(pre)   # the ones the pool did not take (none, when it took them all)
    say(f"Ready ({time.time() - t0:.1f} s).")


def hub_cache_file():
    """The parse cache every game shares (GameApp.parse_cache_file), known before any game is read."""
    return config_dir() / "parse-cache.json.gz"


def _prestart_workers():
    """The start-up workers, started before anything else so their Python is loaded by the time there is work.
    -> a list the pool takes them out of ([] when workers cannot be used here)."""
    procs = []
    if not bootworker.usable():
        return procs
    for _ in range(bootworker.worker_count()):
        try:
            procs.append(bootworker.start())
        except Exception as e:
            errorlog.write_exception("boot worker", e)
            break
    return procs


def _close_workers(procs):
    """Workers that got no work: closing their input ends them; they are waited for in the background."""
    for p in procs:
        try:
            p.stdin.close()
        except OSError:
            pass
    if procs:
        def reap(left=list(procs)):
            for p in left:
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()
                for f in (p.stdout, p.stderr):
                    try:
                        f.close()
                    except OSError:
                        pass
        threading.Thread(target=reap, daemon=True, name="boot-unused-workers").start()
    procs.clear()


def used_games(hub, first=None):
    """The games start-up and the full Rescan work on: the one asked for, the last one open, and every game with a folder of
    its own in the app's data folder (it was opened before)."""
    last = hub.settings.get().get("last_game")
    return [g for g in hub.games if g == first or g == last or (config_dir() / g).is_dir()]


def full_rescan(hub, say=lambda _t: None):
    """The Rescan button: start-up's work again, for every game used, while the app keeps running. Folders that are gone
    are looked for again on every drive, the mods are read again, steamcmd is looked for, and every playset's conflicts
    are worked out again (in worker processes, like at start-up). -> {"games": [GameApp.redetect() ...], "seconds"}"""
    if not hub.full_rescan_lock.acquire(blocking=False):
        raise ValueError("A rescan is already running.")
    try:
        t0, report, apps, paused = time.time(), [], {}, {}
        gids = list(used_games(hub))
        hub.rescan_progress = {"step": 0, "of": max(1, 2 * len(gids)), "text": "Looking for folders and reading mods…"}   # the page's bar
        inner_say = say

        def say(t):
            inner_say(t)
            if ": ready (" in t:
                hub.rescan_progress["step"] = min(hub.rescan_progress["of"], hub.rescan_progress["step"] + 1)
            hub.rescan_progress["text"] = t[:200]
        for gid in gids:
            with hub.lock:
                app = hub.app(gid)
                paused[gid], app.prewarm_lock = app.prewarm_lock, None   # worked out below, side by side, not twice
                report.append(app.redetect())
            hub.rescan_progress["step"] = min(hub.rescan_progress["of"], hub.rescan_progress["step"] + 1)
            hub.rescan_progress["text"] = f"{hub.games[gid].name}: {len(app.mods)} mods read"
            if app.mods:
                apps[gid] = app
        try:
            check_playsets(hub, apps, say)
        finally:
            for gid, lock in paused.items():
                hub.apps[gid].prewarm_lock = lock
                if lock:
                    hub.apps[gid].start_prewarm()   # anything changed meanwhile; finds the rest already done
        installed = hub.scan_installs() if hub._installs_started else None   # a game installed or removed since start-up
        return {"games": report, "seconds": round(time.time() - t0, 1), **({"installed": installed} if installed is not None else {})}
    finally:
        hub.rescan_progress = None
        hub.full_rescan_lock.release()


def check_playsets(hub, apps, say, defer=False, procs=None, early=None):
    """Work out the conflicts of every playset of these games: in worker processes when they can start, else here.
    `defer`: the start-up that wants its window open as soon as the answers are in; closing the workers and saving what was
    read then go on in the background."""
    if not apps:
        return
    cache_file = next(iter(apps.values())).parse_cache_file()
    scan.load_cache(cache_file, set().union(*(a.cache_keys() for a in apps.values())))   # once: splits the old single cache file per mod
    done = _run_pool(hub, apps, say, defer=defer, procs=procs, early=early) if bootworker.usable() else set()
    for gid, app in apps.items():
        name = hub.games[gid].name
        if gid in done:
            continue
        t = time.time()
        app.warm(lambda m, name=name: say(f"{name}: {m}"), hub.lock)
        say(f"{name}: ready ({time.time() - t:.1f} s)")
    if scan.cache_dirty():
        def save():
            with perflog.timed("save parse cache", quiet=True):
                scan.save_cache(cache_file)
        if defer:
            threading.Thread(target=save, daemon=True, name="save-parse-cache").start()
        else:
            save()


AFFINITY_LOOKAHEAD = 8   # how many of the biggest waiting playsets a worker may choose from (see _run_pool)
LAST_POOL = {}   # what the last start-up pool did (seconds per phase, busy time per worker): read by the activity log and tests


def _run_pool(hub, apps, say, meanwhile=None, defer=False, procs=None, early=None):
    """Work out the playsets of these games in worker processes: one queue of playsets, the slowest first (by the seconds
    each took last start), and every worker is handed the next one as soon as it has answered, so none sits idle while
    others still have a long line. A worker that dies gives its playset back to the others. `meanwhile()` runs here while the
    workers work. `procs`: workers started earlier (see boot); the ones taken are removed from that list. `early`: the
    folder hashes those were asked for at once (see _Fingerprints).
    -> the ids of the games whose playsets all came back (the rest are checked by the caller)."""
    from collections import deque
    t0 = time.time()
    tasks = []
    for gid, app in apps.items():
        with hub.lock:
            job = app.warm_job()
        for ps in (job["playsets"] if job else ()):
            tasks.append({"gid": gid, "name": f"{gid}:{ps['name']}", "size": len(ps["order"]) + 10,
                          "job": {**job, "playsets": [ps]}, "tries": 0, "mods": frozenset((gid, m) for m in ps["order"])})
    if not tasks:
        return set()
    cache_file = next(iter(apps.values())).parse_cache_file()
    times_path = bootworker.times_file(cache_file)
    try:
        known = json.loads(times_path.read_text(encoding="utf-8"))
        known = {k: float(v) for k, v in known.items()} if isinstance(known, dict) else {}
    except (OSError, ValueError, TypeError):
        known = {}
    want = min(bootworker.worker_count(), len(tasks))
    ready = procs if procs is not None else []
    taken, procs = ready[:want], []
    del ready[:want]
    for p in taken:
        (procs if p.poll() is None else ready).append(p)   # one that already ended goes back, for the caller to close
    while len(procs) < want:
        try:
            procs.append(bootworker.start())
        except Exception as e:
            errorlog.write_exception("boot worker", e)
            break
    if not procs:
        return set()
    # Every playset whose mods (their files, sizes and times), base game and checking code are what they were when its answer
    # was saved takes that answer; only the others are worked out.
    answers, saved, fps = {gid: {} for gid in apps}, {}, {}

    def load_saved():
        for gid in apps:
            saved[gid] = bootworker.load_answers(bootworker.answers_file(cache_file, gid))
    procs[:], fps, roots = _fingerprint(procs, tasks, load_saved, early)
    if not procs:
        return set()
    reused = set()
    for t in tasks:
        fp = fps.get(t["name"])
        res = saved.get(t["gid"], {}).get(fp) if fp else None
        if res is not None:
            with hub.lock:
                n = apps[t["gid"]].adopt_saved(t["job"], res)
            if n:
                answers[t["gid"]][fp] = res
                reused.add(t["name"])
    if reused:
        say(f"{len(reused)} of {len(tasks)} playsets unchanged since they were last checked: their answers are used again.")
    queue, qlock = deque(bootworker.order_tasks([t for t in tasks if t["name"] not in reused], known)), threading.Lock()
    if queue:
        say(f"Checking {len(queue)} playset{'' if len(queue) == 1 else 's'} side by side in {min(len(procs), len(queue))} worker processes ...")
    timings, used_by, failed = {}, {}, set()
    phases, busy = {}, [0.0] * len(procs)

    def next_task(known_mods):
        """The next playset for a worker: of the few biggest still waiting, the one sharing the most mods with what this worker
        has already read (listing a mod's files, checking them and loading what was saved about them is most of a playset's
        time, and a worker does it only once per mod). The biggest first when it has seen nothing yet."""
        with qlock:
            if not queue:
                return None
            best, best_score = 0, -1.0
            if known_mods:
                for i in range(min(AFFINITY_LOOKAHEAD, len(queue))):
                    t = queue[i]
                    score = len(t["mods"] & known_mods) / max(1, len(t["mods"]))
                    if score > best_score + 1e-9:
                        best, best_score = i, score
            task = queue[best]
            del queue[best]
            return task

    def feed(p, wid):
        known_mods = set()
        try:   # the worker's progress lines are not shown (the answers say it); reading them keeps its pipe from filling up
            threading.Thread(target=lambda: [None for _ in p.stderr], daemon=True, name=f"boot-{wid}-err").start()
            while True:
                task = next_task(known_mods)
                if task is None:
                    break
                known_mods |= task["mods"]
                gid, app = task["gid"], apps[task["gid"]]
                dog = threading.Timer(900, p.kill)   # a worker that hangs is killed; its answer then never comes
                dog.start()
                try:
                    bootworker.send(p, task["job"])
                    res = pickle.load(p.stdout)   # our own child process, started with our own code: trusted data
                    with hub.lock:
                        took = app.adopt_warm(task["job"], res)
                    if took and fps.get(task["name"]):
                        answers[gid][fps[task["name"]]] = res["results"][0]
                except BaseException as e:
                    task["tries"] += 1
                    if task["tries"] < 2:
                        with qlock:
                            queue.appendleft(task)
                    else:
                        failed.add(gid)
                    errorlog.write_exception("boot worker", e, gid)
                    return
                finally:
                    dog.cancel()
                timings[task["name"]] = res["seconds"][0]
                busy[wid] += res["seconds"][0]
                for k, v in res.get("phases", {}).items():
                    phases[k] = phases.get(k, 0.0) + v
                used_by.setdefault(gid, set()).add(wid)
                say(f'{hub.games[gid].name}: playset "{task["job"]["playsets"][0]["name"]}" checked ({res["seconds"][0]:.1f} s)')
        finally:
            try:
                p.stdin.close()
            except OSError:
                pass

    feeders = [threading.Thread(target=feed, args=(p, i), daemon=True, name=f"boot-feed-{i}") for i, p in enumerate(procs)]
    for t in feeders:
        t.start()
    if meanwhile:
        meanwhile()
    for t in feeders:
        t.join()

    def wind_down():   # every answer is in: closing the workers and noting the times is not something the window waits for
        for p in procs:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(5)
            for f in (p.stdout, p.stderr):
                f.close()
        roots_path = bootworker.roots_file(cache_file)
        if set(roots) != set(bootworker.load_roots(roots_path)):
            bootworker.save_roots(roots_path, roots)
        for gid, mine in answers.items():
            if mine.keys() != saved.get(gid, {}).keys():   # only when a playset was worked out again (or is gone)
                bootworker.save_answers(bootworker.answers_file(cache_file, gid), mine)
        if timings:
            merged = {**known, **{k: round(v, 1) for k, v in timings.items()}}
            if any(abs(known.get(k, -9) - v) > max(0.5, v * 0.5) for k, v in timings.items()):   # only when something moved: no pointless disk write
                try:
                    tmp = times_path.with_name(times_path.name + ".tmp")
                    tmp.write_text(json.dumps(merged, separators=(",", ":")), encoding="utf-8")
                    os.replace(tmp, times_path)
                except OSError:
                    pass
    if defer:
        threading.Thread(target=wind_down, daemon=True, name="boot-wind-down").start()
    else:
        wind_down()
    LAST_POOL.clear()
    LAST_POOL.update({"wall": time.time() - t0, "workers": len(procs), "phases": phases, "busy": busy})
    perflog.log("boot pool: " + ", ".join(f"{k} {v:.1f} s" for k, v in sorted(phases.items(), key=lambda kv: -kv[1]))
                + f"; worker busy {[round(b, 1) for b in busy]}; wall {time.time() - t0:.1f} s")
    left = {t["gid"] for t in queue} | failed
    ok = set()
    for gid in {t["gid"] for t in tasks} - left:
        n = len(used_by.get(gid, ()))
        say(f"{hub.games[gid].name}: ready ({time.time() - t0:.1f} s, " + (f"in {n} worker process{'' if n == 1 else 'es'})" if n else "unchanged)"))
        ok.add(gid)
    for gid in left:
        say(f"{hub.games[gid].name}: a worker process did not finish; checking the rest here instead.")
    return ok


class _Fingerprints:
    """Fingerprint jobs (see bootworker.fingerprints) sent to workers and answered in the background: each worker lists and
    hashes its share of the folders. Started at the very beginning of boot with the folders of the last start, so this runs
    while the mod descriptions are still being read; `add` asks for any folder that was not among them."""

    def __init__(self, procs, roots=()):
        self.procs, self.fps, self.dead, self.asked, self.threads = list(procs), {}, set(), set(), []
        self.add(roots)

    def add(self, roots):
        roots = [r for r in dict.fromkeys(roots) if r not in self.asked]
        live = [p for p in self.procs if p not in self.dead]
        self.asked.update(roots)
        for i, p in enumerate(live):
            chunk = roots[i::len(live)]
            if chunk:
                t = threading.Thread(target=self._ask, args=(p, chunk), daemon=True, name=f"boot-fp-{i}")
                t.start()
                self.threads.append(t)

    def _ask(self, p, chunk):
        try:
            bootworker.send(p, {"kind": "fingerprint", "roots": chunk})
            res = pickle.load(p.stdout)   # our own child process: trusted data
            self.fps.update(res["fps"])
        except BaseException as e:
            self.dead.add(p)
            errorlog.write_exception("boot worker", e)
            try:
                p.kill()
            except OSError:
                pass

    def join(self, timeout=120):
        """Wait for every answer; a worker that has not answered in `timeout` seconds is killed (its folders get no hash,
        so their playsets are simply checked)."""
        deadline = time.time() + timeout
        for t in self.threads:
            t.join(max(0.0, deadline - time.time()))
        if any(t.is_alive() for t in self.threads):
            for p in self.procs:
                if p.poll() is None and p not in self.dead:
                    self.dead.add(p)
                    p.kill()
        self.threads = [t for t in self.threads if t.is_alive()]


def _needed_roots(tasks):
    """Every mod folder (and base game) the playsets of these tasks compare, each once."""
    roots = {}
    for t in tasks:
        job, ps = t["job"], t["job"]["playsets"][0]
        for mid in ps["order"]:
            m = job["mods"].get(mid)
            if m and m.get("exists"):
                roots.setdefault(bootworker.root_key(m), None)
        if ps["vanilla"]:
            roots.setdefault((str(ps["vanilla"][0]), tuple(ps["vanilla"][1] or ())), None)
    return list(roots)


def _fingerprint(procs, tasks, meanwhile, early=None):
    """Hash every mod folder the playsets use (in the workers; `early` holds the ones asked for at the start of boot) and
    from those each playset; `meanwhile()` runs here as they work. -> (the workers still alive, {task name: playset hash})"""
    roots = _needed_roots(tasks)
    fp = early if early is not None else _Fingerprints(procs)
    fp.procs = list(dict.fromkeys(fp.procs + list(procs)))
    fp.add(roots)   # the folders not asked for yet (all of them when nothing was started early)
    meanwhile()
    fp.join()
    for p in procs:
        if p in fp.dead:
            for f in (p.stdin, p.stdout, p.stderr):
                try:
                    f.close()
                except (OSError, AttributeError):
                    pass
            try:
                p.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                pass
    fps = {}
    for t in tasks:
        job, ps = t["job"], t["job"]["playsets"][0]
        h = bootworker.playset_fingerprint(job["mods"], ps["order"], job["defs"], ps["vanilla"], fp.fps)
        if h:
            fps[t["name"]] = h
    return [p for p in procs if p not in fp.dead], fps, roots


def adopts_open_window(mode, environ, app_window):
    """After an update by a version that does not close its own old window (no MODMANAGER_HANDOVER), in a browser's app
    window: that window reloads itself into the new copy, so the new copy must not open a second one."""
    return bool(mode == "window" and app_window and environ.get("MODMANAGER_RESTARTED") == "1" and not environ.get("MODMANAGER_HANDOVER"))


def watch_window(hub, quiet=150.0, grace=240.0):
    """For a window this process cannot watch (it belongs to a browser that was already running, which is what happens
    after an update): the app ends when no page has said it is open for `quiet` seconds. The page says so every few seconds
    and with every request; a laptop that slept is forgiven (the clocks stopped, the pages did not get to speak)."""
    started = tick = time.monotonic()
    while True:
        time.sleep(5)
        now = time.monotonic()
        if now - tick > 20:   # this loop was frozen: the computer was asleep
            started = now
            if hub.last_ping is not None:
                hub.last_ping = now
        tick = now
        seen = hub.last_ping
        if (seen is None and now - started > grace) or (seen is not None and now - seen > quiet):
            return


def serve(port=8765, open_browser=True, overrides=None, initial_game=None, window=False, **kw):
    """Run the app. `open_browser` shows the page; with `window` it gets its own window and closing it ends the app,
    otherwise it opens in the default browser and runs until Ctrl+C. The slow work (see boot) is done before the page opens."""
    import webbrowser
    from . import window as windowmod
    perflog.log(f"=== {APP_NAME} {__version__}{' nightly build ' + BUILD if BUILD else ''} starting (pid {os.getpid()}, "
                f"{'packaged' if selfupdate.frozen() else 'python edition' if selfupdate.pyz_path() else 'from source'}, port {port})")
    hub = Hub(overrides=overrides)
    if os.environ.get("MODMANAGER_INSTALL_SCAN") != "0":   # browser tests about other things turn it off: every game opens
        hub.start_install_scan()   # which games are on this PC, ready by the time the page asks for the game list
    hub.sync_delay = 0.4       # CK3 / Victoria 3: write the game's files just after a click is answered, not before
    hub.check_on_launch()  # no-op unless the user enabled "check for updates on launch"
    srv = None
    for attempt in range(40):  # a freshly updated copy waits for the old one to release the port
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(hub))
            break
        except OSError:
            if not os.environ.get("MODMANAGER_RESTARTED") or attempt == 39:
                raise
            time.sleep(0.5)
    perflog.log("server is listening")
    url = f"http://127.0.0.1:{port}/" + (f"#{initial_game}" if initial_game else "")
    mode = "window" if open_browser and window else "browser" if open_browser else "none"
    os.environ["MODMANAGER_MODE"] = mode  # an updated copy restarts the same way
    print(f"{APP_NAME} {__version__} running at {url}  (Ctrl+C to quit)", flush=True)
    print("  games: " + ", ".join(f"{g.id} ({g.name})" for g in hub.games.values()), flush=True)
    hub.ready = False
    threading.Thread(target=srv.serve_forever, daemon=True, name="server").start()

    def say(text):
        try:
            print(text, flush=True)
        except (OSError, ValueError):
            pass
        perflog.log("boot: " + text)

    try:
        if os.environ.get("MODMANAGER_BOOT") != "0":
            boot(hub, say, first=initial_game, defer=True)
        if os.environ.get("MODMANAGER_PREWARM") != "0":
            hub.enable_prewarm()
        hub.ready = True
        if mode != "none":
            say("Opening the interface ...")
        # A copy that an OLD version (which does not know the new hand-over) just started inside a browser's app window: that
        # window reloads itself into this copy, so opening a second one would show two. Adopt it; its pings keep us alive.
        if adopts_open_window(mode, os.environ, windowmod.uses_app_window()):
            say("Continuing in the window that is already open.")
            watch_window(hub)
            srv.shutdown()
            srv.server_close()
            return
        if mode == "window":
            with perflog.timed("open the app window"):
                result = windowmod.show(url)
            if result == "closed":
                srv.shutdown()
                srv.server_close()
                return
            if result is None:
                webbrowser.open(url)  # no window backend here: the browser it is
            elif result == "detached":
                watch_window(hub)   # the window is a browser's, so closing it cannot end us: the pages' pings do
                srv.shutdown()
                srv.server_close()
                return
        elif mode == "browser":
            webbrowser.open(url)
        while True:  # keep serving until Ctrl+C (or, for the app window, until it is closed)
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
