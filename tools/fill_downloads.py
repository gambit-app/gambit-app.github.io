"""Fill sizes, checksums and download links into the site pages.

Elements carrying data-fill="<kind>-<version>" are rewritten from the installer
files: kind "size" and "sha256" replace the element's text, kind "url" sets its
href. Every other byte of every page is left as it was.

Usage: python tools/fill_downloads.py   (uses site/, releases/ and site.json)
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# <tag ... data-fill="kind-version" ...>text</tag>   (the text holds no markup)
ELEMENT = re.compile(
    r'(?P<open><(?P<tag>[A-Za-z][A-Za-z0-9]*)\b[^>]*?\sdata-fill="(?P<kind>[a-z0-9]+)-(?P<version>[^"]+)"[^>]*>)'
    r'(?P<text>[^<]*)'
    r'(?P<close></(?P=tag)\s*>)?'
)
REPO = re.compile(r"^[\w.-]+/[\w.-]+$")
# any start tag that mentions data-fill at all, in any case or quoting
ANY_FILL_TAG = re.compile(r"<[A-Za-z][^>]*?\sdata-fill\b[^>]*>", re.I)
HREF = re.compile(r'(\shref=")[^"]*(")')


def _release(config, version, where):
    for r in config["releases"]:
        if r["version"] == version:
            return r
    raise SystemExit(f"{where}: data-fill names version {version}, which is not in site.json")


def _facts(release, releases_dir):
    path = Path(releases_dir) / release["file"]
    if not path.is_file():
        raise SystemExit(f"Installer not found: {release['file']} (looked in {releases_dir})")
    data = path.read_bytes()
    return {"size": f"{round(len(data) / 1024 / 1024)} MB", "sha256": hashlib.sha256(data).hexdigest()}


def fill(site_dir, releases_dir, config):
    """Rewrite every data-fill element in the pages. Returns the files that changed."""
    repo = config.get("repo")
    if not isinstance(repo, str) or not REPO.fullmatch(repo) or repo == "OWNER/REPO":
        raise SystemExit(f"site.json: set \"repo\" to the real GitHub address (owner/name); it is '{repo}'")
    site_dir = Path(site_dir)
    pages = {}
    for page in sorted(site_dir.glob("*.html")):
        text = page.read_bytes().decode("utf-8")
        if ANY_FILL_TAG.search(text):
            pages[page] = text

    cache = {}

    def value(kind, version, page):
        release = _release(config, version, page.name)
        if kind == "url":
            return f"https://github.com/{config['repo']}/releases/download/v{version}/{release['file']}"
        if kind not in ("size", "sha256"):
            raise SystemExit(f"{page.name}: unknown data-fill kind '{kind}'")
        if version not in cache:
            cache[version] = _facts(release, releases_dir)
        return cache[version][kind]

    results = {}
    for page, text in pages.items():
        for tag in ANY_FILL_TAG.finditer(text):
            if len(re.findall(r"\sdata-fill\b", tag.group(0), re.I)) > 1 or not ELEMENT.match(tag.string, tag.start()):
                raise SystemExit(f"{page.name}: can't read this data-fill: {tag.group(0)}")
        def repl(m):
            v = value(m["kind"], m["version"], page)
            if m["kind"] != "url" and not m["close"]:
                raise SystemExit(f"{page.name}: data-fill=\"{m['kind']}-{m['version']}\" element must hold plain text only, no nested markup")
            if m["kind"] == "url":
                opening = m["open"]
                if HREF.search(opening):
                    opening = HREF.sub(lambda h: h[1] + v + h[2], opening, count=1)
                else:
                    opening = opening[:-1] + f' href="{v}">'
                return opening + m["text"] + (m["close"] or "")
            return m["open"] + v + (m["close"] or "")

        results[page] = ELEMENT.sub(repl, text)

    changed = []
    for page, new in results.items():
        if new != pages[page]:
            page.write_bytes(new.encode("utf-8"))
            changed.append(str(page))
    return changed


def main():
    config = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
    changed = fill(ROOT / "site", ROOT / "releases", config)
    print("Changed: " + ", ".join(changed) if changed else "Nothing to change.")


if __name__ == "__main__":
    main()
