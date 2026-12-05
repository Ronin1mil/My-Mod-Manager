"""Workers & Resources: the graphics settings of the game's own setup menu ("SETUPAPPLICATION SOVIET.exe", what Steam
starts on Play), so Ronin can start the game directly and still offer the same choices.

The menu, read from its program (2026-12, game 1.2): every choice is a key in media_soviet/config.ini, and most lists
store the position of the choice (0, 1, 2, ...). Draw distance stores metres (3000 / 4500 / 7000); anti-aliasing stores
-1 for FXAA and 0 for off. "PLAY AND SAVE" saves config.ini and starts SOVIET64.exe (DirectX 11.1) or SOVIET.exe
(DirectX 11.0). Only the keys below are changed; every other line of config.ini is kept as it is (bytes and line ends).
"""
import os
import re
import sys
from pathlib import Path

CONFIG = ("media_soviet", "config.ini")
CONFIG_DEFAULT = ("media_soviet", "config_default.ini")

# the programs the menu's Play buttons start (SOVIET32.exe, the 32-bit one, is no longer shipped)
EXES = {"SOVIET64.exe": "DirectX 11.1 (64-bit)", "SOVIET.exe": "DirectX 11.0 (64-bit)"}
DEFAULT_EXE = "SOVIET64.exe"

LANGS = ("English", "Polish", "Chinese", "ChineseTraditional", "German", "French", "Italian", "Spanish", "Russian",
         "Slovak", "Czech", "Japanese", "PortugueseBrazil", "Hungarian", "Ukrainian", "Korean", "Bulgarian", "Turkish")
LANG_LABELS = {"ChineseTraditional": "Chinese (Traditional)", "PortugueseBrazil": "Portuguese (Brazil)"}


def _choices(*labels, values=None):
    return [{"value": v, "label": l} for v, l in zip(values or range(len(labels)), labels)]


# (key, label, section, kind, choices) in the menu's order. kind: "choice" (a list), "check" (0/1)
SETTINGS = (
    ("MONITOR", "Monitor", "display", "choice", _choices("Primary", "Secondary", "Tertiary", "Fourth")),
    ("WINDOWED", "Windowed", "display", "check", None),
    ("GRAPHIC_VSYNC", "V-Sync", "display", "check", None),
    ("GRAPHIC_DRAWDISTANCE", "Draw Distance", "quality", "choice", _choices("Normal", "High", "Cinematic", values=(3000, 4500, 7000))),
    ("GRAPHIC_SHADOWDETAIL", "Shadow Quality", "quality", "choice", _choices("Off", "Normal", "High", "Cinematic", "Ultra")),
    ("GRAPHIC_SMOOTHPARTICLES", "Particles", "quality", "choice", _choices("Normal", "High")),
    ("GRAPHIC_TREEDETAIL", "Trees Detail", "quality", "choice", _choices("Normal", "High", "Cinematic")),
    ("GRAPHIC_TERRAINDETAIL", "Terrain Depth", "quality", "choice", _choices("Normal", "High", "Very High")),
    ("GRAPHIC_DOFDETAIL", "Depth of Field", "quality", "choice", _choices("Off", "On")),
    ("GRAPHIC_CLOUDSDETAIL", "Clouds Detail", "quality", "choice", _choices("Off", "Thin", "Normal", "Cinematic")),
    ("GRAPHIC_SSAO", "Ambient Occlusion", "quality", "choice", _choices("Off", "Low", "High")),
    ("GRAPHIC_GRASS", "Grass Detail", "quality", "choice", _choices("Off", "Normal", "High")),
    ("GRAPHIC_AA", "Anti-Aliasing", "quality", "choice", _choices("FXAA", "Off", values=(-1, 0))),
)
_BY_KEY = {s[0]: s for s in SETTINGS}

_LINE = re.compile(rb"^\$(INT|TEXT)[ \t]+([A-Z0-9_]+)[ \t]+([^\r\n]*)", re.M)


def config_path(game_root):
    return Path(game_root).joinpath(*CONFIG)


def _data(game_root):
    """config.ini's bytes, or config_default.ini's when the game has never been started (None if neither is there)."""
    for parts in (CONFIG, CONFIG_DEFAULT):
        p = Path(game_root).joinpath(*parts)
        if p.is_file():
            return p.read_bytes()
    return None


def parse(data):
    """{KEY: int or str} of the $INT / $TEXT lines (the first one of each key)."""
    out = {}
    for m in _LINE.finditer(data or b""):
        kind, key, val = m.group(1), m.group(2).decode("ascii"), m.group(3).decode("utf-8", "replace").strip()
        if key in out:
            continue
        if kind == b"INT":
            try:
                out[key] = int(val)
            except ValueError:
                continue
        else:
            out[key] = val
    return out


def _lang_value(name):
    return "auto" if name == "auto" else f"soviet{name}.btf"


def resolutions():
    """[(width, height)] the main display offers, biggest first (Windows only; [] elsewhere or on failure)."""
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        from ctypes import wintypes

        class DEVMODEW(ctypes.Structure):
            _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD),
                        ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD),
                        ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
                        ("dmPositionX", wintypes.LONG), ("dmPositionY", wintypes.LONG),
                        ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD),
                        ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                        ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short),
                        ("dmFormName", wintypes.WCHAR * 32), ("dmLogPixels", wintypes.WORD),
                        ("dmBitsPerPel", wintypes.DWORD), ("dmPelsWidth", wintypes.DWORD),
                        ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                        ("dmDisplayFrequency", wintypes.DWORD), ("dmICMMethod", wintypes.DWORD),
                        ("dmICMIntent", wintypes.DWORD), ("dmMediaType", wintypes.DWORD),
                        ("dmDitherType", wintypes.DWORD), ("dmReserved1", wintypes.DWORD),
                        ("dmReserved2", wintypes.DWORD), ("dmPanningWidth", wintypes.DWORD),
                        ("dmPanningHeight", wintypes.DWORD)]

        enum = ctypes.windll.user32.EnumDisplaySettingsW
        seen, i = set(), 0
        while i < 2000:
            dm = DEVMODEW()
            dm.dmSize = ctypes.sizeof(DEVMODEW)
            if not enum(None, i, ctypes.byref(dm)):
                break
            if dm.dmBitsPerPel >= 24 and dm.dmPelsWidth >= 800 and dm.dmPelsHeight >= 600:
                seen.add((int(dm.dmPelsWidth), int(dm.dmPelsHeight)))
            i += 1
        return sorted(seen, key=lambda r: (r[0] * r[1], r[0]), reverse=True)
    except Exception:
        return []


def read(game_root, exe=DEFAULT_EXE):
    """What the dialog shows: every setting with its choices and current value, the resolution and language lists."""
    data = _data(game_root)
    if data is None:
        raise ValueError("media_soviet/config.ini is missing: is the game folder right?")
    cur = parse(data)
    settings = []
    for key, label, section, kind, choices in SETTINGS:
        s = {"key": key, "label": label, "section": section, "kind": kind, "value": cur.get(key)}
        if choices:
            s["choices"] = list(choices)
            if s["value"] is not None and all(c["value"] != s["value"] for c in choices):
                s["choices"] = s["choices"] + [{"value": s["value"], "label": f"Custom ({s['value']})"}]
        settings.append(s)
    res = [f"{w}x{h}" for w, h in resolutions()]
    now = f"{cur.get('RESOLUTIONX', 1920)}x{cur.get('RESOLUTIONY', 1080)}"
    if now not in res:
        res.insert(0, now)
    lang = cur.get("LANGUAGE2", "auto")
    langs = [{"value": "auto", "label": "Auto-detect"}] + [
        {"value": _lang_value(n), "label": LANG_LABELS.get(n, n)} for n in LANGS]
    if all(l["value"] != lang for l in langs):
        langs.append({"value": lang, "label": lang})
    root = Path(game_root)
    return {"settings": settings, "resolution": now, "resolutions": res, "language": lang, "languages": langs,
            "exe": exe if exe in EXES else DEFAULT_EXE,
            "exes": [{"value": e, "label": l, "found": (root / e).is_file()} for e, l in EXES.items()],
            "file": str(config_path(game_root)), "made": not config_path(game_root).is_file()}


def _clean(values):
    """{KEY: bytes} to write, checked against the menu's own choices."""
    if not isinstance(values, dict):
        raise ValueError("'values' must be an object.")
    out = {}
    for key, v in values.items():
        if key == "RESOLUTION":
            m = re.fullmatch(r"(\d{3,5})x(\d{3,5})", str(v))
            if not m or not (640 <= int(m.group(1)) <= 16384 and 480 <= int(m.group(2)) <= 16384):
                raise ValueError(f"'{v}' is not a screen size like 1920x1080.")
            out["RESOLUTIONX"], out["RESOLUTIONY"] = m.group(1).encode(), m.group(2).encode()
            continue
        if key == "LANGUAGE2":
            if v != "auto" and v not in {_lang_value(n) for n in LANGS}:
                raise ValueError(f"Unknown language '{v}'.")
            out[key] = str(v).encode()
            continue
        s = _BY_KEY.get(key)
        if not s:
            raise ValueError(f"Unknown setting '{key}'.")
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError(f"'{key}' must be a whole number.")
        ok = {0, 1} if s[3] == "check" else {c["value"] for c in s[4]}
        if v not in ok:
            raise ValueError(f"{s[1]}: {v} is not one of the menu's choices.")
        out[key] = str(v).encode()
    return out


def write(game_root, values):
    """Change the given settings in config.ini (made from config_default.ini if the game never started). Every other
    line stays exactly as it was. -> the keys whose value changed."""
    want = _clean(values)
    p = config_path(game_root)
    data = _data(game_root)
    if data is None:
        raise ValueError("media_soviet/config.ini is missing: is the game folder right?")
    nl = b"\r\n" if b"\r\n" in data else b"\n"
    changed = []
    for key, val in want.items():
        kind = b"TEXT" if key == "LANGUAGE2" else b"INT"
        m = re.search(rb"^\$(?:INT|TEXT)[ \t]+" + re.escape(key.encode()) + rb"[ \t]+([^\r\n]*)", data, re.M)
        if m:
            if m.group(1).strip() == val:
                continue
            data = data[:m.start(1)] + val + data[m.end(1):]
        else:
            end = re.search(rb"^\$END", data, re.M)
            line = b"$" + kind + b" " + key.encode() + b" " + val + nl
            data = data[:end.start()] + line + data[end.start():] if end else data.rstrip(b"\r\n") + nl + line
        changed.append(key)
    if changed or not p.is_file():
        tmp = p.with_name(p.name + ".ronin-tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)
    return changed
