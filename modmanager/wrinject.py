"""Workers & Resources: start Speed256x (a fast-forward mod DLL) without any third-party loader.

Off unless the user puts Speed256x.dll in <app config>/wrsr/speed256x/ (a fixed folder; never a Workshop folder).
After Play, a background thread waits for SOVIET64.exe (started after Play, inside the game folder), waits for its
window, loads the DLL into it (LoadLibraryW in a remote thread), then runs the DLL's exported Speed256xAttach and
reports its exit code. Any mismatch: nothing is injected and the reason goes to the game log."""
import ctypes
import hashlib
import os
import struct
import sys
import threading
import time
from pathlib import Path

DLL_NAME = "Speed256x.dll"
EXE_NAME = "SOVIET64.exe"
EXPORT = "Speed256xAttach"
ATTACH_CODES = {0: "attached: >> now runs at Speed256x speed", 1: "unsupported game build, nothing patched",
                2: "could not hook, nothing patched", 3: "a Speed256x is already active in this game",
                4: "target is not SOVIET64.exe", 5: "game imports not ready in time, nothing patched",
                6: "bad arguments", 7: "error inside attach, nothing more done"}


def dll_path(cfg_dir):
    """The one place Ronin takes the DLL from. None = feature off."""
    p = Path(cfg_dir) / "speed256x" / DLL_NAME
    return p if p.is_file() else None


def export_rva(path, name=EXPORT):
    """RVA of an exported function in a 64-bit PE file, or None."""
    b = Path(path).read_bytes()
    if b[:2] != b"MZ":
        return None
    pe = struct.unpack_from("<I", b, 0x3C)[0]
    if b[pe:pe + 4] != b"PE\0\0" or struct.unpack_from("<H", b, pe + 24)[0] != 0x20B:
        return None
    nsec = struct.unpack_from("<H", b, pe + 6)[0]
    opt = pe + 24
    sec0 = opt + struct.unpack_from("<H", b, pe + 20)[0]
    exp_rva = struct.unpack_from("<I", b, opt + 112)[0]
    secs = [struct.unpack_from("<IIII", b, sec0 + 40 * i + 8) for i in range(nsec)]   # vsize, va, rawsize, rawptr

    def off(rva):
        for vs, va, rs, rp in secs:
            if va <= rva < va + max(vs, rs):
                return rp + rva - va
        raise ValueError("rva outside sections")
    if not exp_rva:
        return None
    e = off(exp_rva)
    nfun, nnames, afun, anames, aords = struct.unpack_from("<IIIII", b, e + 20)
    for i in range(nnames):
        n = off(struct.unpack_from("<I", b, off(anames) + 4 * i)[0])
        if b[n:b.index(b"\0", n)].decode("ascii", "replace") == name:
            ordinal = struct.unpack_from("<H", b, off(aords) + 2 * i)[0]
            return struct.unpack_from("<I", b, off(afun) + 4 * ordinal)[0] if ordinal < nfun else None
    return None


class Win:
    """The Windows calls the injector needs (ctypes). Tests replace this with a fake."""

    def __init__(self):
        from ctypes import wintypes as w
        self.w = w
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.psapi = ctypes.WinDLL("psapi", use_last_error=True)
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        k = self.k
        k.OpenProcess.restype = w.HANDLE
        k.VirtualAllocEx.restype = ctypes.c_void_p
        k.VirtualAllocEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t, w.DWORD, w.DWORD]
        k.VirtualFreeEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t, w.DWORD]
        k.WriteProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        k.CreateRemoteThread.restype = w.HANDLE
        k.CreateRemoteThread.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
        k.GetModuleHandleW.restype = ctypes.c_void_p
        k.GetProcAddress.restype = ctypes.c_void_p
        k.GetProcAddress.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        k.CloseHandle.argtypes = [w.HANDLE]
        k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        k.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
        k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
        k.GetExitCodeThread.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
        self.psapi.EnumProcessModulesEx.argtypes = [w.HANDLE, ctypes.POINTER(ctypes.c_void_p), w.DWORD, ctypes.POINTER(w.DWORD), w.DWORD]
        self.psapi.GetModuleFileNameExW.argtypes = [w.HANDLE, ctypes.c_void_p, w.LPWSTR, w.DWORD]

    def pids(self, exe_name):
        """Process ids whose exe name is exe_name (case-insensitive)."""
        class PE(ctypes.Structure):
            _fields_ = [("dwSize", self.w.DWORD), ("cntUsage", self.w.DWORD), ("th32ProcessID", self.w.DWORD),
                        ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", self.w.DWORD), ("cntThreads", self.w.DWORD),
                        ("th32ParentProcessID", self.w.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", self.w.DWORD),
                        ("szExeFile", ctypes.c_wchar * 260)]
        self.k.CreateToolhelp32Snapshot.restype = self.w.HANDLE
        snap = self.k.CreateToolhelp32Snapshot(2, 0)
        if not snap or snap == self.w.HANDLE(-1).value:
            raise OSError(f"CreateToolhelp32Snapshot failed (error {ctypes.get_last_error()})")
        out, e = [], PE()
        e.dwSize = ctypes.sizeof(PE)
        ok = self.k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() == exe_name.lower():
                out.append(e.th32ProcessID)
            ok = self.k.Process32NextW(snap, ctypes.byref(e))
        self.k.CloseHandle(snap)
        return out

    def open(self, pid):
        # CREATE_THREAD | QUERY_INFORMATION | VM_OPERATION | VM_WRITE | VM_READ | SYNCHRONIZE
        h = self.k.OpenProcess(0x0002 | 0x0400 | 0x0008 | 0x0020 | 0x0010 | 0x00100000, False, pid)
        if not h:
            raise OSError(f"OpenProcess failed (error {ctypes.get_last_error()})")
        return h

    def close(self, h):
        self.k.CloseHandle(h)

    def image_path(self, h):
        buf, n = ctypes.create_unicode_buffer(1024), self.w.DWORD(1024)
        return buf.value if self.k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""

    def created(self, h):
        """Process start time as unix seconds."""
        t = [self.w.FILETIME() for _ in range(4)]
        self.k.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
        return ((t[0].dwHighDateTime << 32) | t[0].dwLowDateTime) / 1e7 - 11644473600

    def alive(self, h):
        """True while the process runs (WAIT_TIMEOUT on a zero wait)."""
        return self.k.WaitForSingleObject(h, 0) == 0x102

    def has_window(self, pid):
        found = []
        proto = ctypes.WINFUNCTYPE(ctypes.c_bool, self.w.HWND, self.w.LPARAM)

        def cb(hwnd, _):
            p = self.w.DWORD()
            self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value == pid and self.u.IsWindowVisible(hwnd):
                found.append(hwnd)
                return False
            return True
        self.u.EnumWindows(proto(cb), 0)
        return bool(found)

    def module_base(self, h, path):
        """Base address of the module at `path` in the process, or None."""
        mods, need = (ctypes.c_void_p * 1024)(), self.w.DWORD()
        if not self.psapi.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3):
            return None
        want = os.path.normcase(os.path.abspath(path))
        buf = ctypes.create_unicode_buffer(1024)
        for m in mods[:need.value // ctypes.sizeof(ctypes.c_void_p)]:
            if m and self.psapi.GetModuleFileNameExW(h, m, buf, 1024) and os.path.normcase(buf.value) == want:
                return m
        return None

    def run_remote(self, h, addr, arg, timeout_ms):
        """Run addr(arg) in a new thread of the process; its exit code, or None on timeout."""
        t = self.k.CreateRemoteThread(h, None, 0, addr, arg, 0, None)
        if not t:
            raise OSError(f"CreateRemoteThread failed (error {ctypes.get_last_error()})")
        try:
            if self.k.WaitForSingleObject(t, timeout_ms) != 0:
                return None
            code = self.w.DWORD()
            self.k.GetExitCodeThread(t, ctypes.byref(code))
            return code.value
        finally:
            self.k.CloseHandle(t)

    def load_library(self, h, path):
        """LoadLibraryW(path) inside the process. True when the call finished (whether it loaded is checked with
        module_base: the thread exit code holds only the low 32 bits of the module handle), False on timeout."""
        data = ctypes.create_unicode_buffer(str(path))
        size = ctypes.sizeof(data)
        mem = self.k.VirtualAllocEx(h, None, size, 0x3000, 0x04)
        if not mem:
            raise OSError(f"VirtualAllocEx failed (error {ctypes.get_last_error()})")
        finished = True
        try:
            if not self.k.WriteProcessMemory(h, mem, data, size, None):
                raise OSError(f"WriteProcessMemory failed (error {ctypes.get_last_error()})")
            # kernel32 sits at the same address in every process of this boot (same bitness)
            ll = self.k.GetProcAddress(self.k.GetModuleHandleW("kernel32.dll"), b"LoadLibraryW")
            if not ll:
                raise OSError("LoadLibraryW not found in kernel32")
            finished = self.run_remote(h, ll, mem, 30000) is not None
            return finished
        finally:
            if finished:   # a thread that is still running may still read the path: leave the page then
                self.k.VirtualFreeEx(h, mem, 0, 0x8000)


def _find(win, exe_want, started_after, refused):
    """(handle, pid) of a running SOVIET64.exe from the game folder started after Play, or (None, None).
    A process that cannot be opened or read is skipped (its pid goes into `refused`), never fatal."""
    for p in win.pids(EXE_NAME):
        try:
            ph = win.open(p)
        except OSError:
            refused.add(p)
            continue
        try:
            if (win.alive(ph) and os.path.normcase(win.image_path(ph)) == exe_want
                    and win.created(ph) >= started_after - 5):
                return ph, p
        except OSError:
            refused.add(p)
        win.close(ph)
    return None, None


def inject(dll, game_root, started_after, log, win=None, wait_s=600, sleep=time.sleep):
    """Find the SOVIET64.exe started after `started_after`, wait for its window, load and attach Speed256x.
    If that process ends first (Steam restarted it, it crashed, the user quit), look again until `wait_s` is up.
    Returns a one-line result; every step goes to log(str). Never raises."""
    try:
        if sys.maxsize <= 2 ** 32:
            return _say(log, "not injected: Ronin runs on 32-bit Python, the game is 64-bit")
        rva = export_rva(dll)
        if not rva:
            return _say(log, f"not injected: {dll} has no {EXPORT} export (not a Speed256x build with standalone mode)")
        log(f"Speed256x: {dll} sha256 {sha256(dll)}")
        win = win or Win()
        exe_want = os.path.normcase(os.path.abspath(Path(game_root) / EXE_NAME))
        deadline = time.time() + wait_s
        refused, seen = set(), set()
        while time.time() < deadline:
            h, pid = _find(win, exe_want, started_after, refused)
            if h is None:
                sleep(1)
                continue
            try:
                if pid not in seen:
                    seen.add(pid)
                    log(f"Speed256x: found {EXE_NAME} pid {pid}; waiting for its window")
                while time.time() < deadline and win.alive(h) and not win.has_window(pid):
                    sleep(1)
                if not win.alive(h):
                    log(f"Speed256x: pid {pid} ended before it was ready; looking again")
                    continue
                if not win.has_window(pid):
                    return _say(log, "not injected: the game window never appeared")
                sleep(3)   # let the game finish loading its own DLLs (the DLL itself also waits up to 60 s)
                if not win.alive(h):
                    log(f"Speed256x: pid {pid} ended before it was ready; looking again")
                    continue
                if not win.load_library(h, dll):
                    return _say(log, "not injected: LoadLibrary did not finish within 30 s")
                base = win.module_base(h, dll)
                if not base:
                    return _say(log, "not injected: LoadLibrary failed inside the game "
                                     "(antivirus? see Speed256x.log next to the DLL)")
                code = win.run_remote(h, base + rva, None, 90000)
                if code is None:
                    return _say(log, "attach did not finish within 90 s")
                return _say(log, f"Speed256x attach code {code}: {ATTACH_CODES.get(code, 'unknown')}")
            finally:
                win.close(h)
        if refused:
            return _say(log, f"not injected: could not open {EXE_NAME} (pid {', '.join(map(str, sorted(refused)))}); "
                             "if the game runs as administrator, Ronin must too")
        return _say(log, f"not injected: no {EXE_NAME} from {game_root} started within {wait_s} s of Play "
                         "(a game that was already running is left alone)")
    except Exception as e:   # never take Ronin down over an optional mod
        return _say(log, f"not injected: {type(e).__name__}: {e}")


def _say(log, msg):
    msg = msg if msg.startswith("Speed256x") else "Speed256x: " + msg
    log(msg)
    return msg


def start_background(dll, game_root, log, on_done=None, started_after=None):
    """Run inject() in a daemon thread; `started_after` = when Play was pressed (default: now).
    on_done(result line) when it ends."""
    started_after = time.time() if started_after is None else started_after

    def run():
        msg = inject(dll, game_root, started_after, log)
        if on_done:
            on_done(msg)
    t = threading.Thread(target=run, daemon=True, name="speed256x-inject")
    t.start()
    return t


# ------------------------------------------------------------------ install + settings (UI)
INI_NAME = "Speed256x.ini"
SECTION = "Speed256x"
INI_BOOLS = ("turbo", "auto_stop", "stop_to_normal", "stop_month", "stop_season", "stop_year", "stop_research",
             "stop_construction", "stop_fire", "stop_disaster")
SPEEDS = (3, 5, 10, 20, 50, 100, 150, 200, 256, 300)
INI_DEFAULTS = {"speed": 256, "turbo": True, "auto_stop": True, "stop_to_normal": False, "stop_month": True,
                "stop_season": False, "stop_year": False, "stop_research": True, "stop_construction": True,
                "stop_fire": True, "stop_disaster": True}


def install_dir(cfg_dir):
    return Path(cfg_dir) / "speed256x"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_source(src):
    """The folder Install copies from: must hold a Speed256x.dll with standalone mode; never a Workshop folder."""
    src = str(src or "").strip().strip('"')
    if not src:
        raise ValueError("Pick the folder that has Speed256x.dll first (the Speed256x build's dist\\Speed256x\\plugins).")
    src = Path(src)
    if not src.is_absolute():
        raise ValueError("The Speed256x source must be a full folder path.")
    if any(p.lower() == "workshop" for p in src.parts):
        raise ValueError("Speed256x is never installed from a Steam Workshop folder.")
    dll = src / DLL_NAME
    if not dll.is_file():
        raise ValueError(f"No {DLL_NAME} in {src}. Build Speed256x (build.bat) or pick the folder that has it.")
    if not export_rva(dll):
        raise ValueError(f"{dll} has no {EXPORT} export: it is not a Speed256x build that can start without a loader.")
    return src


def install(cfg_dir, src):
    """Copy the DLL (and the INI, only when there is none yet: the user's settings are kept) into the app's folder."""
    src = check_source(src)
    dest = install_dir(cfg_dir)
    dest.mkdir(parents=True, exist_ok=True)
    tmp = dest / (DLL_NAME + ".new")
    tmp.write_bytes((src / DLL_NAME).read_bytes())
    try:
        tmp.replace(dest / DLL_NAME)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise ValueError("Could not replace Speed256x.dll: close the game first (it keeps the DLL open).")
    ini_kept = (dest / INI_NAME).is_file()
    if not ini_kept and (src / INI_NAME).is_file():
        (dest / INI_NAME).write_bytes((src / INI_NAME).read_bytes())
    return {"source": str(src), "ini_kept": ini_kept, "sha256": sha256(dest / DLL_NAME)}


def _section_lines(text):
    """(lines with their endings, index range [start, end) of the [Speed256x] section body or None)."""
    lines = text.splitlines(keepends=True)
    start = end = None
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith("[") and s.endswith("]"):
            if start is not None and end is None:
                end = i
            if s[1:-1].strip().lower() == SECTION.lower():
                start, end = i + 1, None
    if start is not None and end is None:
        end = len(lines)
    return lines, (start, end) if start is not None else None


def read_ini(path):
    """The editable keys from Speed256x.ini (defaults for missing ones)."""
    out = dict(INI_DEFAULTS)
    p = Path(path)
    if not p.is_file():
        return out
    lines, rng = _section_lines(p.read_text(encoding="utf-8", errors="replace"))
    if not rng:
        return out
    for ln in lines[rng[0]:rng[1]]:
        k, sep, v = ln.partition("=")
        k, v = k.strip().lower(), v.split(";")[0].strip().lower()
        if not sep or k not in out:
            continue
        if k == "speed":
            try:
                out[k] = max(1, min(300, int(v)))
            except ValueError:
                pass
        else:
            out[k] = v in ("1", "true", "yes", "on")
    return out


def write_ini(path, values):
    """Change only the given keys; every other byte of the file stays as it was. Missing keys go at the section end."""
    clean = {}
    for k, v in values.items():
        if k == "speed":
            if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 300:
                raise ValueError("Speed must be a whole number from 1 to 300.")
            clean[k] = str(v)
        elif k in INI_BOOLS:
            if not isinstance(v, bool):
                raise ValueError(f"'{k}' must be true or false.")
            clean[k] = "1" if v else "0"
        else:
            raise ValueError(f"Unknown Speed256x setting '{k}'.")
    p = Path(path)
    raw = p.read_bytes() if p.is_file() else b""
    text = raw.decode("utf-8", errors="surrogateescape")
    nl = "\r\n" if "\r\n" in text or not text else "\n"
    lines, rng = _section_lines(text)
    if not rng:
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += nl
        lines.append(f"[{SECTION}]{nl}")
        rng = (len(lines), len(lines))
    left = dict(clean)
    for i in range(rng[0], rng[1]):
        k, sep, rest = lines[i].partition("=")
        key = k.strip().lower()
        if sep and key in left:
            body = rest.rstrip("\r\n")
            ending = rest[len(body):]
            value_part, semi, comment = body.partition(";")
            pad = value_part[:len(value_part) - len(value_part.lstrip())]
            tail = value_part[len(value_part.rstrip()):] if semi else ""
            lines[i] = f"{k}={pad}{left.pop(key)}{tail}{semi}{comment}{ending}"
    if left:
        at = rng[1]
        while at > rng[0] and not lines[at - 1].strip():   # keep blank lines that end the section after the new keys
            at -= 1
        if at > 0 and not lines[at - 1].endswith(("\n", "\r")):
            lines[at - 1] += nl
        lines[at:at] = [f"{k}={v}{nl}" for k, v in left.items()]
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes("".join(lines).encode("utf-8", errors="surrogateescape"))
    tmp.replace(p)
    return read_ini(p)
