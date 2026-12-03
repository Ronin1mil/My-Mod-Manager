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


def run(job, say=lambda _t: None, state=None):
    """Work out every playset in `job`; -> {results: [one summary per playset], files, trusted, entries, seconds}.
    `state` (a worker that answers several jobs) keeps the file listings and the checked files between them and sends
    back only what is new since its last answer."""
    scan.load_cache(job["cache"])
    st = state if state is not None else {"files": {}, "trusted": set(), "sent_files": set(), "sent_trusted": set()}
    files, trusted, results, seconds = st["files"], st["trusted"], [], []
    for ps in job["playsets"]:
        t = time.time()
        conflicts = scan.find_conflicts(job["mods"], ps["order"], files, job["defs"], ps["vanilla"], trusted=trusted)
        results.append(scan.summarize(conflicts))
        seconds.append(time.time() - t)
        say(f'playset "{ps["name"]}" checked ({seconds[-1]:.1f} s)')
    if state is None:
        fresh = scan.fresh_entries()
        return {"results": results, "files": files, "trusted": trusted, "entries": fresh, "roots": scan.roots_of(fresh), "seconds": seconds,
                "phases": scan.take_phases()}
    new_files = {k: v for k, v in files.items() if k not in st["sent_files"]}
    new_trusted = trusted - st["sent_trusted"]
    st["sent_files"].update(new_files)
    st["sent_trusted"].update(new_trusted)
    fresh = scan.take_fresh()
    return {"results": results, "files": new_files, "trusted": new_trusted, "entries": fresh, "roots": scan.roots_of(fresh),
            "seconds": seconds, "phases": scan.take_phases()}


def main():
    """Answer jobs one after another until the app closes our input (the cache is read once, not once per job)."""
    def say(text):
        sys.stderr.write(text + "\n")
        sys.stderr.flush()

    state = {"files": {}, "trusted": set(), "sent_files": set(), "sent_trusted": set()}
    while True:
        try:
            job = pickle.load(sys.stdin.buffer)
        except EOFError:
            break
        answer = run(job, say, state)
        pickle.dump(answer, sys.stdout.buffer, protocol=pickle.HIGHEST_PROTOCOL)
        sys.stdout.buffer.flush()
    # Leave now: a normal exit would free the millions of cached keys one by one (seconds, with the app waiting for it).
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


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
    """How many workers at once: a quarter more than the real cores when the PC has hyper-threads (each core then runs two),
    else every real core but one; at least 2, at most MAX_PROCS, and no more than the free memory allows. `split` never
    makes more workers than there are playsets. Measured on an 8-core / 16-thread Ryzen, 4 games, 76 playsets, median of
    3 starts: 1 worker 16.1 s, 4: 6.3 s, 7: 4.8 s, 8: 4.4 s, 10: 4.1 s, and 11 to 16 no faster (3.8-4.3 s, only more load).
    MODMANAGER_BOOT_WORKERS=<n> sets the number (1 to MAX_PROCS) and skips the memory check: for timing it."""
    try:
        forced = int(os.environ.get("MODMANAGER_BOOT_WORKERS", ""))
    except ValueError:
        forced = 0
    if forced > 0:
        return min(MAX_PROCS, forced)
    cores = scan.physical_cores()
    n = cores + cores // 4 if (os.cpu_count() or cores) > cores else cores - 1
    n = max(2, min(MAX_PROCS, n))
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


def start(job=None):
    """Start a worker. With a job, it is written and stdin closed (the worker answers it and ends); without one, the
    worker waits for jobs sent with `send` and ends when stdin is closed."""
    root = str(Path(__file__).resolve().parent.parent)   # the source folder, or the .pyzw file itself
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # no console window flashing up, even from python.exe
    p = subprocess.Popen([python(), "-I", "-c", RUN, root], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, creationflags=flags)
    if job is not None:
        try:
            send(p, job)
            p.stdin.close()
        except OSError:
            p.kill()
            raise
    return p


def send(p, job):
    pickle.dump(job, p.stdin, protocol=pickle.HIGHEST_PROTOCOL)
    p.stdin.flush()


def times_file(cache_file):
    """Where the seconds each playset took last time are kept (a few KB), so the slowest go first next time."""
    return Path(str(cache_file)).with_name("boot-times.json")


def order_tasks(tasks, known):
    """Slowest first (the biggest pieces first keeps every worker busy to the end). `known` = {task name: seconds from
    the last start}; a playset not seen before is guessed from its mod count, scaled to the ones that are known."""
    ratios = [known[t["name"]] / t["size"] for t in tasks if t["name"] in known and t["size"]]
    scale = sum(ratios) / len(ratios) if ratios else 0.02
    return sorted(tasks, key=lambda t: known.get(t["name"], t["size"] * scale), reverse=True)
