# gambit website

Static site for gambit, a Windows desktop assistant. Hand-written HTML, one CSS file and one small script (the home page bar demo) in `site/`.

- `site/`: the pages, `css/site.css`, favicon, third-party notices. This folder is what GitHub Pages publishes.
- `tests/test_site.py`: rule checks (no outside requests, links work, no tracking, no unreleased version).
- `tools/`: small Python helpers: `fill_downloads.py` (sizes, checksums and links from the installers in `releases/`), `import_legal.py` (Privacy and Terms pages from the exported legal text), `check_release.py` (lists any placeholder still left).
- `.github/workflows/pages.yml`: publishes `site/` to GitHub Pages on push to `main`.

Run these from this folder:

    python -m pytest -q
    python tools/fill_downloads.py
    python tools/import_legal.py <folder from "python -m app.legal">
    python tools/check_release.py

The publish workflow runs `check_release.py` and the tests before it deploys, so a push with placeholders left does not go live.

Uses only the Python standard library plus pytest. All links in `site/` are relative so the site works under `<user>.github.io/<repo>/`.
