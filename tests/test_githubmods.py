"""GitHub as a mod source: fake GitHub answers, a temporary local git repository standing in for github.com, no network
and no real mod. Nothing here proves the real game accepts the result (docs/13)."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.request
import zipfile
from pathlib import Path

from modmanager import games, githubmods as gm, order
from modmanager.githubmods import GitHubError, GitHubMods, parse_repo
from tests.helpers import GameCase, mkmod, mkworkshop

GIT = shutil.which("git")
META = {"name": "Tech & Res", "id": "tech.res", "version": "1.7.1", "game_version": "1.15.*"}


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args], cwd=str(cwd),
                   check=True, capture_output=True)


def make_remote(base, files=None, meta=None):
    """A git repository that looks like a mod, used as the 'remote'. -> (path, commit function)."""
    repo = Path(base) / "remote"
    (repo / ".metadata").mkdir(parents=True)
    (repo / ".metadata/metadata.json").write_text(json.dumps(meta or META))
    for rel, txt in (files or {"common/a.txt": "one"}).items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(txt)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "first")
    return repo


def commit(repo, rel, text, msg="next"):
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    (repo / rel).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True, text=True).stdout.strip()


class FakeApi:
    """api.github.com: answers for /repos/o/r and /repos/o/r/commits/<branch>."""

    def __init__(self, sha="a" * 40, **repo):
        self.sha, self.calls, self.release, self.tags = sha, [], None, []
        self.repo = {"name": "tech-and-res", "owner": {"login": "mattia2110"}, "private": False, "default_branch": "main", "size": 837868,
                     "license": None, "archived": False, "description": "A mod", **repo}

    def __call__(self, url):
        self.calls.append(url)
        path = url.split("api.github.com", 1)[1]
        if path.startswith("/repos/mattia2110/tech-and-res/commits/"):
            return 200, {"sha": self.sha, "commit": {"committer": {"date": "2026-11-12T21:28:10Z"}, "message": "Update to 1.15.1\n\nlong"}}
        if path == "/repos/mattia2110/tech-and-res":
            return 200, self.repo
        if path == "/repos/mattia2110/tech-and-res/releases/latest":
            return (200, self.release) if self.release else (404, None)
        if path.startswith("/repos/mattia2110/tech-and-res/tags"):
            return 200, self.tags
        return 404, None


class Parse(unittest.TestCase):
    def test_accepted_forms(self):
        for t in ("https://github.com/mattia2110/tech-and-res", "github.com/mattia2110/tech-and-res.git", "mattia2110/tech-and-res",
                  "https://github.com/mattia2110/tech-and-res/", " https://www.github.com/mattia2110/tech-and-res?x=1 "):
            self.assertEqual(parse_repo(t), ("mattia2110", "tech-and-res", ""), t)
        self.assertEqual(parse_repo("https://github.com/a/b/tree/feature/x"), ("a", "b", "feature/x"))
        self.assertEqual(parse_repo("a/b", "dev"), ("a", "b", "dev"))

    def test_refused(self):
        for t in ("", "http://github.com/a/b", "https://evil.example/a/b", "https://github.com.evil.example/a/b", "git@github.com:a/b", "a/b/c",
                  "-x/b", "a/..", "a/b;rm", "https://github.com/a", "a b/c", "x" * 400, "https://user@github.com/a/b"):
            with self.assertRaises(GitHubError, msg=t):
                parse_repo(t)
        for b in ("-x", "a..b", "a b", "a/", "/a", ".hid", "a.lock", "a@{b", "a//b", "x;y", "$(id)"):
            with self.assertRaises(GitHubError, msg=b):
                parse_repo("a/b", b)

    def test_dates_and_folder(self):
        self.assertEqual(gm._iso("2026-11-12T22:28:10+01:00"), "2026-11-12T21:28:10Z")
        self.assertEqual(gm._iso("2026-11-12T21:28:10Z"), "2026-11-12T21:28:10Z")
        self.assertEqual(gm.folder_for("tech-and-res"), "tech-and-res")
        self.assertEqual(gm.folder_for(".github"), "github")
        self.assertEqual(gm.folder_for("a" * 200)[:3], "gh_")


class Base(unittest.TestCase):
    def setUp(self):
        self.r = Path(tempfile.mkdtemp(prefix="ghmods-"))   # git's pack files are read-only: gm._rmtree copes with that
        self.addCleanup(gm._rmtree, self.r)
        self.user, self.cfg = self.r / "user", self.r / "cfg"
        self.user.mkdir()
        self.cfg.mkdir()
        self.api = FakeApi()

    def mods(self, **kw):
        kw.setdefault("fetch", self.api)
        return GitHubMods(self.cfg, lambda: self.user, **kw)

    def wait(self, m, seconds=60):
        end = time.time() + seconds
        while m.busy() and time.time() < end:
            time.sleep(0.02)
        j = m.status()
        self.assertEqual(j["state"], "done", j)
        return j


class Lookup(Base):
    def test_lookup_reads_the_repository_and_the_branch(self):
        r = self.mods(git=None).lookup("https://github.com/mattia2110/tech-and-res")
        self.assertEqual((r["owner"], r["repo"], r["branch"], r["method"], r["folder"]), ("mattia2110", "tech-and-res", "main", "zip", "tech-and-res"))
        self.assertEqual(r["commit"], {"sha": "a" * 40, "date": "2026-11-12T21:28:10Z", "message": "Update to 1.15.1"})
        self.assertTrue(any("no license" in n for n in r["notes"]))
        self.assertTrue(any("whole branch" in n for n in r["notes"]))   # big repository and no git
        self.assertTrue(all(u.startswith("https://api.github.com/") for u in self.api.calls))

    def test_problems_are_said_in_words(self):
        m = self.mods(git=None, fetch=lambda u: (404, None))
        with self.assertRaisesRegex(GitHubError, "no such repository"):
            m.lookup("a/b")
        with self.assertRaisesRegex(GitHubError, "limit"):
            self.mods(fetch=lambda u: (403, {})).lookup("a/b")
        with self.assertRaisesRegex(GitHubError, "private"):
            self.mods(fetch=FakeApi(private=True)).lookup("mattia2110/tech-and-res")

        def down(u):
            raise OSError("no network")
        with self.assertRaisesRegex(GitHubError, "Could not reach GitHub"):
            self.mods(fetch=down).lookup("a/b")


@unittest.skipUnless(GIT, "git is not installed")
class WithGit(Base):
    def setUp(self):
        super().setUp()
        self.remote = make_remote(self.r)
        self.api.sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(self.remote), capture_output=True, text=True).stdout.strip()
        self.gh = self.mods(protocols=("file",), url_for=lambda o, r: self.remote.as_uri())

    def add(self, **kw):
        self.gh.start_add("mattia2110/tech-and-res", **kw)
        return self.wait(self.gh)

    def test_add_downloads_into_the_mod_folder_and_remembers_it(self):
        j = self.add()
        self.assertEqual((j["result"]["folder"], j["result"]["name"], j["result"]["method"]), ("tech-and-res", "Tech & Res", "git"))
        d = self.user / "mod/tech-and-res"
        self.assertEqual((d / "common/a.txt").read_text(), "one")
        self.assertTrue((d / ".git").exists())
        stub = (self.user / "mod/tech-and-res.mod").read_text()
        self.assertIn('name="Tech & Res"', stub)
        self.assertIn('path="mod/tech-and-res"', stub)
        rec = self.gh.records()["tech-and-res"]
        self.assertEqual((rec["owner"], rec["branch"], rec["method"], rec["commit"]), ("mattia2110", "main", "git", self.api.sha))
        self.assertEqual(rec["meta_id"], "tech.res")
        self.assertEqual(list((self.cfg / "staging").iterdir()), [])   # nothing left behind
        shallow = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=str(d), capture_output=True, text=True).stdout.strip()
        self.assertEqual(shallow, "1")

    def test_adding_twice_or_over_an_existing_folder_changes_nothing(self):
        self.add()
        with self.assertRaisesRegex(GitHubError, "already added"):
            self.gh.start_add("mattia2110/tech-and-res")
        (self.r / "cfg2").mkdir()
        gm_other = GitHubMods(self.r / "cfg2", lambda: self.user, fetch=self.api, protocols=("file",), url_for=lambda o, r: self.remote.as_uri())
        (self.user / "mod/mine").mkdir()
        (self.user / "mod/mine/keep.txt").write_text("x")
        with self.assertRaisesRegex(GitHubError, "already exists"):
            gm_other.start_add("mattia2110/tech-and-res", folder="mine")
        self.assertEqual((self.user / "mod/mine/keep.txt").read_text(), "x")

    def test_a_repository_that_is_not_a_mod_or_holds_scripts_is_refused_and_leaves_nothing(self):
        for files, meta, why in (({"x.txt": "1"}, "none", "not a mod"), ({"common/a.txt": "1", "tools/build.py": "print(1)"}, None, "programs or scripts")):
            base = self.r / why.replace(" ", "")
            base.mkdir()
            remote = make_remote(base, files, meta=meta if meta != "none" else None)
            if meta == "none":
                shutil.rmtree(remote / ".metadata")
                git(remote, "add", "-A")
                git(remote, "commit", "-q", "-m", "no metadata")
            gh = self.mods(protocols=("file",), url_for=lambda o, r, rem=remote: rem.as_uri())
            gh.start_add("mattia2110/tech-and-res")
            end = time.time() + 30
            while gh.busy() and time.time() < end:
                time.sleep(0.02)
            j = gh.status()
            self.assertEqual(j["state"], "failed")
            self.assertIn(why, j["error"])
            self.assertEqual(list((self.user / "mod").glob("*")) if (self.user / "mod").exists() else [], [])
            self.assertEqual(list((self.cfg / "staging").iterdir()), [])
            self.assertEqual(gh.records(), {})

    def test_a_failed_clone_says_why_and_leaves_nothing(self):
        gh = self.mods(protocols=("file",), url_for=lambda o, r: (self.r / "nowhere").as_uri())
        gh.start_add("mattia2110/tech-and-res")
        end = time.time() + 30
        while gh.busy() and time.time() < end:
            time.sleep(0.02)
        j = gh.status()
        self.assertEqual(j["state"], "failed")
        self.assertIn("Git said", j["error"])
        self.assertEqual(gh.records(), {})

    def test_only_https_is_allowed_by_default(self):
        gh = self.mods(url_for=lambda o, r: self.remote.as_uri())   # protocols default: https only
        gh.start_add("mattia2110/tech-and-res")
        end = time.time() + 30
        while gh.busy() and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(gh.status()["state"], "failed")
        self.assertFalse((self.user / "mod/tech-and-res").exists())

    def test_check_compares_with_the_newest_commit(self):
        self.add()
        mods = {"local:tech-and-res": {"id": "local:tech-and-res", "name": "Tech & Res", "exists": True}}
        self.assertEqual([i["status"] for i in self.gh.check(mods)], ["current"])
        self.api.sha = "b" * 40
        item = self.gh.check(mods)[0]
        self.assertEqual((item["status"], item["remote"], item["kind"]), ("update", "b" * 40, "github"))
        self.assertTrue(self.gh.summary(mods)["mods"]["local:tech-and-res"]["newer"])
        self.api.sha = self.gh.records()["tech-and-res"]["commit"]

        def down(u):
            raise OSError("x")
        self.gh.fetch = down
        item = self.gh.check(mods)[0]
        self.assertEqual(item["status"], "unknown")
        self.assertIn("Could not reach", item["error"])

    def test_update_fetches_the_change_and_undo_goes_back_and_forth(self):
        self.add()
        new = commit(self.remote, "common/a.txt", "two", "second")
        commit_b = commit(self.remote, "common/b.txt", "bee", "third")
        d = self.user / "mod/tech-and-res"
        self.gh.start_update("local:tech-and-res")
        j = self.wait(self.gh)
        self.assertTrue(j["result"]["changed"])
        self.assertEqual((d / "common/a.txt").read_text(), "two")
        rec = self.gh.records()["tech-and-res"]
        self.assertEqual(rec["commit"], commit_b)
        self.assertEqual(rec["message"], "third")
        self.assertTrue(rec["previous"]["commit"] != commit_b)
        self.assertNotEqual(new, rec["commit"])
        # nothing newer: no change
        self.gh.start_update("local:tech-and-res")
        self.assertFalse(self.wait(self.gh)["result"]["changed"])
        self.assertTrue(self.gh.records()["tech-and-res"]["previous"])
        # Undo: the earlier files come back; Undo again goes forward
        self.gh.start_undo("local:tech-and-res")
        self.wait(self.gh)
        self.assertEqual((d / "common/a.txt").read_text(), "one")
        self.assertFalse((d / "common/b.txt").exists())
        self.assertEqual(self.gh.records()["tech-and-res"]["previous"]["commit"], commit_b)
        self.gh.start_undo("local:tech-and-res")
        self.wait(self.gh)
        self.assertEqual((d / "common/b.txt").read_text(), "bee")

    def test_changed_files_are_not_overwritten_unless_asked(self):
        self.add()
        commit(self.remote, "common/a.txt", "two")
        d = self.user / "mod/tech-and-res"
        (d / "common/a.txt").write_text("mine")
        with self.assertRaises(gm.Dirty) as cm:
            self.gh.start_update("local:tech-and-res")
        self.assertEqual(cm.exception.files, ["common/a.txt"])
        self.assertEqual((d / "common/a.txt").read_text(), "mine")
        self.gh.start_update("local:tech-and-res", discard_changes=True)
        self.wait(self.gh)
        self.assertEqual((d / "common/a.txt").read_text(), "two")

    def test_an_update_that_brings_a_script_is_refused_and_rolled_back(self):
        self.add()
        commit(self.remote, "tools/x.bat", "echo hi")
        self.gh.start_update("local:tech-and-res")
        end = time.time() + 30
        while self.gh.busy() and time.time() < end:
            time.sleep(0.02)
        j = self.gh.status()
        self.assertEqual(j["state"], "failed")
        self.assertIn("programs or scripts", j["error"])
        d = self.user / "mod/tech-and-res"
        self.assertFalse((d / "tools/x.bat").exists())
        self.assertEqual((d / "common/a.txt").read_text(), "one")

    def test_one_job_at_a_time_and_forget_keeps_the_files(self):
        self.add()
        self.gh.job = {"state": "running", "cancel": False}
        with self.assertRaisesRegex(GitHubError, "still running"):
            self.gh.start_update("local:tech-and-res")
        self.gh.job = None
        self.assertTrue(self.gh.forget("tech-and-res"))
        self.assertFalse(self.gh.forget("tech-and-res"))
        self.assertTrue((self.user / "mod/tech-and-res/common/a.txt").exists())
        with self.assertRaisesRegex(GitHubError, "does not come from GitHub"):
            self.gh.start_update("local:tech-and-res")

    def test_a_hand_edited_record_is_not_trusted(self):
        self.add()
        p = self.cfg / "github-mods.json"
        d = json.loads(p.read_text())
        d["mods"]["tech-and-res"]["branch"] = "--upload-pack=evil"
        d["mods"]["../x"] = d["mods"]["tech-and-res"]
        p.write_text(json.dumps(d))
        self.assertEqual(self.gh.records(), {})


class WithoutGit(Base):
    """No git on the PC: the zipball is fetched (a fake download) and unpacked with the archive rules."""

    def zip_of(self, files, top="mattia2110-tech-and-res-aaaaaaa"):
        def download(url, dest, **kw):
            self.urls.append(url)
            with zipfile.ZipFile(dest, "w") as z:
                for rel, txt in files.items():
                    z.writestr(f"{top}/{rel}", txt)
        return download

    def setUp(self):
        super().setUp()
        self.urls = []
        self.files = {".metadata/metadata.json": json.dumps(META), "common/a.txt": "one"}

    def test_add_update_undo_with_the_archive(self):
        gh = self.mods(git=None, download=self.zip_of(self.files))
        gh.start_add("mattia2110/tech-and-res")
        j = self.wait(gh)
        self.assertEqual(j["result"]["method"], "zip")
        d = self.user / "mod/tech-and-res"
        self.assertEqual((d / "common/a.txt").read_text(), "one")
        self.assertEqual(self.urls, ["https://api.github.com/repos/mattia2110/tech-and-res/zipball/" + "a" * 40])
        self.assertEqual(gh.records()["tech-and-res"]["date"], "2026-11-12T21:28:10Z")
        # a newer commit
        self.api.sha = "c" * 40
        gh.download = self.zip_of({**self.files, "common/a.txt": "two"})
        gh.start_update("local:tech-and-res")
        self.wait(gh)
        self.assertEqual((d / "common/a.txt").read_text(), "two")
        prev = gh.records()["tech-and-res"]["previous"]
        self.assertEqual(Path(prev["backup"]).parent, self.cfg / "github-backups")
        self.assertEqual((Path(prev["backup"]) / "common/a.txt").read_text(), "one")
        gh.start_undo("local:tech-and-res")
        self.wait(gh)
        self.assertEqual((d / "common/a.txt").read_text(), "one")
        self.assertEqual(gh.records()["tech-and-res"]["commit"], "a" * 40)
        gh.start_undo("local:tech-and-res")
        self.wait(gh)
        self.assertEqual((d / "common/a.txt").read_text(), "two")

    def test_an_archive_with_a_script_or_a_traversal_name_is_refused(self):
        for bad in ({**self.files, "x/run.bat": "x"},):
            gh = self.mods(git=None, download=self.zip_of(bad))
            gh.start_add("mattia2110/tech-and-res")
            end = time.time() + 20
            while gh.busy() and time.time() < end:
                time.sleep(0.02)
            self.assertEqual(gh.status()["state"], "failed")
            self.assertFalse((self.user / "mod/tech-and-res").exists())

        def evil(url, dest, **kw):
            with zipfile.ZipFile(dest, "w") as z:
                z.writestr("top/../../escape.txt", "x")
        gh = self.mods(git=None, download=evil)
        gh.start_add("mattia2110/tech-and-res")
        end = time.time() + 20
        while gh.busy() and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(gh.status()["state"], "failed")
        self.assertFalse((self.user / "escape.txt").exists() or (self.r / "escape.txt").exists())

    def test_update_with_nothing_new_changes_nothing(self):
        gh = self.mods(git=None, download=self.zip_of(self.files))
        gh.start_add("mattia2110/tech-and-res")
        self.wait(gh)
        gh.start_update("local:tech-and-res")
        self.assertFalse(self.wait(gh)["result"]["changed"])
        self.assertFalse((self.cfg / "github-backups").exists() and any((self.cfg / "github-backups").iterdir()))

    def test_without_git_a_git_copy_cannot_be_updated(self):
        gh = self.mods(git=None, download=self.zip_of(self.files))
        gh.start_add("mattia2110/tech-and-res")
        self.wait(gh)
        d = json.loads((self.cfg / "github-mods.json").read_text())
        d["mods"]["tech-and-res"]["method"] = "git"
        (self.cfg / "github-mods.json").write_text(json.dumps(d))
        with self.assertRaisesRegex(GitHubError, "Git was not found"):
            gh.start_update("local:tech-and-res")


class Versions(Base):
    """A newer version: its date and first line, a release or tag, Skip (and Stop skipping), Open on GitHub."""

    def setUp(self):
        super().setUp()
        self.files = {".metadata/metadata.json": json.dumps(META), "common/a.txt": "one"}

        def download(url, dest, **kw):
            with zipfile.ZipFile(dest, "w") as z:
                for rel, txt in self.files.items():
                    z.writestr(f"top/{rel}", txt)
        self.gh = self.mods(git=None, download=download)
        self.gh.start_add("mattia2110/tech-and-res")
        self.wait(self.gh)
        self.mod = {"local:tech-and-res": {"id": "local:tech-and-res", "name": "Tech & Res", "exists": True}}

    def newer(self, sha="b" * 40):
        self.api.sha = sha
        return self.gh.check(self.mod)[0]

    def test_a_new_commit_shows_its_date_and_first_line_cut_to_fit(self):
        real = self.api.__call__
        self.api.sha = "b" * 40

        def long_message(url):
            st, d = real(url)
            if isinstance(d, dict) and "commit" in d:
                d = {**d, "commit": {**d["commit"], "message": "L" * 300 + "\n\nsecond paragraph"}}
            return st, d
        self.gh.fetch = long_message
        it = self.gh.check(self.mod)[0]
        self.assertEqual((it["status"], it["remote_date"]), ("update", "2026-11-12T21:28:10Z"))
        self.assertEqual(len(it["message"]), 120)
        self.assertTrue(it["message"].endswith("…"))
        self.assertNotIn("second", it["message"])
        self.assertEqual(gm.first_line("  Fix  \nmore"), "Fix")
        self.assertEqual(gm.first_line(None), "")

    def test_no_release_means_the_commit_page_is_opened(self):
        it = self.newer()
        self.assertIsNone(it["release"])
        self.assertEqual(it["open_url"], "https://github.com/mattia2110/tech-and-res/commit/" + "b" * 40)
        self.assertEqual(self.newer("a" * 40)["open_url"], "https://github.com/mattia2110/tech-and-res")   # nothing new: the repository page

    def test_a_release_or_a_tag_is_shown_and_its_page_is_opened(self):
        self.api.release = {"tag_name": "v1.8", "name": "Eight", "published_at": "2026-11-20T10:00:00Z", "html_url": "https://evil.example/x"}
        it = self.newer()
        self.assertEqual(it["release"], {"tag": "v1.8", "name": "Eight", "date": "2026-11-20T10:00:00Z", "kind": "release"})
        self.assertEqual(it["open_url"], "https://github.com/mattia2110/tech-and-res/releases/tag/v1.8")   # built here, not taken from html_url
        self.api.release = None
        self.api.tags = [{"name": "v1.9"}]
        it = self.newer()
        self.assertEqual((it["release"]["kind"], it["release"]["tag"]), ("tag", "v1.9"))
        self.api.tags = [{"name": "../../evil"}]
        it = self.newer()
        self.assertIsNone(it["release"])
        self.assertEqual(it["open_url"], "https://github.com/mattia2110/tech-and-res/commit/" + "b" * 40)

    def test_open_urls_are_only_ever_github_com_repository_pages(self):
        for tag in ("v1", "release/2", "a" * 100):
            self.assertTrue(gm.open_url("o", "r", None, tag).startswith("https://github.com/o/r/releases/tag/"))
        for bad in ("../x", "a b", "$(x)", "x\n", "", "-x", "a" * 101, "http://evil.example/"):
            self.assertEqual(gm.open_url("o", "r", None, bad), "https://github.com/o/r", bad)
        self.assertEqual(gm.open_url("o", "r", "zz", None), "https://github.com/o/r")

    def test_a_failing_release_lookup_never_breaks_the_check(self):
        real = self.api.__call__
        self.api.sha = "b" * 40
        self.gh.fetch = lambda u: (403, {}) if "releases" in u or "tags" in u else real(u)
        it = self.gh.check(self.mod)[0]
        self.assertEqual((it["status"], it["error"], it["release"]), ("update", "", None))

    def test_skip_hides_that_version_until_a_newer_one_appears_and_can_be_undone(self):
        self.newer("b" * 40)
        with self.assertRaisesRegex(GitHubError, "no newer version"):
            self.gh.skip("local:tech-and-res", "c" * 40)       # not the one the check found
        self.gh.skip("local:tech-and-res", "b" * 40)
        self.assertEqual(self.gh.check(self.mod)[0]["status"], "skipped")
        s = self.gh.summary(self.mod)["mods"]["local:tech-and-res"]
        self.assertFalse(s["newer"])
        self.assertEqual(s["skipped"]["commit"], "b" * 40)
        self.assertEqual(self.newer("c" * 40)["status"], "update")   # a newer one is offered again
        self.assertIsNone(self.gh.records()["tech-and-res"].get("skipped"))
        self.gh.skip("local:tech-and-res", "c" * 40)
        self.gh.unskip("local:tech-and-res")
        self.assertEqual(self.gh.check(self.mod)[0]["status"], "update")
        self.gh.unskip("local:tech-and-res")                       # nothing to un-skip: harmless
        with self.assertRaisesRegex(GitHubError, "does not come from GitHub"):
            self.gh.skip("local:other", "b" * 40)

    def test_a_skipped_commit_that_is_force_pushed_away_does_not_hide_anything(self):
        self.newer("b" * 40)
        self.gh.skip("local:tech-and-res", "b" * 40)
        self.assertEqual(self.newer("d" * 40)["status"], "update")      # the branch moved to something else: offered
        self.api.sha = "a" * 40                                         # and back to what is installed
        self.assertEqual(self.gh.check(self.mod)[0]["status"], "current")
        self.assertIsNone(self.gh.records()["tech-and-res"].get("skipped"))

    def test_updating_clears_a_skip_and_a_check_never_updates(self):
        self.newer("b" * 40)
        self.gh.skip("local:tech-and-res", "b" * 40)
        self.gh.check(self.mod)
        self.assertEqual((self.user / "mod/tech-and-res/common/a.txt").read_text(), "one")
        self.assertEqual(self.gh.records()["tech-and-res"]["commit"], "a" * 40)    # a check changed nothing installed
        self.files = {**self.files, "common/a.txt": "two"}
        self.gh.start_update("local:tech-and-res")
        self.wait(self.gh)
        rec = self.gh.records()["tech-and-res"]
        self.assertEqual((rec["commit"], rec.get("skipped")), ("b" * 40, None))

    def test_staging_leftovers_of_a_cut_off_download_are_swept(self):
        stage = self.cfg / "staging"
        stage.mkdir(exist_ok=True)
        old, new, other = stage / "gh-old", stage / "gh-new", stage / "mine"
        for d in (old, new, other):
            (d / "x").mkdir(parents=True)
        t = time.time() - 7 * 3600
        os.utime(old, (t, t))
        os.utime(other, (t, t))
        self.gh._stage()
        self.assertFalse(old.exists())
        self.assertTrue(new.exists() and other.exists())      # a recent one and anything not named gh-* stay

    def test_a_deleted_repository_or_a_limit_is_that_mods_error_and_nothing_else(self):
        real = self.api.__call__
        self.gh.fetch = lambda u: (404, None)
        it = self.gh.check(self.mod)[0]
        self.assertEqual((it["status"], "no such repository" in it["error"]), ("unknown", True))
        self.assertEqual(self.gh.records()["tech-and-res"]["commit"], "a" * 40)       # the record and the files are left as they are
        self.gh.fetch = lambda u: (403, {})
        self.assertIn("limit", self.gh.check(self.mod)[0]["error"])
        self.gh.fetch = lambda u: (500, None)
        self.assertIn("HTTP 500", self.gh.check(self.mod)[0]["error"])
        self.gh.fetch = lambda u: (200, ["not", "a", "dict"])
        self.assertIn("HTTP 200", self.gh.check(self.mod)[0]["error"])
        self.gh.fetch = real
        self.assertEqual(self.gh.check(self.mod)[0]["status"], "current")

    def test_a_mod_folder_deleted_by_hand_does_not_block_adding_the_repository_again(self):
        gm._rmtree(self.user / "mod/tech-and-res")                                    # gone, but the record and the stub are still there
        self.assertTrue((self.user / "mod/tech-and-res.mod").exists())
        self.assertEqual(self.gh.lookup("mattia2110/tech-and-res")["tracked"], [])
        self.assertEqual(self.gh.records(), {})
        self.assertFalse((self.user / "mod/tech-and-res.mod").exists())              # the stub this app wrote went with it
        self.gh.start_add("mattia2110/tech-and-res")
        self.wait(self.gh)
        self.assertEqual((self.user / "mod/tech-and-res/common/a.txt").read_text(), "one")

    def test_a_stub_that_is_not_ours_is_left_alone(self):
        (self.user / "mod/someone-else.mod").write_text("name=x" + chr(10) + "path=mod/someone-else" + chr(10))
        self.gh.prune_missing()
        self.assertTrue((self.user / "mod/someone-else.mod").exists())
        self.assertTrue((self.user / "mod/tech-and-res").exists())                    # a folder that is there is never touched
        self.assertEqual(list(self.gh.records()), ["tech-and-res"])

    def test_reserved_windows_names_are_not_used_as_folders(self):
        for bad in ("con", "NUL", "com1", "aux.txt"):
            self.assertTrue(gm.folder_for(bad).startswith("gh_"), bad)
            self.assertFalse(gm.folder_ok(bad), bad)
        self.assertTrue(gm.folder_ok("tech-and-res"))
        (self.r / "cfg3").mkdir()
        other = GitHubMods(self.r / "cfg3", lambda: self.user, fetch=self.api, git=None)
        with self.assertRaisesRegex(GitHubError, "Windows"):
            other.start_add("mattia2110/tech-and-res", folder="nul")


class Download(unittest.TestCase):
    """The zipball download's own rules: hosts, redirects, size."""

    def test_hosts_and_redirects(self):
        with self.assertRaises(GitHubError):
            gm.default_download("https://evil.example/x.zip", "x")
        with self.assertRaises(GitHubError):
            gm.default_download("http://api.github.com/x", "x")
        h = gm._SameHostsOnly()
        req = urllib.request.Request("https://api.github.com/repos/a/b/zipball/x", headers={"Authorization": "Bearer t"})
        new = h.redirect_request(req, None, 302, "Found", {}, "https://codeload.github.com/a/b/legacy.zip/x")
        self.assertNotIn("Authorization", {k.title() for k in new.headers} | {k.title() for k in new.unredirected_hdrs})
        for url in ("https://evil.example/a.zip", "http://codeload.github.com/a.zip", "https://codeload.github.com.evil.example/a.zip"):
            with self.assertRaises(GitHubError, msg=url):
                h.redirect_request(req, None, 302, "Found", {}, url)

    def test_size_cap_counts_real_bytes(self):
        class Resp:
            headers = {}

            def __init__(self, n):
                self.n = n

            def read(self, k):
                k = min(k, self.n)
                self.n -= k
                return b"x" * k

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class Opener:
            def open(self, req, timeout=0):
                return Resp(5000)
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(GitHubError, "bigger"):
                gm.default_download("https://api.github.com/x", os.path.join(t, "a"), max_bytes=1000, opener=Opener())
            gm.default_download("https://api.github.com/x", os.path.join(t, "b"), max_bytes=10000, opener=Opener())
            self.assertEqual(os.path.getsize(os.path.join(t, "b")), 5000)


class Dependencies(unittest.TestCase):
    """Two copies of one mod: a dependency means the one in the playset, and having both is a clear warning."""

    def mods(self):
        ws = {"id": "ws:1", "name": "Tech & Res", "meta_id": "tech.res", "source": "workshop", "exists": True, "dependencies": [], "dependency_ids": {},
              "supported_version": "", "incompatible": [], "replace_path": [], "remote_id": "1", "error": "", "tags": []}
        loc = {**ws, "id": "local:tr", "source": "local", "remote_id": None}
        dep = {**ws, "id": "local:dep", "name": "Needs it", "meta_id": "", "remote_id": None, "dependencies": ["Tech & Res"], "dependency_ids": {"Tech & Res": "tech.res"}}
        return {m["id"]: m for m in (ws, loc, dep)}

    def test_dependency_resolves_to_the_copy_in_the_playset(self):
        mods = self.mods()
        issues = order.validate(mods, ["local:tr", "local:dep"])
        self.assertEqual([i for i in issues if i["code"] in ("missing_dependency", "disabled_dependency")], [])
        self.assertEqual(order.missing_required(mods, ["local:dep", "local:tr"]), [])
        r = order.compute_order(mods, ["local:dep", "local:tr"], True)
        self.assertEqual(r["order"], ["local:tr", "local:dep"])

    def test_both_copies_enabled_is_one_clear_warning(self):
        issues = order.validate(self.mods(), ["ws:1", "local:tr"])
        same = [i for i in issues if i["code"] == "same_id"]
        self.assertEqual({i["module"] for i in same}, {"ws:1", "local:tr"})
        self.assertEqual(same[0]["fix"]["kind"], "disable")
        self.assertFalse([i for i in issues if i["code"] == "duplicate"])


class Server(GameCase):
    """Through the HTTP routes, a playset swap and the update check, with fake GitHub answers."""
    GAME = games.VIC3

    def kw(self, g):
        kw = super().kw(g)
        self.api = FakeApi()
        self.files = {".metadata/metadata.json": json.dumps(META), "common/a.txt": "one"}

        def download(url, dest, **k):
            with zipfile.ZipFile(dest, "w") as z:
                for rel, txt in self.files.items():
                    z.writestr(f"top/{rel}", txt)
        kw["github"] = GitHubMods(self.r / g.id / "cfg", lambda: self.r / g.id / "user", fetch=self.api, download=download, git=None)
        (self.r / g.id / "cfg").mkdir(exist_ok=True)
        return kw

    def wait_job(self):
        end = time.time() + 30
        while time.time() < end:
            j = self.req("GET", "/api/github/job")[1]["job"]
            if j and j["state"] != "running":
                return j
            time.sleep(0.05)
        self.fail("job did not finish")

    def setUp(self):
        super().setUp()
        mkworkshop(self.ws(), 3472248460, "Tech & Res")
        (self.ws() / "3472248460/.metadata/metadata.json").write_text(json.dumps({"name": "Tech & Res", "id": "tech.res", "version": "1.7"}))
        mkmod(self.user(), "other", "Other", deps=[{"display_name": "Tech & Res", "id": "tech.res"}])
        self.post("/api/rescan")

    def test_add_through_the_routes_then_check_then_update_then_swap(self):
        st, r, _ = self.post("/api/github/lookup", {"repo": "mattia2110/tech-and-res"})
        self.assertEqual((st, r["branch"], r["method"]), (200, "main", "zip"))
        self.assertEqual(self.post("/api/github/add", {"repo": "mattia2110/tech-and-res"})[0], 200)
        self.assertEqual(self.wait_job()["state"], "done")
        state = self.req("GET", "/api/state")[1]
        self.assertIn("local:tech-and-res", {m["id"] for m in state["mods"]})   # the job rescanned
        gh = state["github"]
        self.assertEqual(gh["mods"]["local:tech-and-res"]["repo"], "mattia2110/tech-and-res")
        self.assertEqual(gh["swaps"], [{"from": "ws:3472248460", "from_name": "Tech & Res", "from_source": "workshop", "to": "local:tech-and-res",
                                        "to_name": "Tech & Res", "meta_id": "tech.res"}])
        # Check mod updates: GitHub's newest commit differs
        self.api.sha = "d" * 40
        items = self.post("/api/mod-updates", {})[1]
        gi = [i for i in items if i.get("kind") == "github"]
        self.assertEqual([(i["id"], i["status"]) for i in gi], [("local:tech-and-res", "update")])
        # the daily automatic check never asks GitHub
        self.hub.settings.update(mod_update_alerts=True)
        n = len(self.api.calls)
        self.post("/api/mod-updates", {"auto": True})
        self.assertEqual(len(self.api.calls), n)
        # update
        self.files = {**self.files, "common/a.txt": "two"}
        self.assertEqual(self.post("/api/github/update", {"id": "local:tech-and-res"})[0], 200)
        self.assertEqual(self.wait_job()["state"], "done")
        self.assertEqual((self.user() / "mod/tech-and-res/common/a.txt").read_text(), "two")
        self.assertEqual(self.post("/api/github/undo", {"id": "local:tech-and-res"})[0], 200)
        self.assertEqual(self.wait_job()["state"], "done")
        self.assertEqual((self.user() / "mod/tech-and-res/common/a.txt").read_text(), "one")
        # swap in one playset: same position, Workshop folder untouched; it makes no playset
        ws_files = sorted(p.name for p in (self.ws() / "3472248460").rglob("*"))
        pid = self.new_playset(["ws:3472248460", "local:other"])
        self.post(f"/api/playsets/{pid}/update", {"disabled": ["local:other"], "mod_notes": {"ws:3472248460": "why"}})
        n_playsets = len(self.req("GET", "/api/state")[1]["playsets"])
        st, ps, _ = self.post(f"/api/playsets/{pid}/swap-mod", {"from": "ws:3472248460", "to": "local:tech-and-res"})
        self.assertEqual(st, 200, ps)
        self.assertEqual((ps["mods"], ps["disabled"], ps["mod_notes"]), (["local:tech-and-res", "local:other"], ["local:other"], {"local:tech-and-res": "why"}))
        self.assertEqual(sorted(p.name for p in (self.ws() / "3472248460").rglob("*")), ws_files)
        self.assertEqual(len(self.req("GET", "/api/state")[1]["playsets"]), n_playsets + 0)   # still the playsets there were (the swap edits one in place)
        self.assertEqual(self.post(f"/api/playsets/{pid}/undo")[1]["mods"], ["ws:3472248460", "local:other"])   # one Undo step
        # the dependent mod finds the GitHub copy and no false "not enabled" error
        self.post(f"/api/playsets/{pid}/swap-mod", {"from": "ws:3472248460", "to": "local:tech-and-res"})
        an = self.req("GET", f"/api/analyse/{pid}?fast=1")[1]
        self.assertEqual([i for i in an["issues"] if i["code"] in ("disabled_dependency", "missing_dependency")], [])

    def test_swap_is_refused_when_it_is_not_the_same_mod_or_not_a_github_mod(self):
        self.post("/api/github/add", {"repo": "mattia2110/tech-and-res"})
        self.wait_job()
        pid = self.new_playset(["local:other"])
        self.assertEqual(self.post(f"/api/playsets/{pid}/swap-mod", {"from": "local:other", "to": "local:tech-and-res"})[0], 400)
        pid = self.new_playset(["ws:3472248460"])
        self.assertEqual(self.post(f"/api/playsets/{pid}/swap-mod", {"from": "ws:3472248460", "to": "local:other"})[0], 400)
        self.assertEqual(self.post(f"/api/playsets/{pid}/swap-mod", {"from": "ws:nope", "to": "local:tech-and-res"})[0], 400)
        self.assertEqual(self.post(f"/api/playsets/{pid}/swap-mod", {"from": "local:tech-and-res", "to": "local:tech-and-res"})[0], 400)

    def test_both_enabled_warns_in_analyse_naming_the_github_copy(self):
        self.post("/api/github/add", {"repo": "mattia2110/tech-and-res"})
        self.wait_job()
        pid = self.new_playset(["ws:3472248460", "local:tech-and-res"])
        an = self.req("GET", f"/api/analyse/{pid}?fast=1")[1]
        msg = [i["message"] for i in an["issues"] if i["code"] == "same_id"]
        self.assertEqual(len(msg), 2)
        self.assertIn("the GitHub copy", msg[0])
        self.assertIn("the Steam copy", msg[0])

    def test_bad_input_is_a_400_and_changes_nothing(self):
        for body in ({"repo": "https://evil.example/a/b"}, {"repo": "../../x"}, {}):
            self.assertEqual(self.post("/api/github/add", body)[0], 400)
        self.assertFalse((self.user() / "mod/b").exists())
        self.assertEqual(self.post("/api/github/skip", {"id": "local:other", "commit": "a" * 40})[0], 400)
        self.assertEqual(self.post("/api/github/unskip", {"id": "local:other"})[0], 400)
        self.assertEqual(self.post("/api/github/update", {"id": "local:other"})[0], 400)
        self.assertEqual(self.post("/api/github/forget", {"id": "local:other"})[0], 400)

    def test_uninstall_forgets_the_record_and_forget_keeps_the_files(self):
        self.post("/api/github/add", {"repo": "mattia2110/tech-and-res"})
        self.wait_job()
        st, r, _ = self.post("/api/mods/local:tech-and-res/uninstall")
        self.assertEqual(st, 200, r)
        self.assertEqual(self.req("GET", "/api/state")[1]["github"]["mods"], {})

    def test_other_games_with_modules_are_refused(self):
        st, r, _ = self.post("/api/github/lookup", {"repo": "a/b"}, game=games.GAMES["bannerlord"])
        self.assertEqual(st, 400)
        self.assertIn("Modules", r["error"])

    def test_a_scan_does_not_list_git_files_as_mod_content(self):
        from modmanager import scan
        d = self.user() / "mod/g"
        (d / ".git").mkdir(parents=True)
        (d / ".git/x").write_text("1")
        (d / ".gitignore").write_text("1")
        (d / "common").mkdir()
        (d / "common/a.txt").write_text("1")
        self.assertEqual(list(scan.list_files(d)), ["common/a.txt"])


if __name__ == "__main__":
    unittest.main()
