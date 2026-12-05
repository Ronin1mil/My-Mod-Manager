"""When each version of a game came out, read from the game's Steam announcements (its patch notes).

Used by the Library's "Up to date only" filter: a Workshop mod counts as up to date for a version when its author
updated it on or after that version's date. The date of a version is the date of the first announcement that names it
("Update 1.2.0.9 – Fixes" -> 1.2); a version that came out in a post without its number (a DLC launch) gets the date
of the first post that does. Only asked for when the user turns the filter on; the answer is kept for a few hours.
"""
import json
import re
import time
import urllib.error
import urllib.request

NEWS = ("https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid={app}&count=100&maxlength=0"
        "&feeds=steam_community_announcements")
MAX_BYTES = 8 * 1024 * 1024
KEEP_SECS = 6 * 3600
_VER = re.compile(r"(?i)\b(?:update|patch|hotfix|version|v)\s*\.?\s*(\d{1,3})\.(\d{1,3})\.\d+(?:\.\d+)?")
_cache = {}


def default_get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "modmanager-game-versions"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        raise ValueError(f"Steam answered with an error ({e.code}).")
    except (urllib.error.URLError, OSError) as e:
        raise ValueError(f"Could not reach Steam: {getattr(e, 'reason', e)}")
    if len(raw) > MAX_BYTES:
        raise ValueError("Steam's answer was too large.")
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise ValueError("Steam's answer could not be read.")


def parse(items):
    """Steam news items -> [{"version": "1.2", "date": unix, "title": post title}], newest version first."""
    first = {}
    for n in items if isinstance(items, list) else []:
        if not isinstance(n, dict) or not isinstance(n.get("date"), int):
            continue
        for text in (n.get("title"), n.get("contents")):
            for m in _VER.finditer(text if isinstance(text, str) else ""):
                key = (int(m.group(1)), int(m.group(2)))
                if key not in first or n["date"] < first[key]["date"]:
                    first[key] = {"version": f"{key[0]}.{key[1]}", "date": n["date"], "title": str(n.get("title", ""))[:120]}
    return [first[k] for k in sorted(first, reverse=True)]


def fetch(app_id, get=None, now=None):
    """The versions of Steam app `app_id`, newest first (cached for KEEP_SECS). Raises ValueError when Steam cannot be
    asked or answers something else."""
    app = str(app_id or "")
    if not re.fullmatch(r"\d{1,10}", app):
        raise ValueError("This game has no Steam app id.")
    now = time.time() if now is None else now
    hit = _cache.get(app)
    if hit and 0 <= now - hit[0] < KEEP_SECS:
        return hit[1]
    d = (get or default_get)(NEWS.format(app=app))
    try:
        items = d["appnews"]["newsitems"]
    except (KeyError, TypeError):
        raise ValueError("Steam's answer had no announcements.")
    out = parse(items)
    _cache[app] = (now, out)
    return out
