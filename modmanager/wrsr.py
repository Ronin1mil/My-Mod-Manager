"""Workers & Resources: Soviet Republic (games.WRSR, kind "wrsr").

The game keeps everything in its install folder:
- local mods: <install>/media_soviet/workshop_wip/<folder>, each normally with a workshopconfig.ini;
- Workshop items: <library>/steamapps/workshop/content/784150/<id>, same layout.
The game loads every folder in workshop_wip and every subscribed Workshop item; it has no list of enabled mods.
So a playset switches a local mod off by moving its folder to <install>/media_soviet/workshop_wip_ronin_off (a folder
the game does not read) and on by moving it back.
Workshop items: the game has no per-item switch, only `$INT DISABLESUBSCRIBED 1` in media_soviet/config.ini (all
subscribed items off). When a playset leaves some of them off, Play sets that flag and puts a link (a directory
junction, nothing is copied) named workshop_wip/<id> to each item the playset has on, so the game reads those as
local items; when it has every one on, the flag goes back to 0 and the links are removed. Only links that point at a
Workshop item folder (…/784150/<id>) are ever removed, and only the link itself.
"""
import os
import re
import stat
from pathlib import Path

from .scan import _info, _isdir, _isfile, _listdir, _read

LOCAL = ("media_soviet", "workshop_wip")
PARKED = ("media_soviet", "workshop_wip_ronin_off")
GAME_CONFIG = ("media_soviet", "config.ini")
GAME_CONFIG_DEFAULT = ("media_soviet", "config_default.ini")
APP_ID = "784150"
_FLAG = re.compile(rb"(\$INT[ \t]+DISABLESUBSCRIBED[ \t]+)(-?\d+)")
CONFIG = "workshopconfig.ini"
MAX_CONFIG = 256 * 1024
_LINE = re.compile(r"^\s*\$([A-Za-z_][A-Za-z0-9_]*)\s*(.*?)\s*$")
_SAFE_NAME = re.compile(r"^[^\\/:*?\"<>|]{1,200}$")


_BBCODE = re.compile(r"\[/?[a-zA-Z0-9*]+(?:=[^\]]*)?\]")


def parse_workshopconfig(text):
    """workshopconfig.ini ("$KEY value" lines) -> {KEY: first value}. A quoted value may run over several lines
    ($ITEM_DESC usually does, with Steam [h1] markup); lines inside it are never read as keys. Never raises."""
    out, lines, i = {}, str(text)[:MAX_CONFIG].splitlines(), 0
    while i < len(lines):
        m = _LINE.match(lines[i])
        i += 1
        if not m:
            continue
        key, v = m.group(1).upper(), m.group(2)
        if v.startswith('"'):
            parts = [v[1:]]
            while not (parts[-1].rstrip().endswith('"')) and i < len(lines):   # the value goes on to the closing quote
                parts.append(lines[i])
                i += 1
            v = "\n".join(parts).rstrip()
            v = v[:-1] if v.endswith('"') else v
        if key not in out:
            out[key] = v.strip()
    return out


_SKIN_TARGET = re.compile(r"^\s*\$TARGET_[A-Z_]*\s+(\d{6,12})/", re.M)
_NEED = re.compile(r"requir|depend|\bneeds?\b|prerequisite|необходим|требу|нужен|нужна|нужно", re.I)
_ID = re.compile(r"(?<!\d)(\d{9,11})(?!\d)")
NEED_WINDOW = 400   # how far after "Requires" / "Requirements" an id still counts as what is needed


def dependencies(cfg, text="", self_id=""):
    """Workshop ids an item needs, in the order first named:
    - the items a skin is for ($TARGET_BUILDING_SKIN <id>/<building> ...), read from the raw file text;
    - ids within NEED_WINDOW characters after a "Requires" / "Requirements" / "needs" (also Russian) in $ITEM_DESC.
    Ids only linked as a recommendation ("I recommend", "can be found here") are not needs."""
    out = list(_SKIN_TARGET.findall(text))
    desc = cfg.get("ITEM_DESC", "")
    for m in _NEED.finditer(desc):
        out += _ID.findall(desc[m.start():m.start() + NEED_WINDOW])
    return [i for i in dict.fromkeys(out) if i != str(self_id)]


def item_type(cfg):
    """'WORKSHOP_ITEMTYPE_BUILDINGSKIN' -> 'Building skin' ('' when there is none)."""
    t = re.sub(r"^\$?(WORKSHOP_)?(ITEM)?TYPE_", "", cfg.get("ITEM_TYPE", "").strip().upper())
    return t.replace("BUILDINGSKIN", "BUILDING_SKIN").replace("_", " ").capitalize()


def _read_config(d, raw=False):
    """{KEY: value} of a folder's workshopconfig.ini ({} when there is none); with raw, (that, the file's text)."""
    f = Path(d) / CONFIG
    text = ""
    if _isfile(f):
        try:
            text = _read(f)[:MAX_CONFIG]
        except OSError:
            pass
    cfg = parse_workshopconfig(text) if text else {}
    return (cfg, text) if raw else cfg


TESMIO_ID = "3773169177"   # TesmioLoader's Workshop id: what a plugin needs when the loader is not found on this PC


def _has(d, *parts):
    return _isfile(Path(d).joinpath(*parts)) or _isdir(Path(d).joinpath(*parts))


def tesmio_role(d):
    """'loader' for TesmioLoader itself (tesmioloader/tesmioloader.dll), 'plugin' for a mod that only ships
    tesmioloader/plugins/*.dll (it needs the loader), else ''."""
    if _has(d, "tesmioloader", "tesmioloader.dll"):
        return "loader"
    plugins = Path(d) / "tesmioloader" / "plugins"
    return "plugin" if any(x.suffix.lower() == ".dll" for x in _listdir(plugins)) else ""


def _readme_name(d):
    """The first '# ' heading of README.md (an item uploaded without a workshopconfig.ini), else ''."""
    try:
        with open(Path(d) / "README.md", encoding="utf-8-sig", errors="replace") as f:
            for line in f.read(8192).splitlines():
                if line.startswith("# "):
                    return line[2:].strip()[:200]
    except OSError:
        pass
    return ""


def _mod(mid, d, source, remote_id, parked=False):
    cfg, text = _read_config(d, raw=True)
    if not cfg.get("ITEM_NAME") and _readme_name(d):
        cfg["ITEM_NAME"] = _readme_name(d)
    kind = item_type(cfg)
    desc = re.sub(r"\s+", " ", _BBCODE.sub(" ", cfg.get("ITEM_DESC", ""))).strip()
    deps = dependencies(cfg, text, remote_id or cfg.get("ITEM_ID", ""))
    info = _info(mid, {"name": cfg.get("ITEM_NAME") or Path(d).name, "short_description": desc[:500],
                       "tags": [kind] if kind else [], "dependencies": deps},
                 d, source, remote_id)
    info["parked"] = parked
    if not cfg:
        info["error"] = f"no {CONFIG} in this folder"
    return info


def scan(game_root, workshop_dir=None):
    """{mod_id: info}: 'local:<folder>' for workshop_wip (and parked) folders, 'ws:<id>' for Workshop items."""
    mods = {}
    if game_root:
        for parts, parked in ((LOCAL, False), (PARKED, True)):
            for d in _listdir(Path(game_root).joinpath(*parts)):
                mid = f"local:{d.name}"
                if mid in mods or not _isdir(d) or workshop_link(d):   # same name in both: the copy the game reads
                    continue                                          # wins; a link is the Workshop item itself
                wid = _read_config(d).get("ITEM_ID", "")
                mods[mid] = _mod(mid, d, "local", wid if wid.isdigit() and wid != "0" else None, parked)
    if workshop_dir and _isdir(workshop_dir):
        for d in _listdir(workshop_dir):
            if _isdir(d) and d.name.isdigit():
                mods[f"ws:{d.name}"] = _mod(f"ws:{d.name}", d, "workshop", d.name)
    roles = {mid: tesmio_role(m["root"]) for mid, m in mods.items() if m["root"]}
    loader = next((str(mods[mid]["remote_id"] or mid.split(":", 1)[1]) for mid, r in roles.items() if r == "loader"), TESMIO_ID)
    for mid, r in roles.items():
        deps = mods[mid]["dependencies"]
        if r == "plugin" and loader not in deps:
            deps.insert(0, loader)
    return mods


def _is_link(p):
    """A symlink or a Windows junction (reparse point); never follows it."""
    try:
        if os.path.islink(p):
            return True
        return bool(getattr(os.lstat(p), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    except OSError:
        return False


def workshop_link(d):
    """The Workshop id when `d` (a folder in workshop_wip) is a link to a Workshop item folder (…/784150/<id>, the
    same id as its own name), else None. These are the links apply() makes and the only ones it removes."""
    d = Path(d)
    if not d.name.isdigit() or not _is_link(d):
        return None
    try:
        t = os.readlink(d)
    except (OSError, ValueError):
        return None
    t = Path(t[4:] if t.startswith("\\\\?\\") else t)
    return d.name if t.name == d.name and t.parent.name == APP_ID else None


def _make_link(target, link):
    if os.name == "nt":   # a junction: needs no admin rights or Developer Mode, unlike a symlink
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def _remove_link(link):
    """Remove the link only. rmdir on a junction removes the junction and fails on a real folder that has files."""
    if os.name == "nt":
        os.rmdir(link)
    else:
        os.unlink(link)


def subscribed_off(game_root):
    """True/False from `$INT DISABLESUBSCRIBED` in media_soviet/config.ini; None when the file or line is missing."""
    try:
        m = _FLAG.search(Path(game_root).joinpath(*GAME_CONFIG).read_bytes())
    except OSError:
        return None
    return None if not m else m.group(2) != b"0"


def set_subscribed_off(game_root, off):
    """Write `$INT DISABLESUBSCRIBED 1|0`, changing nothing else in the file (bytes and line ends kept). A missing
    config.ini (the game never started) is made from config_default.ini first. -> True when the file changed."""
    p = Path(game_root).joinpath(*GAME_CONFIG)
    want = b"1" if off else b"0"
    if p.is_file():
        data = p.read_bytes()
    else:
        d = Path(game_root).joinpath(*GAME_CONFIG_DEFAULT)
        if not off:
            return False   # no file: the game's default is 0 already
        if not d.is_file():
            raise ValueError("media_soviet/config.ini is missing: start the game once first.")
        data = d.read_bytes()
    m = _FLAG.search(data)
    if m:
        if m.group(2) == want and p.is_file():
            return False
        new = data[:m.start(2)] + want + data[m.end(2):]
    else:
        nl = b"\r\n" if b"\r\n" in data else b"\n"
        end = re.search(rb"^\$END", data, re.M)
        line = b"$INT DISABLESUBSCRIBED " + want + nl
        new = data[:end.start()] + line + data[end.start():] if end else data.rstrip(b"\r\n") + nl + line
    tmp = p.with_name(p.name + ".ronin-tmp")
    tmp.write_bytes(new)
    os.replace(tmp, p)
    return True


def _apply_workshop(root, live, mods, want, res):
    """Workshop items to match the playset (see the module notes). Fills res["workshop_*"], "links", "skipped"."""
    ws = {mid.split(":", 1)[1]: m for mid, m in mods.items() if m.get("source") == "workshop" and mid.startswith("ws:")}
    on = sorted(i for i in ws if f"ws:{i}" in want)
    res["workshop_on"] = [f"ws:{i}" for i in on]
    res["workshop_off"] = [f"ws:{i}" for i in sorted(ws) if f"ws:{i}" not in want]
    pick = bool(res["workshop_off"])
    keep = set(on) if pick else set()
    for d in _listdir(live):
        wid = workshop_link(d)
        if wid and wid not in keep:
            try:
                _remove_link(d)
                res["links"].append((f"ws:{wid}", "removed"))
            except OSError as e:
                res["skipped"].append(f"link {wid}: could not remove ({e.strerror or e})")
    for wid in sorted(keep):
        link, target = live / wid, Path(ws[wid].get("root") or "")
        if workshop_link(link):
            continue
        if link.exists() or _is_link(link):
            res["skipped"].append(f"{ws[wid].get('name') or wid}: workshop_wip/{wid} is a folder of your own, left alone")
            continue
        if target.name != wid or target.parent.name != APP_ID or not target.is_dir():
            res["skipped"].append(f"{ws[wid].get('name') or wid}: Workshop folder not found")
            continue
        live.mkdir(parents=True, exist_ok=True)
        try:
            _make_link(target, link)
            res["links"].append((f"ws:{wid}", "linked"))
        except OSError as e:
            res["skipped"].append(f"{ws[wid].get('name') or wid}: could not link ({e.strerror or e})")
    if ws or subscribed_off(root):
        try:
            set_subscribed_off(root, pick)
        except (OSError, ValueError) as e:
            res["skipped"].append(f"config.ini: {e}")
    res["subscribed"] = "off" if pick else "on"


def apply(game_root, mods, enabled):
    """Make the game see exactly the mods in `enabled`. Local mods: move the others' folders to the parked folder and
    the enabled ones back (only folders directly inside those two folders, never overwriting). Workshop items: see
    _apply_workshop. -> {"on", "off": [local ids], "moved": [(id, to)], "skipped": [why], "workshop_on",
    "workshop_off": [ids], "links": [(id, "linked"|"removed")], "subscribed": "on"|"off"}"""
    if not game_root:
        raise ValueError("The game folder is not set.")
    root = Path(game_root)
    live, parked = root.joinpath(*LOCAL), root.joinpath(*PARKED)
    want = set(enabled)
    res = {"on": [], "off": [], "moved": [], "skipped": [], "workshop_on": [], "workshop_off": [], "links": [],
           "subscribed": "on"}
    _apply_workshop(root, live, mods, want, res)
    for mid, m in sorted(mods.items()):
        if not mid.startswith("local:"):
            continue
        name = mid.split(":", 1)[1]
        here = Path(m.get("root") or "")
        if not _SAFE_NAME.match(name) or name in (".", "..") or here.name != name or \
                os.path.normcase(str(here.parent)) not in (os.path.normcase(str(live)), os.path.normcase(str(parked))):
            res["skipped"].append(f"{name}: not in workshop_wip")
            continue
        on = mid in want
        res["on" if on else "off"].append(mid)
        dest = (live if on else parked) / name
        if os.path.normcase(str(here)) == os.path.normcase(str(dest)):
            continue
        if dest.exists():
            res["skipped"].append(f"{name}: {dest} already exists")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            here.rename(dest)
        except OSError as e:   # a file in it is open (the game is running?): leave it where it is and say so
            res["skipped"].append(f"{name}: could not move ({e.strerror or e})")
            continue
        res["moved"].append((mid, "on" if on else "off"))
    return res
