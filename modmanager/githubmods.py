"""GitHub as a source for local mods (docs/27-github-mods.md).

A public repository on github.com can be added as a local mod: it is downloaded into the game's `mod` folder like any
other local mod and remembered in `github-mods.json` (the game's data folder), so the Library can show where it came from
and the update check can compare the installed commit with the newest one on the branch.

How the files arrive:
  * `git` on the PC: `git clone --depth 1` once, then `git fetch --depth 1` and a hard reset for every update. Small and
    incremental. The previous commit is kept under `refs/ronin/previous` for the one-step Undo.
  * no `git`: the repository's zipball (api.github.com redirects to codeload.github.com), streamed to disk with a size cap
    and unpacked with the same rules as every other archive (install.extract_zip). The previous copy is kept in the app's
    own backup folder for the one-step Undo.

Network rules (docs/07-security.md, rule 7): only on a button the user pressed; HTTPS; hosts api.github.com and github.com
(git) and codeload.github.com (zipball redirect, this feature only); a token is read from MODMANAGER_GITHUB_TOKEN and sent
to api.github.com only. Only public repositories. Git runs from an argument list, never a shell, with its credential
helpers and prompts switched off and every protocol but https refused.

Never touched: Workshop folders. The repository's files are never bundled with the app or put into exports.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import install, update
from .descriptor import parse_metadata
from .scan import looks_like_mod

API = update.API
ZIP_HOSTS = ("api.github.com", "codeload.github.com")
MAX_ZIP = 3 * 1024**3            # a zipball bigger than this is refused (Tech & Res is about 1.2 GB)
MAX_FILES = 100000               # files in a repository
BIG_REPO_MB = 500                # the lookup warns above this size (GitHub's figure includes history)
GIT_TIMEOUT = 30 * 60            # a clone or fetch that takes longer than this is ended
QUICK_TIMEOUT = 120              # git commands that do not use the network
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})\Z")
REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}\Z")
BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/+-]{0,99}\Z")
SHA_RE = re.compile(r"^[0-9a-f]{40}\Z")
TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+/-]{0,99}\Z")
URL_RE = re.compile(r"^(?:https://)?(?:www\.)?github\.com/([^/\s?#]+)/([^/\s?#]+)(?:/tree/([^\s?#]+?))?/?(?:[?#].*)?$", re.I)
SHORT_RE = re.compile(r"^([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)$")
PREVIOUS_REF = "refs/ronin/previous"
STAGES = {"Counting objects": (0, 3), "Compressing objects": (3, 6), "Receiving objects": (6, 80), "Resolving deltas": (80, 88),
          "Updating files": (88, 99), "Checking out files": (88, 99)}
PROGRESS_RE = re.compile(r"(?:remote: )?([A-Za-z ]+):\s+(\d+)%")


class GitHubError(ValueError):
    """Something about GitHub or the repository, in words for the page."""


class Cancelled(Exception):
    pass


class Dirty(ValueError):
    """The mod's folder has files changed by hand: an update would overwrite them. Carries the first few names."""

    def __init__(self, files):
        self.files = files
        super().__init__(f"{len(files)} file{'s' if len(files) != 1 else ''} in this mod's folder {'were' if len(files) != 1 else 'was'} changed here "
                         "(for example " + ", ".join(files[:3]) + "). Updating would overwrite them.")


# ---- pure helpers ----
def valid_branch(b):
    b = str(b or "")
    if not BRANCH_RE.match(b) or ".." in b or "//" in b or b.endswith(("/", ".")) or "@{" in b:
        return False
    return not any(p.startswith(".") or p.endswith(".lock") for p in b.split("/"))


def parse_repo(text, branch=""):
    """'https://github.com/owner/repo', '.../tree/branch', 'github.com/owner/repo.git' or 'owner/repo' -> (owner, repo, branch).
    Strict: nothing but github.com, letters/digits/-._ in the names. `branch` ('' = the repository's default) wins over the
    one in a /tree/ link."""
    t = str(text or "").strip()
    if not t or len(t) > 300:
        raise GitHubError("Paste the repository's address, for example https://github.com/owner/repo")
    m = URL_RE.match(t) or SHORT_RE.match(t)
    if not m:
        raise GitHubError("That is not a github.com repository address. Use https://github.com/owner/repo (or owner/repo).")
    owner, repo = m.group(1), m.group(2)
    tree = m.group(3) if m.re is URL_RE else None
    if repo.lower().endswith(".git"):
        repo = repo[:-4]
    if not OWNER_RE.match(owner) or not REPO_RE.match(repo) or repo in (".", ".."):
        raise GitHubError("That does not look like a GitHub owner and repository name.")
    b = str(branch or "").strip() or (urllib.parse.unquote(tree) if tree else "")
    if b and not valid_branch(b):
        raise GitHubError("That branch name is not allowed (letters, digits and . _ - / + only).")
    return owner, repo, b


def clone_url(owner, repo):
    return f"https://github.com/{owner}/{repo}.git"


def folder_ok(n):
    """A folder name for the mod folder: the usual rule, and not a name Windows reserves (con, nul, com1...)."""
    return n.isprintable() and bool(install.FOLDER_OK.match(n)) and n.split(".")[0].strip().lower() not in install.RESERVED


def folder_for(repo):
    n = re.sub(r"[^A-Za-z0-9 _.\-]+", "_", repo).strip(" .") or "github-mod"
    return n if folder_ok(n) else "gh_" + n[:70]


def first_line(text, n=120):
    """The first line of a commit message, cut to a length that fits a row (with an ellipsis when cut)."""
    line = (str(text or "").strip().splitlines() or [""])[0].strip()
    return line if len(line) <= n else line[:n - 1].rstrip() + "\u2026"


def open_url(owner, repo, sha=None, tag=None):
    """The page "Open on GitHub" opens: always https://github.com/<owner>/<repo>/..., built from the validated names, a validated
    release tag or a 40-hex commit id; never an address that GitHub's answer contained."""
    base = f"https://github.com/{owner}/{repo}"
    if tag and TAG_RE.match(str(tag)) and ".." not in str(tag):
        return f"{base}/releases/tag/{urllib.parse.quote(str(tag), safe='/')}"
    if sha and SHA_RE.match(str(sha)):
        return f"{base}/commit/{sha}"
    return base


def _iso(text):
    """A GitHub or git date as 'YYYY-MM-DDTHH:MM:SSZ' (UTC); what cannot be read is kept as it is."""
    s = str(text or "").strip()
    try:
        d = datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)
        return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return s[:30]


def _sound(rec):
    """A record read from the file is only used when its fields are what this module wrote (the file may have been edited)."""
    return (isinstance(rec, dict) and OWNER_RE.match(str(rec.get("owner", ""))) and REPO_RE.match(str(rec.get("repo", "")))
            and valid_branch(rec.get("branch")) and SHA_RE.match(str(rec.get("commit", ""))) and rec.get("method", "git") in ("git", "zip"))


def _esc(s):
    return str(s).replace("\\", "/").replace('"', "'")


def scan_tree(root):
    """(files, programs): how many files, and the first few that are programs or scripts (install.BLOCKED_EXT). `.git` is not looked at."""
    n, bad = 0, []
    for dirpath, dirs, files in os.walk(root):
        if os.path.normcase(dirpath) == os.path.normcase(str(root)):
            dirs[:] = [d for d in dirs if d != ".git"]
        for f in files:
            n += 1
            if os.path.splitext(f)[1].lower() in install.BLOCKED_EXT and len(bad) < 5:
                bad.append(os.path.relpath(os.path.join(dirpath, f), root).replace("\\", "/"))
        if n > MAX_FILES:
            raise GitHubError("The repository has far too many files to be a mod.")
    return n, bad


def _rmtree(path):
    """Remove a folder this module made (staging, a refused copy). Git's pack files are read-only on Windows."""
    def fix(func, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass
    shutil.rmtree(path, onerror=fix)


def find_git():
    """The git program, or None."""
    g = shutil.which("git")
    if g:
        return g
    if os.name == "nt":
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env)
            for rel in (r"Git\cmd\git.exe", r"Programs\Git\cmd\git.exe"):
                if base and (Path(base) / rel).is_file():
                    return str(Path(base) / rel)
    return None


def _kill_tree(proc):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=20, creationflags=NO_WINDOW)
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


class _SameHostsOnly(urllib.request.HTTPRedirectHandler):
    """A redirect may only go to https on the zipball hosts, and the token never goes with it to another host."""
    max_redirections = 4

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        if u.scheme != "https" or u.hostname not in ZIP_HOSTS:
            raise GitHubError("GitHub sent the download somewhere unexpected; it was not followed.")
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and u.hostname != "api.github.com":
            new.headers.pop("Authorization", None)
            new.unredirected_hdrs.pop("Authorization", None)
        return new


def default_download(url, dest, token=None, max_bytes=MAX_ZIP, progress=None, cancelled=lambda: False, opener=None):
    """Stream a zipball to `dest` (a file path). Hosts, redirects and size are checked; the real byte count is what is capped."""
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or u.hostname not in ZIP_HOSTS:
        raise GitHubError("Downloads are limited to https://api.github.com and https://codeload.github.com")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "modmanager-github-mod", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    opener = opener or urllib.request.build_opener(_SameHostsOnly)
    try:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=30) as r:
            total = int(r.headers.get("Content-Length") or 0)
            if total > max_bytes:
                raise GitHubError(f"The download is {total // 1024**2} MB, more than the {max_bytes // 1024**2} MB this app accepts.")
            got = 0
            with open(dest, "wb") as f:
                while True:
                    chunk = r.read(1024 * 256)
                    if not chunk:
                        break
                    got += len(chunk)
                    if got > max_bytes:
                        raise GitHubError(f"The download is bigger than the {max_bytes // 1024**2} MB this app accepts.")
                    if cancelled():
                        raise Cancelled()
                    f.write(chunk)
                    if progress and total:
                        progress(got * 100 // total)
    except urllib.error.HTTPError as e:
        raise GitHubError(f"GitHub answered HTTP {e.code} for the download.")
    except (urllib.error.URLError, OSError, TimeoutError):
        raise GitHubError("Could not download from GitHub. Check your internet connection.")


class GitHubMods:
    """The GitHub mods of one game. `cfg` is the game's data folder, `user_dir` a function giving its user folder (the mod
    folder is <user>/mod). Tests inject `fetch` (like update.default_fetch), `download`, `git` (a path, or None for no git),
    `protocols` and `url_for` (a local repository standing in for github.com)."""

    def __init__(self, cfg, user_dir, fetch=None, download=None, git="auto", protocols=("https",), url_for=clone_url, now=time.time):
        self.cfg = Path(cfg)
        self.user_dir = user_dir
        self.token = os.environ.get("MODMANAGER_GITHUB_TOKEN") or None
        self.fetch = fetch or (lambda u: update.default_fetch(u, self.token))
        self.download = download or (lambda url, dest, **kw: default_download(url, dest, self.token, **kw))
        self.git = find_git() if git == "auto" else git
        self.protocols = tuple(protocols)
        self.url_for = url_for
        self.now = now
        self.path = self.cfg / "github-mods.json"
        self.lock = threading.RLock()       # the record file
        self.jobs_lock = threading.Lock()
        self.job = None
        self.proc = None
        self._n = 0

    # ---- the record ----
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8-sig"))
            if isinstance(d, dict) and isinstance(d.get("mods"), dict):
                return d
        except (OSError, ValueError):
            pass
        return {"mods": {}}

    def _save(self, d):
        tmp = self.path.with_suffix(f".{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def records(self):
        with self.lock:
            return {k: v for k, v in self._load()["mods"].items() if install.FOLDER_OK.match(k) and _sound(v)}

    def _put(self, folder, rec):
        with self.lock:
            d = self._load()
            d["mods"][folder] = rec
            self._save(d)

    def prune_missing(self):
        """Forget records whose mod folder was deleted by hand (and the .mod stub this app wrote for it), so the repository can be
        added again. A folder that is there is never touched."""
        try:
            mod_dir = self.mod_dir()
        except GitHubError:
            return
        for folder in list(self.records()):
            if not (mod_dir / folder).exists():
                self.forget(folder)
                try:
                    (mod_dir / f"{folder}.mod").unlink()
                except OSError:
                    pass

    def _merge(self, folder, fields):
        """Change fields of a record as it is in the file now (a check or a skip may have written to it since it was read)."""
        with self.lock:
            d = self._load()
            if folder in d["mods"] and isinstance(d["mods"][folder], dict):
                d["mods"][folder].update(fields)
                self._save(d)

    def forget(self, folder):
        """Stop tracking a mod (its files are not touched). True when it was tracked."""
        with self.lock:
            d = self._load()
            if folder not in d["mods"]:
                return False
            del d["mods"][folder]
            self._save(d)
            return True

    def _rec(self, mod_id):
        folder = str(mod_id).split(":", 1)[1] if str(mod_id).startswith("local:") else ""
        rec = self.records().get(folder)
        if not rec:
            raise GitHubError("That mod does not come from GitHub (or is no longer tracked).")
        return folder, rec

    def mod_dir(self):
        u = self.user_dir()
        if not u:
            raise GitHubError("This game's user folder was not found, so there is no mod folder to put a mod in. Set it in Settings -> Game folders.")
        return Path(u) / "mod"

    # ---- asking GitHub ----
    def _get(self, path):
        try:
            return self.fetch(f"{API}{path}")
        except (urllib.error.URLError, OSError, TimeoutError):
            raise GitHubError("Could not reach GitHub. Check your internet connection.")
        except ValueError as e:
            raise GitHubError(str(e))

    def _api(self, path):
        status, data = self._get(path)
        if status == 404:
            raise GitHubError("GitHub has no such repository or branch (or it is private; only public ones work here).")
        if status in (403, 429):
            raise GitHubError("GitHub's request limit is used up (60 an hour without a token). Try again later.")
        if status != 200 or not isinstance(data, dict):
            raise GitHubError(f"GitHub answered HTTP {status}.")
        return data

    def newest_commit(self, owner, repo, branch):
        c = self._api(f"/repos/{owner}/{repo}/commits/{urllib.parse.quote(branch, safe='/')}")
        sha = str(c.get("sha") or "")
        info = c.get("commit") if isinstance(c.get("commit"), dict) else {}
        who = info.get("committer") if isinstance(info.get("committer"), dict) else {}
        if not SHA_RE.match(sha):
            raise GitHubError("GitHub's answer about the newest commit was not understood.")
        return {"sha": sha, "date": _iso(who.get("date")), "message": first_line(info.get("message"))}

    def release_info(self, owner, repo):
        """The newest release of the repository or, when it has none, its newest tag: {tag, name, date, kind} or None.
        Never raises: this is extra information, and a repository without releases (Tech & Res) is normal."""
        try:
            st, d = self._get(f"/repos/{owner}/{repo}/releases/latest")
            if st == 200 and isinstance(d, dict) and TAG_RE.match(str(d.get("tag_name") or "")):
                return {"tag": d["tag_name"], "name": first_line(d.get("name"), 100), "date": _iso(d.get("published_at")), "kind": "release"}
            if st == 404:
                st, d = self._get(f"/repos/{owner}/{repo}/tags?per_page=1")
                if st == 200 and isinstance(d, list) and d and isinstance(d[0], dict) and TAG_RE.match(str(d[0].get("name") or "")):
                    return {"tag": d[0]["name"], "name": "", "date": "", "kind": "tag"}
        except GitHubError:
            pass
        return None

    def lookup(self, text, branch=""):
        """What is at this address: the repository, its branch and newest commit, how big it is, and how it would be downloaded.
        One or two requests to api.github.com. Nothing is downloaded."""
        owner, repo, b = parse_repo(text, branch)
        r = self._api(f"/repos/{owner}/{repo}")
        if r.get("private"):
            raise GitHubError("That repository is private. Only public repositories can be added.")
        o = r.get("owner") if isinstance(r.get("owner"), dict) else {}
        owner2, repo2 = str(o.get("login") or owner), str(r.get("name") or repo)
        if not OWNER_RE.match(owner2) or not REPO_RE.match(repo2):
            raise GitHubError("GitHub's answer about the repository was not understood.")
        default = str(r.get("default_branch") or "")
        b = b or default
        if not valid_branch(b):
            raise GitHubError("GitHub did not name a usable branch.")
        c = self.newest_commit(owner2, repo2, b)
        lic = r.get("license") if isinstance(r.get("license"), dict) else {}
        size_mb = round(int(r.get("size") or 0) / 1024)
        tracked = [k for k, v in self.records().items() if v.get("owner", "").lower() == owner2.lower() and v.get("repo", "").lower() == repo2.lower()
                   and v.get("branch") == b]
        self.prune_missing()
        tracked = [k for k in tracked if k in self.records()]
        notes = []
        if not lic.get("spdx_id"):
            notes.append("This repository has no license file: the author has not said you may copy it. It is downloaded to this PC only, "
                         "never shared or bundled by this app.")
        if r.get("archived"):
            notes.append("The repository is archived: the author no longer updates it.")
        if size_mb > BIG_REPO_MB and not self.git:
            notes.append(f"This is a big repository (about {size_mb} MB with its history) and Git was not found on this PC, "
                         "so the whole branch is downloaded as one archive every time it updates. Installing Git makes updates small.")
        return {"owner": owner2, "repo": repo2, "url": f"https://github.com/{owner2}/{repo2}", "branch": b, "default_branch": default,
                "description": str(r.get("description") or "")[:200], "size_mb": size_mb, "license": str(lic.get("spdx_id") or ""),
                "archived": bool(r.get("archived")), "commit": c, "method": "git" if self.git else "zip", "folder": folder_for(repo2),
                "tracked": tracked, "notes": notes}

    # ---- checking for updates (the Check mod updates button) ----
    def check(self, mods):
        """One item per GitHub mod that is installed: {id, name, kind: 'github', status: update|current|unknown, local, remote, ...}.
        A failure for one mod is that item's `error`, never an exception."""
        out, asked = [], {}
        for folder, rec in sorted(self.records().items()):
            mid, m = f"local:{folder}", mods.get(f"local:{folder}")
            if not m or not m.get("exists"):
                continue
            key = (rec["owner"], rec["repo"], rec["branch"])
            item = {"id": mid, "name": m["name"], "kind": "github", "repo": f"{rec['owner']}/{rec['repo']}", "branch": rec["branch"],
                    "local": rec["commit"], "local_date": rec.get("date", ""), "remote": None, "remote_date": "", "message": "", "status": "unknown",
                    "error": "", "release": None, "open_url": open_url(rec["owner"], rec["repo"]), "skipped": rec.get("skipped") or None}
            try:
                if key not in asked:
                    c = self.newest_commit(*key)
                    asked[key] = (c, self.release_info(rec["owner"], rec["repo"]))
                c, rel = asked[key]
                skip = (rec.get("skipped") or {}).get("commit")
                status = "current" if c["sha"] == rec["commit"] else "skipped" if c["sha"] == skip else "update"
                item.update(remote=c["sha"], remote_date=c["date"], message=c["message"], status=status, release=rel,
                            open_url=open_url(rec["owner"], rec["repo"], c["sha"], rel and rel["tag"]) if status != "current" else item["open_url"])
                fields = {"checked": int(self.now()), "latest": {"commit": c["sha"], "date": c["date"], "message": c["message"], "release": rel}}
                if skip and status != "skipped":
                    fields["skipped"] = None   # a different newest commit (or the same as installed): the old choice no longer applies
                    item["skipped"] = None
                self._merge(folder, fields)
            except GitHubError as e:
                item["error"] = str(e)
            out.append(item)
        return out

    def skip(self, mod_id, commit):
        """Do not offer this version again: `commit` must be the newest one a check found. A newer commit offers itself again."""
        folder, rec = self._rec(mod_id)
        latest = rec.get("latest") or {}
        if not latest.get("commit") or latest["commit"] != str(commit) or latest["commit"] == rec["commit"]:
            raise GitHubError("There is no newer version to skip. Press Check mod updates first.")
        self._merge(folder, {"skipped": {"commit": latest["commit"], "date": latest.get("date", ""), "message": latest.get("message", "")}})

    def unskip(self, mod_id):
        folder, rec = self._rec(mod_id)
        self._merge(folder, {"skipped": None})

    # ---- the page's view ----
    def summary(self, mods):
        """For GET state: {git, mods: {mod id: record}, swaps: [{from, from_name, from_source, to, to_name}], job}."""
        recs, out, swaps = self.records(), {}, []
        for folder, rec in recs.items():
            mid, m = f"local:{folder}", mods.get(f"local:{folder}")
            latest = rec.get("latest") or {}
            skipped = rec.get("skipped") or None
            differs = bool(latest.get("commit") and latest["commit"] != rec["commit"])
            rel = latest.get("release") if isinstance(latest.get("release"), dict) else None
            out[mid] = {"skipped": skipped, "release": rel,
                        "open_url": open_url(rec["owner"], rec["repo"], latest.get("commit"), rel and rel.get("tag")) if differs else open_url(rec["owner"], rec["repo"]),
                        "repo": f"{rec['owner']}/{rec['repo']}", "url": f"https://github.com/{rec['owner']}/{rec['repo']}", "branch": rec["branch"],
                        "commit": rec["commit"], "date": rec.get("date", ""), "message": rec.get("message", ""), "method": rec.get("method", "git"),
                        "added": rec.get("added", 0), "checked": rec.get("checked", 0), "exists": bool(m and m.get("exists")),
                        "newer": differs and latest["commit"] != (skipped or {}).get("commit"), "latest": latest,
                        "can_undo": bool(rec.get("previous")), "previous": rec.get("previous")}
            if m and m.get("exists") and m.get("meta_id"):
                for o in mods.values():
                    if o["id"] != mid and o.get("meta_id") == m["meta_id"] and o.get("exists"):
                        swaps.append({"from": o["id"], "from_name": o["name"], "from_source": o["source"], "to": mid, "to_name": m["name"], "meta_id": m["meta_id"]})
        return {"git": bool(self.git), "mods": out, "swaps": swaps, "job": self.status()}

    # ---- jobs: one at a time ----
    def status(self):
        j = self.job
        if not j:
            return None
        end = j["finished"] or time.time()
        return {**{k: j[k] for k in ("id", "kind", "label", "state", "percent", "stage", "error", "result")}, "elapsed": round(end - j["started"])}

    def busy(self):
        return bool(self.job and self.job["state"] == "running")

    def _start(self, kind, label, fn, on_done=None):
        with self.jobs_lock:
            if self.busy():
                raise GitHubError("Another GitHub download is still running. Wait for it to finish, or cancel it.")
            self._n += 1
            job = self.job = {"id": self._n, "kind": kind, "label": label, "state": "running", "percent": 0, "stage": "Starting", "error": "",
                              "result": None, "started": time.time(), "finished": 0, "cancel": False}
        threading.Thread(target=self._run, args=(job, fn, on_done), daemon=True, name="github-mod").start()
        return self.status()

    def _run(self, job, fn, on_done):
        outcome = "failed"
        try:
            job["result"] = fn(job)
            outcome, job["percent"] = "done", 100
        except Cancelled:
            outcome = "cancelled"
        except Exception as e:
            job["error"] = (str(e) if isinstance(e, (ValueError, OSError)) else f"{type(e).__name__}: {e}")[:400]
        finally:
            self.proc = None
            job["finished"] = time.time()
            if on_done:   # the rescan: the job counts as done only once the mod list shows the change
                try:
                    on_done(job)
                except Exception as e:
                    job["error"] = job["error"] or f"The files are in place, but the app could not finish: {e}"[:300]
            job["state"] = outcome

    def cancel(self):
        with self.jobs_lock:
            job, proc = self.job, self.proc
            if not job or job["state"] != "running":
                return self.status()
            job["cancel"] = True
        if proc is not None:
            _kill_tree(proc)
        return self.status()

    def _check_cancel(self, job):
        if job["cancel"]:
            raise Cancelled()

    # ---- git ----
    def _argv(self, args):
        if not self.git:
            raise GitHubError("Git was not found on this PC.")
        cfg = ["-c", "core.autocrlf=false", "-c", "core.symlinks=false", "-c", "core.longpaths=true", "-c", "credential.helper=",
               "-c", "gc.autoDetach=false", "-c", "protocol.allow=never"]
        for p in self.protocols:
            cfg += ["-c", f"protocol.{p}.allow=always"]
        return [self.git, *cfg, *args]

    def _env(self):
        return {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_ASKPASS": "", "SSH_ASKPASS": ""}

    @staticmethod
    def _why(text):
        lines = [l.strip() for l in str(text).splitlines() if l.strip() and not PROGRESS_RE.search(l)]
        hit = [l for l in lines if l.lower().startswith(("fatal", "error"))]
        return (hit[-1] if hit else lines[-1] if lines else "git gave no reason")[:300]

    def _git(self, args, cwd, timeout=QUICK_TIMEOUT):
        """A git command that does not use the network -> its output text. Raises GitHubError with git's own reason."""
        try:
            r = subprocess.run(self._argv(args), cwd=str(cwd), stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout, env=self._env(), creationflags=NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise GitHubError("Git took too long.")
        except OSError as e:
            raise GitHubError(f"Git could not be started: {e}")
        if r.returncode != 0:
            raise GitHubError(f"Git said: {self._why(r.stderr or r.stdout)}")
        return r.stdout

    def _git_net(self, job, args, cwd):
        """clone / fetch: stderr is read for its progress; the whole process tree is ended on Cancel or after GIT_TIMEOUT."""
        proc = self.proc = subprocess.Popen(self._argv(args), cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                            env=self._env(), creationflags=NO_WINDOW)
        timer = threading.Timer(GIT_TIMEOUT, lambda: _kill_tree(proc))
        timer.daemon = True
        timer.start()
        tail, buf = [], b""
        try:
            while True:
                chunk = proc.stderr.read1(4096) if hasattr(proc.stderr, "read1") else proc.stderr.read(4096)
                if not chunk:
                    break
                buf += chunk
                *lines, buf = re.split(rb"[\r\n]", buf)
                for raw in lines:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    m = PROGRESS_RE.search(line)
                    if m and m.group(1).strip() in STAGES:
                        lo, hi = STAGES[m.group(1).strip()]
                        job["percent"] = int(lo + (hi - lo) * min(100, int(m.group(2))) / 100)
                        job["stage"] = line[:120]
                    else:
                        tail = (tail + [line])[-12:]
            rc = proc.wait()
        finally:
            timer.cancel()
            self.proc = None
            proc.stderr.close()
        self._check_cancel(job)
        if rc != 0:
            raise GitHubError(f"Git said: {self._why(chr(10).join(tail))}")

    def _head(self, work):
        sha = self._git(["rev-parse", "HEAD"], work).strip()
        if not SHA_RE.match(sha):
            raise GitHubError("Git did not give a commit id.")
        parts = self._git(["log", "-1", "--format=%ct%n%s"], work).split("\n", 1)
        try:
            date = datetime.fromtimestamp(int(parts[0].strip()), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (ValueError, OverflowError, OSError):
            date = ""
        return {"sha": sha, "date": date, "message": (parts[1] if len(parts) > 1 else "").strip()[:200]}

    # ---- shared steps ----
    def _stage(self):
        base = self.cfg / "staging"
        base.mkdir(parents=True, exist_ok=True)
        for old in base.glob("gh-*"):   # what a download that was cut off (the app closed, the PC slept) left behind: ours, and old
            try:
                if old.is_dir() and time.time() - old.stat().st_mtime > 6 * 3600:
                    _rmtree(old)
            except OSError:
                pass
        return Path(tempfile.mkdtemp(prefix="gh-", dir=base))

    def _verify(self, work):
        """The downloaded folder must be a mod and hold no program or script (the rule archives follow too)."""
        if not looks_like_mod(work):
            raise GitHubError("This repository is not a mod folder: there is no .metadata/metadata.json (or descriptor.mod) at its top level.")
        _n, bad = scan_tree(work)
        if bad:
            raise GitHubError("The repository contains programs or scripts (" + ", ".join(bad[:3]) + "). Mods never need them, so it was not installed.")

    @staticmethod
    def _meta(work):
        f = Path(work) / ".metadata/metadata.json"
        for rel in (".metadata/metadata.json", "metadata/metadata.json", "metadata.json"):
            if (Path(work) / rel).is_file():
                f = Path(work) / rel
                break
        try:
            return parse_metadata(f.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            return {}

    def _write_stub(self, folder, meta):
        """<folder>.mod beside the folder, like every mod this app installs."""
        lines = [f'name="{_esc(meta.get("name") or folder)}"', f'path="mod/{folder}"']
        if meta.get("version"):
            lines.append(f'version="{_esc(meta["version"])}"')
        if meta.get("supported_version"):
            lines.append(f'supported_version="{_esc(meta["supported_version"])}"')
        (self.mod_dir() / f"{folder}.mod").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _fresh_copy(self, job, owner, repo, branch, sha, work, method):
        """Put the newest files of the branch into the empty folder `work`. -> the commit {sha, date, message}."""
        if method == "git":
            job["stage"] = "Downloading with git"
            self._git_net(job, ["clone", "--depth", "1", "--single-branch", "--progress", "--branch", branch, "--", self.url_for(owner, repo), str(work)], work.parent)
            return self._head(work)
        job["stage"] = "Downloading the archive"
        archive, out = work.parent / "repo.zip", work.parent / "unpacked"
        self.download(f"{API}/repos/{owner}/{repo}/zipball/{sha}", str(archive), progress=lambda p: job.update(percent=min(80, p * 8 // 10)),
                      cancelled=lambda: job["cancel"])
        self._check_cancel(job)
        job["stage"], job["percent"] = "Unpacking", 82
        out.mkdir()
        try:
            install.extract_zip(str(archive), out)
        except install.UnsafeArchive as e:
            raise GitHubError(f"The archive was refused: {e}")
        finally:
            archive.unlink(missing_ok=True)
        kids = list(out.iterdir())
        root = kids[0] if len(kids) == 1 and kids[0].is_dir() else out
        shutil.move(str(root), str(work))
        return {"sha": sha, "date": "", "message": ""}   # the zipball is pinned to a commit already looked up: the caller has its date

    # ---- add ----
    def start_add(self, text, branch="", folder="", on_done=None):
        """Download a repository into the mod folder as a tracked local mod. -> the job. Looks the repository up first
        (one request), so the answer to a wrong address comes at once, not after the download started."""
        info = self.lookup(text, branch)
        folder = str(folder or "").strip() or info["folder"]
        if not folder_ok(folder):
            raise GitHubError("The folder name may use letters, digits, spaces and _ . - only (at most 80), and not a name Windows keeps for itself (con, nul, com1...).")
        if info["tracked"]:
            raise GitHubError(f"{info['owner']}/{info['repo']} ({info['branch']}) is already added, as the mod folder '{info['tracked'][0]}'.")
        mod_dir = self.mod_dir()
        if (mod_dir / folder).exists() or (mod_dir / f"{folder}.mod").exists():
            raise GitHubError(f"A mod folder called '{folder}' already exists. Nothing was changed: choose another folder name, or uninstall that mod first.")
        method = info["method"]

        def run(job):
            stage = self._stage()
            dest = mod_dir / folder
            made = False
            try:
                work = stage / folder
                c = self._fresh_copy(job, info["owner"], info["repo"], info["branch"], info["commit"]["sha"], work, method)
                c = {**c, "date": c["date"] or info["commit"]["date"], "message": c["message"] or info["commit"]["message"]}
                self._check_cancel(job)
                job["stage"], job["percent"] = "Checking the files", 90
                self._verify(work)
                meta = self._meta(work)
                job["stage"], job["percent"] = "Moving into place", 94
                mod_dir.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    raise GitHubError(f"A mod folder called '{folder}' appeared in the meantime. Nothing was changed.")
                shutil.move(str(work), str(dest))
                made = True
                self._write_stub(folder, meta)
                self._put(folder, {"owner": info["owner"], "repo": info["repo"], "branch": info["branch"], "method": method, "commit": c["sha"],
                                   "date": c["date"], "message": c["message"], "added": int(self.now()), "checked": 0, "latest": None,
                                   "previous": None, "meta_id": meta.get("meta_id", "")})
                made = False
                return {"id": f"local:{folder}", "folder": folder, "name": meta.get("name") or folder, "commit": c["sha"], "method": method}
            finally:
                if made:   # the folder was ours (it did not exist before): remove it again rather than leave half a mod
                    _rmtree(dest)
                    (mod_dir / f"{folder}.mod").unlink(missing_ok=True)
                _rmtree(stage)
        return self._start("add", f"Adding {info['owner']}/{info['repo']}", run, on_done)

    # ---- update and undo ----
    def dirty_files(self, folder):
        """Files of a git copy that were changed by hand (empty for a copy that has no .git)."""
        d = self.mod_dir() / folder
        if not (d / ".git").exists() or not self.git:
            return []
        out = self._git(["status", "--porcelain", "--untracked-files=no"], d)
        return [l[3:].strip().strip('"') for l in out.splitlines() if l.strip()]

    def start_update(self, mod_id, discard_changes=False, on_done=None):
        folder, rec = self._rec(mod_id)
        dest = self.mod_dir() / folder
        if not dest.is_dir():
            raise GitHubError("This mod's folder is gone. Remove it from the list, or add it again.")
        method = rec.get("method", "git")
        if method == "git":
            if not self.git:
                raise GitHubError("Git was not found on this PC, so this copy cannot be updated. Install Git, or remove the mod and add it again (it is then downloaded as an archive).")
            if not (dest / ".git").exists():
                raise GitHubError("This folder is not a git copy any more (its .git folder is missing).")
            if not discard_changes:
                dirty = self.dirty_files(folder)
                if dirty:
                    raise Dirty(dirty)
        run = self._update_git if method == "git" else self._update_zip
        return self._start("update", f"Updating {rec['repo']}", lambda job: run(job, folder, rec, dest), on_done)

    def _finish_update(self, folder, rec, dest, c, previous, meta_id):
        meta = self._meta(dest)
        self._write_stub(folder, meta)
        self._merge(folder, {"commit": c["sha"], "date": c["date"], "message": c["message"], "latest": None, "skipped": None, "previous": previous,
                             "updated": int(self.now()), "meta_id": meta.get("meta_id", meta_id)})
        return {"id": f"local:{folder}", "folder": folder, "changed": True, "commit": c["sha"], "name": meta.get("name") or folder}

    def _update_git(self, job, folder, rec, dest):
        before = self._head(dest)
        job["stage"] = "Asking GitHub for the newest files"
        self._git_net(job, ["fetch", "--depth", "1", "--progress", "origin", rec["branch"]], dest)
        new_sha = self._git(["rev-parse", "FETCH_HEAD"], dest).strip()
        if not SHA_RE.match(new_sha):
            raise GitHubError("Git did not give a commit id.")
        if new_sha == before["sha"]:
            self._merge(folder, {"latest": None, "commit": new_sha, "skipped": None})
            return {"id": f"local:{folder}", "folder": folder, "changed": False, "commit": new_sha}
        self._check_cancel(job)
        job["stage"], job["percent"] = "Replacing the files", 90
        self._git(["update-ref", PREVIOUS_REF, before["sha"]], dest)
        self._git(["reset", "--hard", new_sha], dest, timeout=GIT_TIMEOUT)
        try:
            self._verify(dest)
        except GitHubError:
            self._git(["reset", "--hard", before["sha"]], dest, timeout=GIT_TIMEOUT)   # the newer files are refused: back to what worked
            raise
        c = self._head(dest)
        return self._finish_update(folder, rec, dest, c, {"commit": before["sha"], "date": before["date"], "message": before["message"]}, rec.get("meta_id", ""))

    def _update_zip(self, job, folder, rec, dest):
        newest = self.newest_commit(rec["owner"], rec["repo"], rec["branch"])
        if newest["sha"] == rec["commit"]:
            self._merge(folder, {"latest": None, "skipped": None})
            return {"id": f"local:{folder}", "folder": folder, "changed": False, "commit": rec["commit"]}
        stage = self._stage()
        try:
            work = stage / folder
            self._fresh_copy(job, rec["owner"], rec["repo"], rec["branch"], newest["sha"], work, "zip")
            self._check_cancel(job)
            job["stage"], job["percent"] = "Checking the files", 90
            self._verify(work)
            job["stage"], job["percent"] = "Replacing the files", 94
            backup = self._backup_path(folder)
            shutil.move(str(dest), str(backup))
            try:
                shutil.move(str(work), str(dest))
            except Exception:
                shutil.move(str(backup), str(dest))
                raise
            old_prev = (rec.get("previous") or {}).get("backup")
            self._drop_backup(old_prev)
            return self._finish_update(folder, rec, dest, newest, {"commit": rec["commit"], "date": rec.get("date", ""), "message": rec.get("message", ""),
                                                                   "backup": str(backup)}, rec.get("meta_id", ""))
        finally:
            _rmtree(stage)

    def _backup_path(self, folder):
        base = self.cfg / "github-backups"
        base.mkdir(parents=True, exist_ok=True)
        p = base / f"{folder}-{time.strftime('%Y%m%d-%H%M%S')}"
        n = 2
        while p.exists():
            p = base / f"{folder}-{time.strftime('%Y%m%d-%H%M%S')}-{n}"
            n += 1
        return p

    def _drop_backup(self, path):
        """Remove an older backup this module made (inside its own github-backups folder, nowhere else)."""
        if not path:
            return
        try:
            p, base = Path(path).resolve(), (self.cfg / "github-backups").resolve()
            if base in p.parents and p.is_dir():
                _rmtree(p)
        except OSError:
            pass

    def start_undo(self, mod_id, on_done=None):
        """Go back to the version before the last update. Pressing it again goes forward again (the two are swapped)."""
        folder, rec = self._rec(mod_id)
        prev = rec.get("previous")
        if not prev:
            raise GitHubError("There is no earlier version to go back to.")
        dest = self.mod_dir() / folder
        if not dest.is_dir():
            raise GitHubError("This mod's folder is gone.")
        if rec.get("method", "git") == "git":
            if not self.git or not (dest / ".git").exists():
                raise GitHubError("Git is needed to go back, and this folder is not a git copy.")

        def run(job):
            if rec.get("method", "git") == "git":
                now = self._head(dest)
                job["stage"], job["percent"] = "Restoring the earlier files", 30
                self._git(["rev-parse", "--verify", f"{prev['commit']}^{{commit}}"], dest)
                self._git(["update-ref", PREVIOUS_REF, now["sha"]], dest)
                self._git(["reset", "--hard", prev["commit"]], dest, timeout=GIT_TIMEOUT)
                c = self._head(dest)
                other = {"commit": now["sha"], "date": now["date"], "message": now["message"]}
            else:
                backup = Path(prev.get("backup") or "")
                if not backup.is_dir():
                    raise GitHubError("The earlier copy is no longer there.")
                job["stage"], job["percent"] = "Restoring the earlier files", 30
                aside = self._backup_path(folder)
                shutil.move(str(dest), str(aside))
                try:
                    shutil.move(str(backup), str(dest))
                except Exception:
                    shutil.move(str(aside), str(dest))
                    raise
                c = {"sha": prev["commit"], "date": prev.get("date", ""), "message": prev.get("message", "")}
                other = {"commit": rec["commit"], "date": rec.get("date", ""), "message": rec.get("message", ""), "backup": str(aside)}
            res = self._finish_update(folder, rec, dest, c, other, rec.get("meta_id", ""))
            return {**res, "undone": True}
        return self._start("undo", f"Going back to the earlier version of {rec['repo']}", run, on_done)
