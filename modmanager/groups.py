"""Named groups for the playset list (docs/28-playset-groups.md). The manager's own data only.

File: `<app data>/<game>/playset-groups.json`
    {"version": 1, "groups": [{"id": "g1", "name": "...", "collapsed": false, "playsets": ["<playset id>", ...]}, ...]}
Group order is the display order; so is the order inside "playsets". A playset is in at most one group (the first one that
lists it). One group is the default, "Unsorted" (`"default": true`): it always exists, can be renamed but not deleted,
is shown last, and takes every playset that is in no group (new, imported, duplicated, from the launcher) and those of a
deleted group. Playset ids that no longer exist are ignored and dropped on the next save.

Nothing here is written to a game file, the game launcher, a shortcut or a shared playset file, and `playsets.json` is
never touched. A missing file means no groups; a damaged one is copied aside (`playset-groups.bad-<time>.json`) and the
app starts with the default group only, so nothing is lost silently.
"""
import json
import re
import shutil
import time
import uuid
from pathlib import Path

from .store import _atomic_write

FILE = "playset-groups.json"
MAX_GROUPS = 100
MAX_NAME = 60
MAX_PLAYSETS = 5000
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
DEFAULT_ID, DEFAULT_NAME = "unsorted", "Unsorted"
ICON_RE = re.compile(r"^[a-z0-9-]{1,24}\Z")                      # a name from the page's icon set (the app does not know the set: a name of that shape is kept)
COLOR_RE = re.compile(r"^(?:#[0-9a-fA-F]{6}|[a-z]{3,16})\Z")      # #rrggbb or a palette key such as "teal"


def clean_name(name):
    name = "".join(c for c in name if c.isprintable()).strip() if isinstance(name, str) else ""
    if not name or len(name) > MAX_NAME:
        raise ValueError(f"A group name must be 1-{MAX_NAME} characters.")
    return name


def clean_icon(v):
    if not isinstance(v, str) or (v and not ICON_RE.match(v)):
        raise ValueError("The icon must be one of the icons in the list.")
    return v


def clean_color(v):
    if not isinstance(v, str) or (v and not COLOR_RE.match(v)):
        raise ValueError("The colour must be one of the colours in the list.")
    return v


class Groups:
    retired = False   # set when Erase all data or Restore replaced the files under this object: it must never write again

    def __init__(self, path):
        self.path = Path(path)
        self.groups = []
        self.damaged = ""
        self._load()

    # ---- file ----
    def _load(self):
        raw = None
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict):
                raise ValueError("not an object")
        except FileNotFoundError:
            raw = None
        except (OSError, ValueError) as e:
            raw = None
            self.damaged = f"{type(e).__name__}: {e}"[:200]
            try:   # keep what was there: the next save replaces the file
                shutil.copyfile(self.path, self.path.with_name(f"playset-groups.bad-{time.strftime('%Y%m%d-%H%M%S')}.json"))
            except OSError:
                pass
        seen_playsets, seen_ids = set(), set()
        for g in (raw or {}).get("groups", []) if isinstance((raw or {}).get("groups", []), list) else []:
            if not isinstance(g, dict) or not ID_RE.match(str(g.get("id", ""))) or g["id"] in seen_ids:
                continue
            try:
                name = clean_name(g.get("name", ""))
            except ValueError:
                continue
            ps = []
            for x in g.get("playsets", []) if isinstance(g.get("playsets"), list) else []:
                if isinstance(x, str) and 0 < len(x) < 300 and x not in seen_playsets and len(ps) < MAX_PLAYSETS:
                    seen_playsets.add(x)
                    ps.append(x)
            seen_ids.add(g["id"])
            icon, color = g.get("icon"), g.get("color")   # optional; one that is not valid is ignored, not an error (old files have neither)
            self.groups.append({"id": g["id"], "name": name, "collapsed": g.get("collapsed") is True, "playsets": ps,
                                "default": g.get("default") is True,
                                "icon": icon if isinstance(icon, str) and ICON_RE.match(icon) else "",
                                "color": color if isinstance(color, str) and COLOR_RE.match(color) else ""})
            if len(self.groups) >= MAX_GROUPS:
                break
        self._ensure_default()

    def _ensure_default(self):
        """Exactly one default group, last in the list. The one flagged; else one called Unsorted; else a new empty one."""
        flagged = [g for g in self.groups if g["default"]]
        pick = flagged[0] if flagged else next((g for g in self.groups if g["name"].casefold() == DEFAULT_NAME.casefold()), None)
        if pick is None:
            pick = {"id": DEFAULT_ID if DEFAULT_ID not in {g["id"] for g in self.groups} else "g" + uuid.uuid4().hex[:8],
                    "name": DEFAULT_NAME, "collapsed": False, "playsets": [], "default": True, "icon": "", "color": ""}
            if any(g["name"].casefold() == DEFAULT_NAME.casefold() for g in self.groups):   # the name is taken by another group
                pick["name"] = "Unsorted playsets"
        for g in self.groups:
            g["default"] = g is pick
        self.groups = [g for g in self.groups if g is not pick] + [pick]

    def _save(self):
        if self.retired:
            return
        if self.path.is_file():
            try:
                shutil.copyfile(self.path, self.path.with_suffix(".bak"))
            except OSError:
                pass
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(self.path, json.dumps({"version": 1, "groups": [
            {"id": g["id"], "name": g["name"], "collapsed": g["collapsed"], "playsets": g["playsets"], **({"default": True} if g["default"] else {}),
             **({"icon": g["icon"]} if g["icon"] else {}), **({"color": g["color"]} if g["color"] else {})}   # only what the user picked
            for g in self.groups]}, indent=2))

    # ---- helpers ----
    @property
    def default(self):
        return next(g for g in self.groups if g["default"])

    def _get(self, gid):
        for g in self.groups:
            if g["id"] == gid:
                return g
        raise ValueError("That group no longer exists.")

    def _taken(self, name, except_id=None):
        return any(g["name"].casefold() == name.casefold() and g["id"] != except_id for g in self.groups)

    def sync(self, existing):
        """Match the groups to the playsets that exist: ignored ids are dropped (only when at least one playset exists, so a
        moment with an empty list never empties the groups), playsets in no group go to the default group at the end.
        Saves when something changed. -> True when it did."""
        existing = list(existing)
        have = set(existing)
        changed = False
        if have:
            for g in self.groups:
                keep = [p for p in g["playsets"] if p in have]
                if len(keep) != len(g["playsets"]):
                    g["playsets"], changed = keep, True
        listed = {p for g in self.groups for p in g["playsets"]}
        new = [p for p in existing if p not in listed]
        if new:
            self.default["playsets"] += new
            changed = True
        if changed:
            self._save()
        return changed

    def view(self, existing):
        """For the page: the groups with only the playsets that exist."""
        have = set(existing)
        return [{"id": g["id"], "name": g["name"], "collapsed": g["collapsed"], "default": g["default"], "icon": g["icon"], "color": g["color"],
                 "playsets": [p for p in g["playsets"] if p in have]} for g in self.groups]

    # ---- changes (each saves, each validates first; nothing changes on a refusal) ----
    def create(self, name, icon="", color=""):
        name, icon, color = clean_name(name), clean_icon(icon or ""), clean_color(color or "")
        if self._taken(name):
            raise ValueError(f"There is already a group called '{name}'.")
        if len(self.groups) >= MAX_GROUPS:
            raise ValueError(f"At most {MAX_GROUPS} groups.")
        gid = "g" + uuid.uuid4().hex[:8]
        self.groups.insert(len(self.groups) - 1, {"id": gid, "name": name, "collapsed": False, "playsets": [], "default": False,
                                                   "icon": icon, "color": color})   # before Unsorted
        self._save()
        return gid

    def rename(self, gid, name):
        g = self._get(gid)
        name = clean_name(name)
        if self._taken(name, gid):
            raise ValueError(f"There is already a group called '{name}'.")
        g["name"] = name
        self._save()

    def edit(self, gid, name=None, icon=None, color=None):
        """Change what is given (None = leave as it is; "" for the icon or colour = back to the automatic one). Validates first."""
        g = self._get(gid)
        new = {}
        if name is not None:
            new["name"] = clean_name(name)
            if self._taken(new["name"], gid):
                raise ValueError(f"There is already a group called '{new['name']}'.")
        if icon is not None:
            new["icon"] = clean_icon(icon)
        if color is not None:
            new["color"] = clean_color(color)
        g.update(new)
        self._save()

    def delete(self, gid):
        """The group goes; its playsets move to the default group (they are never deleted)."""
        g = self._get(gid)
        if g["default"]:
            raise ValueError(f"The '{g['name']}' group cannot be deleted. You can rename it.")
        self.groups.remove(g)
        self.default["playsets"] += [p for p in g["playsets"] if p not in self.default["playsets"]]
        self._save()

    def collapse(self, gid, collapsed):
        if not isinstance(collapsed, bool):
            raise ValueError("'collapsed' must be true or false.")
        g = self._get(gid)
        if g["collapsed"] != collapsed:
            g["collapsed"] = collapsed
            self._save()

    def reorder(self, ids):
        """New order of the groups except the default one, which stays last. `ids` must name exactly those groups."""
        mine = [g for g in self.groups if not g["default"]]
        if not isinstance(ids, list) or sorted(map(str, ids)) != sorted(g["id"] for g in mine) or len(set(ids)) != len(ids):
            raise ValueError("The order must list every group once.")
        by = {g["id"]: g for g in mine}
        self.groups = [by[i] for i in ids] + [self.default]
        self._save()

    def move(self, pid, gid, existing, index=None):
        """Put a playset into a group (the default group = out of any named group), at `index` (default: the end).
        It leaves the group it was in."""
        if pid not in set(existing):
            raise ValueError("That playset no longer exists.")
        target = self._get(gid)
        if index is not None and (not isinstance(index, int) or isinstance(index, bool) or index < 0):
            raise ValueError("'index' must be a position, 0 or more.")
        for g in self.groups:
            if pid in g["playsets"]:
                g["playsets"].remove(pid)
        at = len(target["playsets"]) if index is None else min(index, len(target["playsets"]))
        target["playsets"].insert(at, pid)
        self._save()
