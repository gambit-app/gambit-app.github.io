"""Check that the site is ready to publish: no placeholders left anywhere.

Usage: python tools/check_release.py   (checks site/ and site.json; exit 1 and a list if anything is left)
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DETAIL_PLACEHOLDERS = ["[PUBLISHER NAME]", "[CONTACT EMAIL]", "[STATE / COUNTRY]", "[WEBSITE]"]
FILL_TEXT = "to be added"
TEXT_SUFFIXES = {".html", ".txt", ".css", ".js", ".svg", ".json"}
REPO = re.compile(r"^[\w.-]+/[\w.-]+$")
FILL_ELEMENT = re.compile(r"<(?P<tag>[A-Za-z][A-Za-z0-9]*)\b[^>]*?\sdata-fill=\"(?P<fill>[^\"]*)\"[^>]*>(?P<text>[^<]*)", re.I)
FRAGMENT_DOWNLOAD = re.compile(r"<a\b[^>]*?\shref=\"(#v[^\"]*)\"", re.I)


def problems(site_dir, config):
    """Every reason the site cannot be published yet, one readable line each."""
    out = []
    repo = config.get("repo")
    if not isinstance(repo, str) or not REPO.fullmatch(repo) or repo == "OWNER/REPO":
        out.append(f'site.json: "repo" is not set to the real GitHub address (it is {repo!r})')
    for f in sorted(Path(site_dir).rglob("*")):
        if not f.is_file() or f.suffix.lower() not in TEXT_SUFFIXES:
            continue
        name = f.relative_to(site_dir).as_posix()
        text = f.read_text(encoding="utf-8", errors="replace")
        for token in DETAIL_PLACEHOLDERS:
            if token in text:
                out.append(f"{name}: still contains {token} ({text.count(token)}x)")
        if FILL_TEXT in text:
            out.append(f'{name}: still contains "{FILL_TEXT}"')
        if f.suffix.lower() == ".html":
            for m in FILL_ELEMENT.finditer(text):
                if FILL_TEXT in m["text"]:
                    out.append(f'{name}: data-fill="{m["fill"]}" still shows "{m["text"].strip()}"')
            for m in FRAGMENT_DOWNLOAD.finditer(text):
                out.append(f'{name}: download link still points at {m[1]}')
    return out


def main():
    config = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
    found = problems(ROOT / "site", config)
    for line in found:
        print(line)
    if found:
        print(f"{len(found)} problem(s): not ready to publish.")
        sys.exit(1)
    print("Ready: no placeholders left.")


if __name__ == "__main__":
    main()
