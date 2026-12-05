"""Run the checks CI runs (.github/workflows/ci.yml), here, and write what failed to ci-local-errors.log.

    py -3 tools/ci_local.py              everything: unit tests, pyflakes, every browser end-to-end test
    py -3 tools/ci_local.py unit e2e     only these parts (unit, lint, e2e)
    py -3 tools/ci_local.py e2e:ui       only the browser tests whose file name contains "ui"

The log starts with one line per check (PASS / FAIL / SKIPPED and the seconds it took), then the error text of each failure:
the failing tests' tracebacks for the unit tests, the last lines of output for the others. The Windows user name is written
as <user>. Needs for the browser tests: Node, and Playwright with its Chromium (`npm install --no-save playwright` and
`npx playwright install chromium` in this folder); for the lint: `py -3 -m pip install pyflakes==4.1.0`. A part whose tool is
missing is SKIPPED with the command that installs it.
"""
import datetime
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "ci-local-errors.log"
TAIL = 80   # lines of output kept per failed check


def redact(text):
    """The Windows user name and home folder never go into the log (see CLAUDE.md)."""
    home = str(Path.home())
    for h in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        text = text.replace(h, "<home>")
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if len(user) > 2:
        text = re.sub(re.escape(user), "<user>", text, flags=re.I)
    return text


LOCAL_ONLY_E2E = ("tests/e2e/wr-graphics.mjs",)


def e2e_commands():
    """The browser tests in the order ci.yml runs them: [(label, extra env, script path)]"""
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    out = []
    for m in re.finditer(r"^\s*- run: ((?:\w+=\S+ )*)node (tests/e2e/\S+\.mjs)\s*$", text, re.M):
        env = dict(kv.split("=", 1) for kv in m.group(1).split())
        label = " ".join([*(f"{k}={v}" for k, v in env.items()), m.group(2)])
        out.append((label, env, m.group(2)))
    for script in LOCAL_ONLY_E2E:   # browser tests that run here only, never on CI
        out.append((script + " (local only)", {}, script))
    return out


def run(cmd, env=None, timeout=900):
    t = time.time()
    try:
        p = subprocess.run(cmd, cwd=ROOT, env={**os.environ, **(env or {})}, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        code, out = p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as e:
        code, out = -1, f"{e.stdout or ''}{e.stderr or ''}\n*** timed out after {timeout} s"
    return code, out, time.time() - t


def unit_failures(out):
    """Only the FAIL / ERROR blocks of a unittest run (the passing tests' lines are noise)."""
    blocks = re.findall(r"^={20,}\n((?:FAIL|ERROR):.*?)(?=^={20,}|^-{20,}\nRan )", out, re.S | re.M)
    tail = re.findall(r"^Ran \d+ tests.*|^(?:OK|FAILED).*", out, re.M)
    return "\n".join(b.rstrip() + "\n" for b in blocks) + "\n".join(tail)


def main(argv):
    want = argv or ["unit", "lint", "e2e"]
    results, details = [], []
    py = sys.executable

    def record(name, status, secs, text=""):
        results.append(f"{status:7} {secs:6.1f} s  {name}")
        print(results[-1], flush=True)
        if text:
            details.append(f"\n{'=' * 100}\n{status}: {name}\n{'=' * 100}\n{text.rstrip()}\n")

    if "unit" in want:
        code, out, secs = run([py, "-m", "unittest", "discover", "-s", "tests"])
        record("unit tests", "PASS" if code == 0 else "FAIL", secs, "" if code == 0 else unit_failures(out) or out[-8000:])

    if "lint" in want:
        if subprocess.run([py, "-c", "import pyflakes"], capture_output=True).returncode:
            record("pyflakes", "SKIPPED", 0, "pyflakes is not installed: py -3 -m pip install pyflakes==4.1.0")
        else:
            code, out, secs = run([py, "-m", "pyflakes", "modmanager", "tests", "tools"])
            record("pyflakes", "PASS" if code == 0 else "FAIL", secs, "" if code == 0 else out)

    e2e_filters = [w.split(":", 1)[1] for w in want if w.startswith("e2e:")]
    if "e2e" in want or e2e_filters:
        node = shutil.which("node")
        has_pw = node and subprocess.run([node, "-e", "require.resolve('playwright')"], cwd=ROOT, capture_output=True).returncode == 0
        for label, env, script in e2e_commands():
            if e2e_filters and not any(f in script for f in e2e_filters):
                continue
            if not has_pw:
                record(label, "SKIPPED", 0, "" if results and "playwright" in results[-1] else
                       "Node or Playwright is missing: npm install --no-save playwright && npx playwright install chromium")
                continue
            code, out, secs = run([node, script], env={**env, "PYTHON": py, "BROWSER": "true"}, timeout=300)
            record(label, "PASS" if code == 0 else "FAIL", secs, "" if code == 0 else "\n".join(out.splitlines()[-TAIL:]))

    head = subprocess.run(["git", "log", "-1", "--format=%h %s"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    failed = sum(r.startswith("FAIL") for r in results)
    text = (f"Local CI run {datetime.datetime.now():%Y-%m-%d %H:%M:%S}, commit {head}\n"
            f"{failed} failed, {sum(r.startswith('PASS') for r in results)} passed, {sum(r.startswith('SKIPPED') for r in results)} skipped\n\n"
            + "\n".join(results) + "\n" + "".join(details))
    LOG.write_text(redact(text), encoding="utf-8")
    print(f"\n{failed} failed. Details: {LOG}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
