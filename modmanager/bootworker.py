"""Start-up helper: a few processes, each working out a share of the playsets (see `split`), so the conflict checks run
side by side on separate cores instead of one after another (Python threads cannot do that: the comparing is pure
Python and holds the GIL).

The app starts `python -I -c <RUN> <folder holding the modmanager package>` (see `start`), writes a pickled job from
GameApp.warm_job to its stdin and reads the pickled answer from its stdout; progress lines come on stderr. The worker
only reads mod files and the parse cache, it never writes anything, so it cannot race the app over a file.
"""
import os
import pickle
import subprocess
import sys
import time
from pathlib import Path

from . import scan

RUN = "import sys; sys.path.insert(0, sys.argv[1]); from modmanager.bootworker import main; main()"


def run(job, say=lambda _t: None):
    """Work out every playset in `job`; -> {results: [one summary per playset], files, trusted, entries}."""
    scan.load_cache(job["cache"])
    files, trusted, results = {}, set(), []
    for ps in job["playsets"]:
        t = time.time()
        conflicts = scan.find_conflicts(job["mods"], ps["order"], files, job["defs"], ps["vanilla"], trusted=trusted)
        results.append(scan.summarize(conflicts))
        say(f'playset "{ps["name"]}" checked ({time.time() - t:.1f} s)')
    return {"results": results, "files": files, "trusted": trusted, "entries": scan.fresh_entries()}


def main():
    job = pickle.load(sys.stdin.buffer)

    def say(text):
        sys.stderr.write(text + "\n")
        sys.stderr.flush()

    answer = run(job, say)
    pickle.dump(answer, sys.stdout.buffer, protocol=pickle.HIGHEST_PROTOCOL)
    sys.stdout.buffer.flush()


MAX_PROCS = 16   # beyond this each extra process mostly adds start-up cost and memory
MB_PER_PROC = 400   # what one worker may take (Python itself plus the parse cache and one playset's files)


def free_memory_mb():
    """Memory the PC has free right now, in MB; 0 when it cannot be found (then the core count alone decides)."""
    try:
        if sys.platform == "win32":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong), ("pt", ctypes.c_ulonglong), ("pa", ctypes.c_ulonglong),
                            ("vt", ctypes.c_ulonglong), ("va", ctypes.c_ulonglong), ("ve", ctypes.c_ulonglong)]
            s = Status()
            s.length = ctypes.sizeof(Status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
                return int(s.avail // (1024 * 1024))
        elif hasattr(os, "sysconf"):
            return int(os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // (1024 * 1024))
    except Exception:
        pass
    return 0


def worker_count():
    """How many workers at once: every core but one (the app and the browser keep that one), at least 2, at most
    MAX_PROCS, and no more than the free memory allows. `split` never makes more workers than there are playsets.
    (On an 8-core Ryzen with 33 playsets in 3 games: 1 process per game 26 s, 5-7 processes ~18 s.)"""
    n = max(2, min(MAX_PROCS, (os.cpu_count() or 2) - 1))
    mem = free_memory_mb()
    if mem:
        n = min(n, max(2, mem // MB_PER_PROC))
    return n


def split(jobs, k):
    """Spread the playsets of these jobs (one per game) over about `k` workers, a game's share in proportion to its work
    (a mod costs about the same everywhere; each playset also has a fixed cost). -> [(index into jobs, smaller job)]"""
    cost = lambda ps: len(ps["order"]) + 10
    total = sum(cost(ps) for j in jobs for ps in j["playsets"]) or 1
    out = []
    for n, j in enumerate(jobs):
        mine = sum(cost(ps) for ps in j["playsets"])
        parts = max(1, min(len(j["playsets"]), round(k * mine / total)))
        buckets, load = [[] for _ in range(parts)], [0] * parts
        for ps in sorted(j["playsets"], key=cost, reverse=True):   # biggest first, each to the least loaded worker
            i = load.index(min(load))
            buckets[i].append(ps)
            load[i] += cost(ps)
        out += [(n, {**j, "playsets": b}) for b in buckets]
    return out


def usable():
    """Workers need a real Python to start; the frozen Windows exe has none (it then checks the games one by one)."""
    return not getattr(sys, "frozen", False) and bool(sys.executable) and os.environ.get("MODMANAGER_BOOT_PROCS") != "0"


def python():
    """The interpreter for a worker: python.exe rather than pythonw.exe (which has no standard streams of its own)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").is_file():
        return str(exe.parent / "python.exe")
    return str(exe)


def start(job):
    """Start a worker for one job; returns the Popen (stdin already written and closed, so it is working)."""
    root = str(Path(__file__).resolve().parent.parent)   # the source folder, or the .pyzw file itself
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # no console window flashing up, even from python.exe
    p = subprocess.Popen([python(),"-I", "-c", RUN, root], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, creationflags=flags)
    try:
        pickle.dump(job, p.stdin, protocol=pickle.HIGHEST_PROTOCOL)
        p.stdin.close()
    except OSError:
        p.kill()
        raise
    return p
