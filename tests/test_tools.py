"""Tests for tools/fill_downloads.py, using a temporary site and fake installers."""
import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import fill_downloads  # noqa: E402

CONFIG = {
    "repo": "someone/somewhere",
    "releases": [
        {"version": "1.2", "name": "gambit", "file": "gambit-1.2-Setup.exe", "date": "2026-12-18"},
        {"version": "1.0", "name": "Artificial Manager", "file": "Artificial-Manager-1.0-Setup.exe", "date": "2026-12-17"},
    ],
}

PAGE = (
    "<!DOCTYPE html>\r\n<html><body>\r\n"
    '<a class="btn" data-fill="url-1.2" href="#v1.2">Download</a>\n'
    '<p>Size: <span data-fill="size-1.2">size to be added</span></p>\n'
    '<code data-fill="sha256-1.2">checksum to be added</code>\n'
    '<a class="btn" data-fill="url-1.0" href="#v1.0">Download</a>\n'
    '<span data-fill="size-1.0">?</span> <code data-fill="sha256-1.0">?</code>\n'
    "<p>untouched &amp; <b>bytes</b>  </p>\n</body></html>\n"
)

BYTES = {
    "gambit-1.2-Setup.exe": b"a" * (3 * 1024 * 1024 + 500000),   # 3.48 MiB -> 3 MB
    "Artificial-Manager-1.0-Setup.exe": b"hello installer",
}


@pytest.fixture
def env(tmp_path):
    site = tmp_path / "site"
    rel = tmp_path / "releases"
    site.mkdir()
    rel.mkdir()
    (site / "downloads.html").write_bytes(PAGE.encode("utf-8"))
    (site / "other.html").write_bytes(b"<p>no fill here</p>\n")
    for name, data in BYTES.items():
        (rel / name).write_bytes(data)
    return site, rel


def test_fill_writes_hash_and_size_from_the_file(env):
    site, rel = env
    changed = fill_downloads.fill(site, rel, CONFIG)
    text = (site / "downloads.html").read_bytes().decode("utf-8")
    assert changed == [str(site / "downloads.html")] or [Path(c).name for c in changed] == ["downloads.html"]
    for name, data in BYTES.items():
        assert hashlib.sha256(data).hexdigest() in text
    assert '<span data-fill="size-1.2">3 MB</span>' in text
    assert '<span data-fill="size-1.0">0 MB</span>' in text
    assert "to be added" not in text
    # Everything outside the filled values is byte-identical (CRLF, entities, spacing).
    assert text.startswith("<!DOCTYPE html>\r\n<html><body>\r\n")
    assert "<p>untouched &amp; <b>bytes</b>  </p>\n</body></html>\n" in text
    assert (site / "other.html").read_bytes() == b"<p>no fill here</p>\n"


def test_fill_sets_release_urls_from_the_repo_setting(env):
    site, rel = env
    fill_downloads.fill(site, rel, CONFIG)
    text = (site / "downloads.html").read_text(encoding="utf-8")
    assert ('<a class="btn" data-fill="url-1.2" href="https://github.com/someone/somewhere/'
            'releases/download/v1.2/gambit-1.2-Setup.exe">Download</a>') in text
    assert 'href="https://github.com/someone/somewhere/releases/download/v1.0/Artificial-Manager-1.0-Setup.exe"' in text
    cfg = dict(CONFIG, repo="x/y")
    fill_downloads.fill(site, rel, cfg)
    assert "github.com/x/y/releases/download/v1.2/" in (site / "downloads.html").read_text(encoding="utf-8")


def test_fill_is_repeatable(env):
    site, rel = env
    assert fill_downloads.fill(site, rel, CONFIG)
    first = (site / "downloads.html").read_bytes()
    assert fill_downloads.fill(site, rel, CONFIG) == []
    assert (site / "downloads.html").read_bytes() == first


def test_missing_installer_is_an_error(env):
    site, rel = env
    (rel / "gambit-1.2-Setup.exe").unlink()
    before = (site / "downloads.html").read_bytes()
    with pytest.raises(SystemExit) as e:
        fill_downloads.fill(site, rel, CONFIG)
    assert "gambit-1.2-Setup.exe" in str(e.value)
    assert (site / "downloads.html").read_bytes() == before


def test_unknown_version_or_kind_is_an_error(env):
    site, rel = env
    (site / "downloads.html").write_bytes(b'<span data-fill="size-9.9">x</span>')
    with pytest.raises(SystemExit):
        fill_downloads.fill(site, rel, CONFIG)


# ---- the real Downloads page ----

def _downloads():
    return (ROOT / "site" / "downloads.html").read_text(encoding="utf-8")


def test_downloads_has_a_section_per_version_newest_first():
    html = _downloads()
    pos = [html.find(f'id="v{v}"') for v in ("1.2", "1.1", "1.0")]
    assert all(p > 0 for p in pos) and pos == sorted(pos)
    assert 'id="checksums"' in html
    assert "Artificial Manager 1.0, gambit&rsquo;s first version" in html or "Artificial Manager 1.0, gambit's first version" in html


def test_downloads_recommends_only_1_2():
    html = _downloads()
    assert html.count("Recommended") == 1
    assert html.index("Recommended") < html.index('id="v1.1"')


def test_every_version_has_fill_slots():
    html = _downloads()
    for v in ("1.2", "1.1", "1.0"):
        for kind in ("url", "size", "sha256"):
            assert f'data-fill="{kind}-{v}"' in html


def test_downloads_has_shared_notes():
    html = _downloads()
    for text in ("Windows 10 or 11", "SmartScreen", "More info", "Run anyway",
                 "Get-FileHash .\\gambit-1.2-Setup.exe", "one version at a time"):
        assert text in html


def test_site_json_matches_the_pages():
    import json
    cfg = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
    assert [r["version"] for r in cfg["releases"]] == ["1.2", "1.1", "1.0"]
    html = _downloads()
    for r in cfg["releases"]:
        assert r["file"] in html


# ---- fix round 1 ----

@pytest.mark.parametrize("repo", ["OWNER/REPO", "", "nonsense", "a/b/c", "has space/x"])
def test_unset_or_malformed_repo_is_an_error(env, repo):
    site, rel = env
    before = (site / "downloads.html").read_bytes()
    with pytest.raises(SystemExit) as e:
        fill_downloads.fill(site, rel, dict(CONFIG, repo=repo))
    assert "repo" in str(e.value).lower()
    assert (site / "downloads.html").read_bytes() == before


@pytest.mark.parametrize("attr", ['data-fill="Size-1.2"', 'data-fill="size1.2"', "data-fill='size-1.2'",
                                  'DATA-FILL="size-1.2"', "data-fill=size-1.2", 'data-fill=""'])
def test_malformed_data_fill_is_an_error(env, attr):
    site, rel = env
    bad = PAGE.replace('data-fill="size-1.2"', attr)
    (site / "downloads.html").write_bytes(bad.encode("utf-8"))
    with pytest.raises(SystemExit) as e:
        fill_downloads.fill(site, rel, CONFIG)
    assert "downloads.html" in str(e.value)
    assert (site / "downloads.html").read_bytes() == bad.encode("utf-8")


def test_nested_markup_in_a_text_filled_element_is_an_error(env):
    site, rel = env
    bad = '<dd data-fill="size-1.2">old <b>x</b> tail</dd>\n'
    (site / "downloads.html").write_bytes(bad.encode("utf-8"))
    with pytest.raises(SystemExit) as e:
        fill_downloads.fill(site, rel, CONFIG)
    assert "downloads.html" in str(e.value)
    assert (site / "downloads.html").read_bytes() == bad.encode("utf-8")


# ---- fix round 2 ----

@pytest.mark.parametrize("page", ['<span DATA-FILL="size-1.2">x</span>\n',
                                  '<span data-fill ="size-1.2">x</span>\n',
                                  '<span data-fill= "size-1.2">x</span>\n',
                                  '<span class="a" data-fill="size-1.2" data-fill="size-1.0">x</span>\n'])
def test_only_malformed_or_doubled_fill_attribute_is_an_error(env, page):
    site, rel = env
    (site / "downloads.html").write_bytes(page.encode("utf-8"))
    with pytest.raises(SystemExit) as e:
        fill_downloads.fill(site, rel, CONFIG)
    assert "downloads.html" in str(e.value)
    assert (site / "downloads.html").read_bytes() == page.encode("utf-8")


@pytest.mark.parametrize("repo", ["owner/repo\n", 5, None, ["a", "b"]])
def test_repo_must_be_an_exact_string(env, repo):
    site, rel = env
    with pytest.raises(SystemExit):
        fill_downloads.fill(site, rel, dict(CONFIG, repo=repo))


# ================= tools/import_legal.py =================
import re  # noqa: E402
from html.parser import HTMLParser  # noqa: E402

import import_legal  # noqa: E402

LEGAL_PAGE = (
    "<html><body>\n<h1>Keep me</h1>\n"
    "<section id=\"terms\">\n<!-- legal:terms:start -->\nOLD TERMS\n<!-- legal:terms:end -->\n</section>\n"
    "<section id=\"eula\">\n<!-- legal:eula:start --><!-- legal:eula:end -->\n</section>\n"
    "<p>Keep me too</p>\n</body></html>\n"
)
OPTIONAL_END = {"p", "li", "td", "th", "tr", "thead", "tbody"}
VOIDS = {"br", "hr", "meta", "link", "img", "input"}


def _balanced(fragment):
    """True when every opened element in the fragment is closed by an explicit end tag, in order."""
    stack, ok = [], True

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag not in VOIDS:
                stack.append(tag)

        def handle_endtag(self, tag):
            nonlocal ok
            if not stack or stack.pop() != tag:
                ok = False

    p = P()
    p.feed(fragment)
    p.close()
    return ok and not stack


def _ids(fragment):
    found = []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if dict(attrs).get("id"):
                found.append(dict(attrs)["id"])

    P().feed(fragment)
    return found


def _page(tmp_path, text=LEGAL_PAGE):
    p = tmp_path / "legal.html"
    p.write_bytes(text.encode("utf-8"))
    return p


def test_put_replaces_only_between_markers(tmp_path):
    p = _page(tmp_path)
    import_legal.put(p, "<h1>Terms</h1><p>Hello &amp; welcome</p>", "terms")
    text = p.read_text(encoding="utf-8")
    assert "OLD TERMS" not in text
    assert ('<!-- legal:terms:start -->\n<div class="legal-text">' in text)
    assert "<p>Hello &amp; welcome</p></div>\n<!-- legal:terms:end -->" in text
    # everything outside the terms markers is untouched, including the other (empty) pair
    assert text.startswith("<html><body>\n<h1>Keep me</h1>\n<section id=\"terms\">\n")
    assert text.endswith("<section id=\"eula\">\n<!-- legal:eula:start --><!-- legal:eula:end -->\n</section>\n"
                         "<p>Keep me too</p>\n</body></html>\n")
    assert "\r" not in text


def test_put_is_repeatable(tmp_path):
    p = _page(tmp_path)
    import_legal.put(p, "<p>one</p>", "terms")
    first = p.read_bytes()
    import_legal.put(p, "<p>one</p>", "terms")
    assert p.read_bytes() == first
    import_legal.put(p, "<p>two</p>", "terms")
    assert b"<p>two</p>" in p.read_bytes() and b"<p>one</p>" not in p.read_bytes()
    assert p.read_bytes().count(b"legal:terms:start") == 1


@pytest.mark.parametrize("text", [
    "<p>no markers</p>",
    "<!-- legal:terms:start -->only a start",
    "only an end <!-- legal:terms:end -->",
    "<!-- legal:terms:end --> backwards <!-- legal:terms:start -->",
    "<!-- legal:terms:start -->a<!-- legal:terms:end --><!-- legal:terms:start -->b<!-- legal:terms:end -->",
])
def test_missing_or_broken_marker_is_an_error(tmp_path, text):
    p = _page(tmp_path, text)
    before = p.read_bytes()
    with pytest.raises(SystemExit) as e:
        import_legal.put(p, "<p>x</p>", "terms")
    assert "terms" in str(e.value)
    assert p.read_bytes() == before


def test_put_closes_every_element_it_opens(tmp_path):
    p = _page(tmp_path)
    import_legal.put(p, "<h2>A</h2><p>a<p>b<ul><li>x<li>y</ul><table><tr><th>h<th>i<tr><td>1<td>2</table>", "terms")
    text = p.read_text(encoding="utf-8")
    inner = text[text.index('<div class="legal-text">'):text.index("<!-- legal:terms:end -->")]
    assert _balanced(inner), inner
    assert "<p>a</p>" in inner and "<p>b</p>" in inner and "<li>x</li>" in inner and "<td>2</td>" in inner


def test_normalise_rejects_what_cannot_be_made_well_formed():
    for bad in ["<p>a</strong>", "<p><strong>a</p>", "<div><p>a</div></div>"]:
        with pytest.raises(SystemExit):
            import_legal.normalise(bad, "terms")


def test_normalise_rejects_scripts_embeds_and_forms():
    for bad in ["<script>x()</script>", "<iframe src=a.html></iframe>", "<style>p{}</style>",
                "<form action='x'></form>", "<object></object>", "<img src=x.png>"]:
        with pytest.raises(SystemExit):
            import_legal.normalise(bad, "terms")


def test_normalise_drops_event_and_style_attributes_and_keeps_text_escaped():
    out = import_legal.normalise('<p onclick="x()" style="color:red">a &lt; b &amp; c</p>', "terms")
    assert out == "<p>a &lt; b &amp; c</p>"


def test_headings_move_down_one_level_so_the_page_keeps_one_h1():
    out = import_legal.normalise("<h1>T</h1><h2>S</h2><h5>x</h5><h6>y</h6>", "terms")
    assert "<h1" not in out
    assert "<h2>T</h2><h3>S</h3><h6>x</h6><h6>y</h6>" == out


def test_ids_and_same_page_links_get_the_marker_prefix():
    out = import_legal.normalise('<h2 id="s1">A</h2><p><a href="#s1">see</a> '
                                 '<a href="mailto:a@b.example">m</a> <a href="https://x.example/y">o</a></p>', "eula")
    assert 'id="eula-s1"' in out
    assert 'href="#eula-s1"' in out
    assert 'href="mailto:a@b.example"' in out and 'href="https://x.example/y"' in out


def test_same_id_in_two_documents_does_not_collide(tmp_path):
    p = _page(tmp_path)
    import_legal.put(p, '<h2 id="s1">A</h2>', "terms")
    import_legal.put(p, '<h2 id="s1">B</h2>', "eula")
    ids = _ids(p.read_text(encoding="utf-8"))
    assert sorted(ids) == ["eula", "eula-s1", "terms", "terms-s1"]


def test_tables_scroll_inside_their_own_container():
    out = import_legal.normalise("<table><tr><td>a</td></tr></table>", "privacy")
    assert out.startswith('<div class="table-scroll"') and out.endswith("</table></div>")
    assert _balanced(out)


def test_body_of_reads_body_then_main_then_the_whole_fragment():
    assert import_legal.body_of("<html><head><title>T</title></head><body><p>b</p></body></html>").strip() == "<p>b</p>"
    assert import_legal.body_of("<main><p>m</p></main><footer>f</footer>").strip() == "<p>m</p>"
    frag = "<!DOCTYPE html><meta charset=utf-8><title>gambit terms</title>\n<h1>x</h1>\n<p>y</p>\n"
    out = import_legal.normalise(import_legal.body_of(frag), "terms")
    assert "title" not in out and "meta" not in out and "gambit terms" not in out
    assert out.startswith("<h2>x</h2>")


def _export(tmp_path, notices=True):
    src = tmp_path / "export"
    src.mkdir()
    frag = "<!DOCTYPE html><meta charset=utf-8><title>t</title>\n<h1>{n}</h1>\n<p>Text of {n}\n"
    for name in ("TERMS", "EULA", "PRIVACY"):
        (src / f"{name}.html").write_text(frag.format(n=name), encoding="utf-8")
    if notices:
        (src / "THIRD-PARTY-NOTICES.txt").write_bytes(b"line one\r\nline two\r\n")
    site = tmp_path / "site"
    site.mkdir()
    (site / "privacy.html").write_bytes(b"<!-- legal:privacy:start --><!-- legal:privacy:end -->\n")
    (site / "legal.html").write_bytes(
        b"<!-- legal:terms:start --><!-- legal:terms:end -->\n<!-- legal:eula:start --><!-- legal:eula:end -->\n")
    return src, site


def test_import_all_fills_both_pages_and_copies_the_notices_with_lf(tmp_path):
    src, site = _export(tmp_path)
    import_legal.import_all(src, site)
    assert "<h2>PRIVACY</h2>" in (site / "privacy.html").read_text(encoding="utf-8")
    legal = (site / "legal.html").read_text(encoding="utf-8")
    assert "<h2>TERMS</h2>" in legal and "<h2>EULA</h2>" in legal
    assert (site / "THIRD-PARTY-NOTICES.txt").read_bytes() == b"line one\nline two\n"


def test_import_all_changes_nothing_if_a_file_is_missing(tmp_path):
    src, site = _export(tmp_path, notices=False)
    before = {f.name: f.read_bytes() for f in site.iterdir()}
    with pytest.raises(SystemExit) as e:
        import_legal.import_all(src, site)
    assert "THIRD-PARTY-NOTICES.txt" in str(e.value)
    assert {f.name: f.read_bytes() for f in site.iterdir()} == before


# ---- the real pages ----

def _site_text(name):
    return (ROOT / "site" / name).read_text(encoding="utf-8")


def _legal_block(html, marker):
    m = re.search(rf"<!-- legal:{marker}:start -->(.*?)<!-- legal:{marker}:end -->", html, re.S)
    assert m, marker
    return m.group(1)


def test_real_privacy_page_holds_the_notice():
    block = _legal_block(_site_text("privacy.html"), "privacy")
    assert block.strip().startswith('<div class="legal-text">') and _balanced(block)
    assert "<strong>We don't collect anything.</strong>" in block


def test_real_legal_page_holds_terms_and_eula_under_their_ids():
    html = _site_text("legal.html")
    for marker in ("terms", "eula"):
        block = _legal_block(html, marker)
        assert _balanced(block) and len(block) > 1000, marker
        assert re.search(rf'<section id="{marker}"[^>]*>\s*<!-- legal:{marker}:start -->', html), marker
    ids = _ids(html)
    assert len(ids) == len(set(ids))


def test_real_legal_text_has_balanced_markup():
    for name in ("privacy.html", "legal.html"):
        html = _site_text(name)
        body = html[html.index(">", html.index("<main")) + 1:html.index("</main>")]
        assert _balanced(body), name


def test_real_notices_file_is_the_1_2_notices_with_lf():
    data = (ROOT / "site" / "THIRD-PARTY-NOTICES.txt").read_bytes()
    assert len(data) > 100_000 and b"\r" not in data
    assert b"Placeholder" not in data[:2000]


def test_legal_page_says_each_installer_ships_its_own_notices():
    assert "Each installer" in _site_text("legal.html")


# ================= tools/check_release.py =================
import check_release  # noqa: E402

GOOD_CONFIG = {"repo": "someone/somewhere", "releases": []}
CLEAN_PAGE = ('<p>Hello</p><a href="mailto:me@example.org">me@example.org</a>'
              '<a class="btn" data-fill="url-1.2" href="https://github.com/someone/somewhere/releases/download/v1.2/x.exe">Download</a>'
              '<dd data-fill="size-1.2">4 MB</dd>')


def _site(tmp_path, page=CLEAN_PAGE, **extra):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text(page, encoding="utf-8")
    for name, text in extra.items():
        (site / name.replace("_", ".")).write_text(text, encoding="utf-8")
    return site


def test_clean_site_has_no_release_problems(tmp_path):
    assert check_release.problems(_site(tmp_path), GOOD_CONFIG) == []


@pytest.mark.parametrize("token", ["[PUBLISHER NAME]", "[CONTACT EMAIL]", "[STATE / COUNTRY]", "[WEBSITE]"])
def test_detail_placeholders_are_reported(tmp_path, token):
    site = _site(tmp_path, CLEAN_PAGE + f"<p>by {token}</p>")
    out = check_release.problems(site, GOOD_CONFIG)
    assert len(out) == 1 and token in out[0] and "index.html" in out[0]


def test_placeholder_in_a_mailto_and_in_a_text_file_is_reported(tmp_path):
    site = _site(tmp_path, CLEAN_PAGE + '<a href="mailto:[CONTACT EMAIL]">x</a>', NOTICES_txt="by [PUBLISHER NAME]")
    out = check_release.problems(site, GOOD_CONFIG)
    assert any("index.html" in o and "[CONTACT EMAIL]" in o for o in out)
    assert any("NOTICES.txt" in o and "[PUBLISHER NAME]" in o for o in out)


def test_fill_placeholder_text_is_reported(tmp_path):
    site = _site(tmp_path, CLEAN_PAGE + '<dd data-fill="size-1.1">size to be added</dd><p>checksum to be added</p>')
    out = check_release.problems(site, GOOD_CONFIG)
    assert len([o for o in out if "to be added" in o]) >= 1
    assert any("data-fill" in o for o in out)


def test_unset_or_invalid_repo_is_reported(tmp_path):
    site = _site(tmp_path)
    for repo in ["OWNER/REPO", "", "nonsense", None]:
        out = check_release.problems(site, {"repo": repo})
        assert len(out) == 1 and "repo" in out[0], repo


def test_download_link_still_pointing_at_a_fragment_is_reported(tmp_path):
    site = _site(tmp_path, CLEAN_PAGE + '<a class="btn" data-fill="url-1.0" href="#v1.0">Download</a>')
    out = check_release.problems(site, GOOD_CONFIG)
    assert any('#v1.0' in o for o in out)


def test_real_site_check_runs_in_any_state():
    # Whether placeholders are still there (before publishing) or filled (after),
    # the check must run and give a list of readable lines.
    import json
    config = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
    out = check_release.problems(ROOT / "site", config)
    assert isinstance(out, list) and all(isinstance(line, str) for line in out)
