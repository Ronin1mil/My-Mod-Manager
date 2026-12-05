"""The docs stay true to the code: every API route is in docs/12-api.md, and the files the docs name exist."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# named in the docs on purpose but not in this repository
NOT_HERE = {
    "modmanager/_build.py",   # written by CI for nightly builds only (docs/19)
    "docs/generator-guide.md", "docs/known-limitations.md", "docs/architecture.md",   # the RNW repository's docs (docs/24)
    "docs/adr/0010-layered-worlds-and-a-generator-of-its-own.md",
}


def _read(p):
    return p.read_text(encoding="utf-8")


class Docs(unittest.TestCase):
    def test_every_api_route_is_documented(self):
        server = _read(ROOT / "modmanager" / "server.py")
        doc = " ".join(re.findall(r"`([^`]+)`", _read(ROOT / "docs" / "12-api.md")))
        names = set()
        for r in re.findall(r'parts\s*==\s*\[([^\]]+)\]', server):
            p = [x.strip(' "') for x in r.split(",")]
            if p[0] == "api" and len(p) > 1:
                names.add("/".join(p[1:]))
        names |= set(re.findall(r'parts\[\d\]\s*==\s*"([a-z][a-z0-9-]+)"', server))
        self.assertGreater(len(names), 30)
        self.assertEqual(sorted(n for n in names if n not in doc), [], "routes missing from docs/12-api.md")

    def test_documented_routes_exist(self):
        server = _read(ROOT / "modmanager" / "server.py")
        doc = _read(ROOT / "docs" / "12-api.md")
        missing = []
        for e in re.findall(r"^\| `(?:GET|POST|DELETE) ([^`]+)`", doc, re.M):
            for seg in re.split(r"[/ ]", re.sub(r"<[^>]*>", "", e.replace("/api/", ""))):
                if seg and seg != "api" and f'"{seg}"' not in server and f"'{seg}'" not in server:
                    missing.append(e)
        self.assertEqual(missing, [], "docs/12-api.md lists routes server.py does not have")

    def test_files_named_in_docs_exist(self):
        bad = []
        files = list((ROOT / "docs").glob("*.md")) + [ROOT / n for n in ("README.md", "CHANGELOG.md", "CLAUDE.md")]
        for f in files:
            if not f.is_file():
                continue
            for p in re.findall(r"(?<![\w/.])((?:modmanager|tests|tools|docs|\.github)/[\w./-]+\.(?:py|md|mjs|js|css|html|yml|sh|json))", _read(f)):
                if p not in NOT_HERE and not (ROOT / p).exists():
                    bad.append(f"{f.name}: {p}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
