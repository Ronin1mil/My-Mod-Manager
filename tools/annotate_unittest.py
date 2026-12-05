"""CI only: turn each FAIL / ERROR block of a saved unittest log into a GitHub "::error::" annotation.
Annotations can be read without signing in to GitHub, unlike the job logs.

    python tools/annotate_unittest.py unittest.log
"""
import re
import sys


def blocks(text):
    """[(title, body)] for every FAIL / ERROR block."""
    out = []
    for b in re.findall(r"^={20,}\n((?:FAIL|ERROR):.*?)(?=^={20,}|^-{20,}\nRan )", text, re.S | re.M):
        title, _, body = b.partition("\n")
        out.append((title.strip(), body.strip("-\n ")))
    return out


def esc(s):
    return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main(path):
    text = open(path, encoding="utf-8", errors="replace").read()
    found = blocks(text)
    for title, body in found[:20]:
        print(f"::error title={esc(title)}::{esc(body[-4000:])}")
    if not found:
        tail = "\n".join(text.splitlines()[-40:])
        print(f"::error title=unit tests (no FAIL/ERROR block, last lines)::{esc(tail)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
