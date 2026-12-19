"""Rule checks for the gambit site. Standard library only."""
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
PAGE_NAMES = ["index.html", "features.html", "downloads.html", "privacy.html", "legal.html"]
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def pages():
    """Page file name -> HTML text."""
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(SITE.glob("*.html"))}


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchors = []      # (href, inside_legal_text)
        self.resources = []    # (tag, attr, value) for src, link href, srcset
        self.ids = set()
        self.styles = []       # inline style attrs and <style> blocks
        self._stack = []       # per open element: is it a .legal-text container
        self._in_style = False

    def _legal(self):
        return any(self._stack)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if "style" in a and a["style"]:
            self.styles.append(a["style"])
        if tag == "a" and "href" in a:
            self.anchors.append((a["href"], self._legal()))
        if tag == "link" and "href" in a:
            self.resources.append((tag, "href", a["href"]))
        for attr in ("src", "srcset"):
            if attr in a:
                self.resources.append((tag, attr, a[attr]))
        if tag == "style":
            self._in_style = True
        if tag not in VOID:
            self._stack.append("legal-text" in (a.get("class") or "").split())

    def handle_endtag(self, tag):
        if tag == "style":
            self._in_style = False
        if tag not in VOID and self._stack:
            self._stack.pop()

    def handle_data(self, data):
        if self._in_style:
            self.styles.append(data)


def parse(html):
    c = _Collector()
    c.feed(html)
    return c


def links(html):
    """Every <a href> in the page."""
    return [href for href, _ in parse(html).anchors]


def _is_external(url):
    u = url.strip()
    return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", u)) or u.startswith("//")


def _is_relative_path(url):
    u = url.strip()
    return not _is_external(u) and not u.startswith("/")


def test_all_five_pages_exist():
    assert sorted(pages()) == sorted(PAGE_NAMES)


def test_every_page_has_nav_and_footer():
    nav = {"features.html", "downloads.html", "privacy.html"}
    footer = {"legal.html#terms", "legal.html#eula", "privacy.html",
              "THIRD-PARTY-NOTICES.txt"}
    for name, html in pages().items():
        assert "<header" in html and "<footer" in html, name
        header = html[html.index("<header"):html.index("</header>")]
        foot = html[html.index("<footer"):html.index("</footer>")]
        assert "index.html" in links(header), name
        assert nav <= set(links(header)), name
        assert footer <= set(links(foot)), name
        assert any(l.startswith("mailto:") for l in links(foot)), name


def test_legal_page_has_fragment_targets():
    ids = parse(pages()["legal.html"]).ids
    assert {"terms", "eula"} <= ids


def test_internal_links_are_relative_and_exist():
    parsed = {n: parse(h) for n, h in pages().items()}
    for name, c in parsed.items():
        for href, _ in c.anchors:
            if href.startswith("mailto:") or _is_external(href):
                continue
            assert _is_relative_path(href) or href.startswith("#"), (name, href)
            path, _, frag = href.partition("#")
            target = name if path == "" else path
            assert (SITE / target).is_file(), (name, href)
            if frag:
                assert target in parsed, (name, href, "fragment on non-page")
                assert frag in parsed[target].ids, (name, href)


GITHUB_OK = re.compile(r"^https://github\.com/[\w.-]+/[\w.-]+(/?|/releases/download/.+)$")


def _github_allowed(url):
    return bool(GITHUB_OK.match(url))


def test_github_allowance_is_only_the_two_spec_forms():
    assert _github_allowed("https://github.com/someone/else")
    assert _github_allowed("https://github.com/someone/else/")
    assert _github_allowed("https://github.com/someone/else/releases/download/v1.2/x.exe")
    assert not _github_allowed("https://github.com/someone/else/issues")
    assert not _github_allowed("https://github.com/someone")
    assert not _github_allowed("https://github.com/someone/else/releases")


def test_no_outside_requests():
    for name, html in pages().items():
        c = parse(html)
        for tag, attr, value in c.resources:
            parts = [value] if attr != "srcset" else [s.split()[0] for s in value.split(",") if s.strip()]
            for v in parts:
                assert _is_relative_path(v), (name, tag, attr, v)
        for href, legal in c.anchors:
            if legal or href.startswith("mailto:"):
                continue
            assert _is_relative_path(href) or href.startswith("#") or _github_allowed(href), (name, href)
        for css in c.styles:
            for u in re.findall(r"url\(\s*['\"]?([^'\")]+)", css):
                assert _is_relative_path(u) or u.startswith("data:image/"), (name, u)
            for u in re.findall(r"@import\s+(?:url\()?\s*['\"]?([^'\");\s]+)", css):
                assert _is_relative_path(u), (name, u)
    for css_file in SITE.rglob("*.css"):
        text = css_file.read_text(encoding="utf-8")
        for u in re.findall(r"url\(\s*['\"]?([^'\")]+)", text):
            assert _is_relative_path(u) or u.startswith("data:image/"), (css_file.name, u)
        for u in re.findall(r"@import\s+(?:url\()?\s*['\"]?([^'\");\s]+)", text):
            assert _is_relative_path(u), (css_file.name, u)


BANNED_JS = ["document.cookie", "localStorage", "sessionStorage", "indexedDB", "gtag",
             "dataLayer", "fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource"]
BANNED_TAGS = {"iframe", "embed", "object"}


class _TrackScan(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.problems = []
        self.scripts = []
        self._in_script = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in BANNED_TAGS:
            self.problems.append("<%s>" % tag)
        if tag == "form" and _is_external(a.get("action") or ""):
            self.problems.append("<form> with off-site action")
        if tag == "meta" and (a.get("http-equiv") or "").lower() == "refresh":
            self.problems.append("meta refresh")
        if tag == "script":
            self._in_script = True
            self.scripts.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_script = False

    def handle_data(self, data):
        if self._in_script:
            self.scripts[-1] += data


def tracking_problems(html=None, js=None):
    """Tracking code or tags in a page (html) and/or a script file (js). Prose is ignored."""
    problems, bodies = [], []
    if html is not None:
        scan = _TrackScan()
        scan.feed(html)
        problems += scan.problems
        bodies += scan.scripts
    if js is not None:
        bodies.append(js)
    for body in bodies:
        problems += [w for w in BANNED_JS if w in body]
    return problems


def test_no_tracking():
    for name, html in pages().items():
        assert tracking_problems(html=html) == [], name
    for f in SITE.rglob("*.js"):
        assert tracking_problems(js=f.read_text(encoding="utf-8")) == [], f.name


def test_tracking_check_ignores_prose_but_catches_code():
    assert tracking_problems(html="<p>gambit uses no cookies and no analytics</p>") == []
    assert tracking_problems(html="<script>document.cookie = 'a=1'</script>") == ["document.cookie"]
    assert tracking_problems(js="fetch('x')") == ["fetch("]
    assert tracking_problems(html="<iframe src='a.html'></iframe>") == ["<iframe>"]
    assert tracking_problems(html="<form action='https://x.example/'></form>")
    assert tracking_problems(html="<form action='a.html'></form>") == []
    assert tracking_problems(html="<meta http-equiv='refresh' content='0'>")


UNRELEASED = re.compile(r"(?<![\d.])1\.3(?![\d])")


def test_unreleased_version_matcher():
    for ok in ["41.3 MB", "3.11.3", "11.3rem", "1.30", "2.1.3"]:
        assert not UNRELEASED.search(ok), ok
    for bad in ["1.3", "v1.3", "gambit 1.3", "Download 1.3 now", "(1.3)"]:
        assert UNRELEASED.search(bad), bad


# The third-party notices quote other projects' own numbers ("1.3 thru 1.5.2", "version 1.3.2.1"), so the
# plain "1.3" check skips that file; legal text is held to the narrower rule that it never names a gambit
# version 1.3 ("gambit 1.3", "version 1.3", "v1.3").
NOTICES_FILE = "THIRD-PARTY-NOTICES.txt"
NAMES_UNRELEASED = re.compile(
    r"(?:\b(?:gambit|Artificial Manager)[\s-]*v?|\bv)1\.3(?!\d)"                       # gambit's own names: any tail
    r"|\b(?:versions?|releases?)\s+(?:[\d.]+\s*(?:,|and|or|&)\s*)*1\.3(?!\d|\.\d)",   # others quote 1.3.2.1
    re.I)


def test_no_unreleased_version():
    for f in SITE.rglob("*"):
        if f.is_file() and f.suffix in {".html", ".css", ".js", ".txt", ".svg"} and f.name != NOTICES_FILE:
            assert not UNRELEASED.search(f.read_text(encoding="utf-8")), f.name


def test_unreleased_version_in_legal_text_matcher():
    for bad in ["gambit 1.3", "gambit-1.3", "Artificial Manager 1.3", "version 1.3", "Version 1.3.", "v1.3", "release 1.3",
                "gambit 1.3.0", "v1.3.0", "Artificial Manager 1.3.1", "gambit-v1.3.2", "versions 1.2 and 1.3",
                "versions 1.0, 1.1 and 1.3"]:
        assert NAMES_UNRELEASED.search(bad), bad
    for ok in ["version 1.3.2.1, February", "1.3 thru 1.5.2", "section 1.3", "gambit 1.2", "version 1.30", "1.3. Contribution"]:
        assert not NAMES_UNRELEASED.search(ok), ok


def test_legal_text_and_notices_name_no_unreleased_gambit_version():
    for f in [*SITE.glob("*.html"), SITE / NOTICES_FILE]:
        assert not NAMES_UNRELEASED.search(f.read_text(encoding="utf-8")), f.name


# ---- What can it do (features.html) ----
FEATURE_IDS = ["talk", "hands-free", "apps", "browser", "youtube", "files-and-notes", "memory",
               "watching", "keep-going", "quick", "brains", "safety", "bar"]
FEATURE_PARTS = ["What it does", "How to use it", "Try saying", "Can't do yet"]
PIECES = "\u2654\u2655\u2656\u2657\u2658\u2659\u265a\u265b\u265c\u265d\u265e\u265f"


class _Features(HTMLParser):
    """Collects each <section class="feature"> and the side menu's links."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.features = []     # dicts: id, h2, h3 (list), try_items, since
        self.menu = []         # (href, link text)
        self._cur = None
        self._depth = 0        # element depth inside the current feature
        self._text_into = None
        self._in_menu = 0
        self._menu_link = None
        self._stack = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag not in VOID:
            self._stack.append((tag, "side-menu" in classes))
        if "side-menu" in classes:
            self._in_menu += 1
        if tag == "a" and self._in_menu and "href" in a:
            self._menu_link = [a["href"], ""]
        if tag == "section" and "feature" in classes:
            self._cur = {"id": a.get("id"), "h2": "", "h3": [], "try_items": 0, "since": None, "try_ul": False}
            self.features.append(self._cur)
            self._depth = 0
        if self._cur is None:
            return
        if tag not in VOID:
            self._depth += 1
        if tag in ("h2", "h3"):
            self._text_into = tag
            if tag == "h3":
                self._cur["h3"].append("")
        elif tag == "ul" and "try" in classes:
            self._cur["try_ul"] = True
        elif tag == "li" and self._cur["try_ul"] and self._cur["h3"] and self._cur["h3"][-1] == "Try saying":
            self._cur["try_items"] += 1
        elif tag == "p" and "since" in classes:
            self._text_into = "since"
            self._cur["since"] = ""

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "p"):
            self._text_into = None
        if tag == "a" and self._menu_link:
            self.menu.append(tuple(self._menu_link))
            self._menu_link = None
        if tag not in VOID and self._stack:
            _, menu = self._stack.pop()
            if menu:
                self._in_menu -= 1
        if self._cur is not None and tag not in VOID:
            self._depth -= 1
            if self._depth < 0 or (tag == "section" and self._depth == 0):
                self._cur = None

    def handle_data(self, data):
        if self._menu_link is not None:
            self._menu_link[1] += data
        if self._cur is None or not self._text_into:
            return
        if self._text_into == "h2":
            self._cur["h2"] += data
        elif self._text_into == "h3":
            self._cur["h3"][-1] += data
        elif self._text_into == "since":
            self._cur["since"] += data


def features():
    p = _Features()
    p.feed(pages()["features.html"])
    return p


def test_features_cover_the_list():
    ids = [f["id"] for f in features().features]
    assert len(ids) == len(set(ids)), "duplicate feature ids"
    for needed in FEATURE_IDS:
        assert needed in ids, needed


def test_each_feature_is_complete():
    found = features().features
    assert found
    for f in found:
        assert f["h2"].strip(), f["id"]
        heads = [h.strip() for h in f["h3"]]
        assert heads == FEATURE_PARTS, (f["id"], heads)
        assert f["try_items"] >= 1, (f["id"], "needs at least one 'Try saying' line")
        assert re.fullmatch(r"Since 1\.[012]", (f["since"] or "").strip()), (f["id"], f["since"])


def test_side_menu_links_every_feature():
    p = features()
    assert p.features, "no features on the page"
    linked = {href[1:]: text for href, text in p.menu if href.startswith("#")}
    for f in p.features:
        assert f["id"] in linked, ("menu is missing", f["id"])
        assert any(ch in PIECES for ch in linked[f["id"]]), ("no chess piece on", f["id"])


# ---- Home (index.html) ----
class _Home(HTMLParser):
    """Collects the hero bar text, step items, headings and link texts of the Home page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.bar_text = ""
        self.steps = 0
        self.answers = 0
        self.headings = []
        self.link_texts = []   # (href, text)
        self._bar = 0
        self._stack = []
        self._heading = None
        self._link = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag not in VOID:
            self._stack.append("bar" in classes)
        if "bar" in classes:
            self._bar += 1
        if tag == "li" and "step" in classes:
            self.steps += 1
        if "msg" in classes and "ai" in classes:
            self.answers += 1
        if tag in ("h2", "h3"):
            self._heading = ""
        if tag == "a" and "href" in a:
            self._link = [a["href"], ""]

    def handle_endtag(self, tag):
        if tag in ("h2", "h3") and self._heading is not None:
            self.headings.append(self._heading.strip())
            self._heading = None
        if tag == "a" and self._link:
            self.link_texts.append(tuple(self._link))
            self._link = None
        if tag not in VOID and self._stack:
            if self._stack.pop():
                self._bar -= 1

    def handle_data(self, data):
        if self._bar:
            self.bar_text += data
        if self._heading is not None:
            self._heading += data
        if self._link is not None:
            self._link[1] += data


def home():
    h = _Home()
    h.feed(pages()["index.html"])
    return h


def test_home_has_headline_and_download():
    html = pages()["index.html"]
    assert "Your opening move." in html
    found = [t for href, t in home().link_texts if href == "downloads.html#v1.2"]
    assert any(" ".join(t.split()).startswith("Download gambit 1.2") for t in found), found


def test_hero_has_finished_state_without_script():
    h = home()
    assert len(h.bar_text.strip()) >= 10, "the bar needs a full command in the HTML"
    assert h.steps >= 1, "the HTML needs at least one step line"
    assert h.answers >= 1, "the HTML needs an answer block (.msg.ai)"
    assert 'data-fill="size-1.2"' in pages()["index.html"]


def test_bar_script_respects_reduced_motion():
    js = (SITE / "js" / "bar.js").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in js
    assert "visibilityState" in js
    css = (SITE / "css" / "site.css").read_text(encoding="utf-8")
    assert "@media (prefers-reduced-motion: reduce)" in css
    html = pages()["index.html"]
    assert re.search(r'<script[^>]*\bsrc="js/bar\.js"[^>]*\bdefer\b|<script[^>]*\bdefer\b[^>]*\bsrc="js/bar\.js"', html)


def test_home_sections():
    heads = home().headings
    for needed in ["What it does", "Before you install", "Your privacy"]:
        assert needed in heads, (needed, heads)


def test_home_points_link_to_feature_sections():
    html = pages()["index.html"]
    ids = parse(pages()["features.html"]).ids
    targets = {h.split("#", 1)[1] for h in links(html) if h.startswith("features.html#")}
    assert len(targets) >= 4 and targets <= ids


def test_demo_has_pause_button():
    html = pages()["index.html"]
    assert re.search(r"<button[^>]*\bdata-demo-toggle\b", html)
    js = (SITE / "js" / "bar.js").read_text(encoding="utf-8")
    assert "Pause demo" in js and "Play demo" in js


def test_css_has_no_tracked_all_caps_labels():
    css = (SITE / "css" / "site.css").read_text(encoding="utf-8")
    assert "text-transform: uppercase" not in css


def test_caret_blinks_only_while_typing():
    css = (SITE / "css" / "site.css").read_text(encoding="utf-8")
    base = re.search(r"\.caret\s*\{[^}]*\}", css).group(0)
    assert "animation" not in base
    assert re.search(r"\.caret\.typing\s*\{[^}]*animation", css)
    js = (SITE / "js" / "bar.js").read_text(encoding="utf-8")
    assert "'typing'" in js


def test_pages_workflow_checks_before_deploy():
    yml = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    assert "actions/setup-python" in yml
    checks = [yml.index(s) for s in ("tools/check_release.py", "pytest -q")]
    assert max(checks) < yml.index("upload-pages-artifact")
