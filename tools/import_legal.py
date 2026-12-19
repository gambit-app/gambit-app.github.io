"""Put the exported legal documents into the Privacy and Terms pages.

    python tools/import_legal.py <folder written by "python -m app.legal <folder>">

The folder holds TERMS.html, EULA.html, PRIVACY.html (and THIRD-PARTY-NOTICES.txt, which is
copied to site/). Each document's body goes between the page's markers

    <!-- legal:<marker>:start -->  ...  <!-- legal:<marker>:end -->

as <div class="legal-text">...</div>. Only the body (or main) content is used. The text is
rewritten as well-formed HTML (every element closed, so page checks that follow the nesting
stay right), headings move down one level (the page keeps its own h1), ids and same-page links
get the marker as a prefix (two documents on one page never collide), and tables sit in a
box that scrolls sideways. Scripts, embeds, forms, images and styles are refused.
"""
import html
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTICES = "THIRD-PARTY-NOTICES.txt"
DOCUMENTS = [("PRIVACY.html", "privacy", "privacy.html"),
             ("TERMS.html", "terms", "legal.html"),
             ("EULA.html", "eula", "legal.html")]

VOID = {"br", "hr"}
ALLOWED = {"p", "ul", "ol", "li", "strong", "em", "b", "i", "u", "code", "pre", "blockquote", "a", "span",
           "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "br", "hr",
           "h1", "h2", "h3", "h4", "h5", "h6"}
TRANSPARENT = {"html", "head", "body", "main"}            # their own tags are dropped, content kept
DROP_TEXT = {"title"}                                      # tag and its text are dropped
DROP_VOID = {"meta", "link"}
ATTRS = {"a": {"href"}, "th": {"colspan", "rowspan", "scope"}, "td": {"colspan", "rowspan"}, "*": {"id"}}
# Elements whose end tag may be left out: opening one of these closes the listed open elements.
IMPLIED = {
    "p": set(), "li": {"li", "p"}, "td": {"td", "th", "p"}, "th": {"td", "th", "p"},
    "tr": {"tr", "td", "th", "p"}, "thead": {"tr", "td", "th", "thead", "tbody", "p"},
    "tbody": {"tr", "td", "th", "thead", "tbody", "p"},
}
BLOCKS_CLOSING_P = {"p", "ul", "ol", "table", "pre", "blockquote", "hr", "h1", "h2", "h3", "h4", "h5", "h6"}
OPTIONAL_END = {"p", "li", "td", "th", "tr", "thead", "tbody"}
HEADING = re.compile(r"^h([1-6])$")
TABLE_BOX = ('<div class="table-scroll" role="region" aria-label="Table (scrolls sideways)" tabindex="0">')


def _fail(marker, msg):
    raise SystemExit(f"legal:{marker}: {msg}")


class _Normaliser(HTMLParser):
    def __init__(self, marker):
        super().__init__(convert_charrefs=True)
        self.marker = marker
        self.out = []
        self.stack = []        # open elements as (tag, emitted_end_tag)
        self.skip_title = False

    # -- helpers --
    def _close_top(self):
        tag, end = self.stack.pop()
        if end:
            self.out.append(end)

    def _prefix(self, value):
        return f"{self.marker}-{value}"

    def _attrs(self, tag, attrs):
        keep = ATTRS.get(tag, set()) | ATTRS["*"]
        parts = []
        for name, value in attrs:
            name = name.lower()
            if name not in keep or value is None:
                continue
            if name == "id":
                value = self._prefix(value)
            elif name == "href":
                v = value.strip()
                if v.lower().startswith(("javascript:", "data:", "vbscript:")):
                    _fail(self.marker, f"link not allowed: {value[:30]}")
                value = self._prefix(v[1:]).join(["#", ""]) if v.startswith("#") and len(v) > 1 else v
            parts.append(f' {name}="{html.escape(value, quote=True)}"')
        return "".join(parts)

    # -- parser events --
    def handle_starttag(self, tag, attrs):
        if tag in TRANSPARENT:
            return
        if tag in DROP_TEXT:
            self.skip_title = True
            return
        if tag in DROP_VOID:
            return
        if tag not in ALLOWED:
            _fail(self.marker, f"<{tag}> is not allowed in legal text")
        # implied end tags
        while self.stack and self.stack[-1][0] in OPTIONAL_END and (
                self.stack[-1][0] in IMPLIED.get(tag, set())
                or (self.stack[-1][0] == "p" and (tag in BLOCKS_CLOSING_P or HEADING.match(tag)))):
            self._close_top()
        if tag in {"td", "th"} and not any(t == "tr" for t, _ in self.stack):
            _fail(self.marker, f"<{tag}> outside a table row")
        if tag == "li" and not any(t in ("ul", "ol") for t, _ in self.stack):
            _fail(self.marker, "<li> outside a list")
        shown = tag
        m = HEADING.match(tag)
        if m:
            shown = f"h{min(int(m.group(1)) + 1, 6)}"
        if tag in VOID:
            self.out.append(f"<{tag}>")
            return
        if tag == "table":
            self.out.append(TABLE_BOX)
            self.out.append("<table" + self._attrs(tag, attrs) + ">")
            self.stack.append((tag, "</table></div>"))
            return
        self.out.append(f"<{shown}" + self._attrs(tag, attrs) + ">")
        self.stack.append((tag, f"</{shown}>"))

    def handle_startendtag(self, tag, attrs):
        if tag in VOID or tag in DROP_VOID or tag in TRANSPARENT:
            self.handle_starttag(tag, attrs)
        else:
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in TRANSPARENT or tag in DROP_VOID or tag in VOID:
            return
        if tag in DROP_TEXT:
            self.skip_title = False
            return
        if tag not in ALLOWED:
            _fail(self.marker, f"</{tag}> is not allowed in legal text")
        if not any(t == tag for t, _ in self.stack):
            _fail(self.marker, f"</{tag}> closes nothing")
        while self.stack[-1][0] != tag:
            if self.stack[-1][0] not in OPTIONAL_END:
                _fail(self.marker, f"</{tag}> arrives while <{self.stack[-1][0]}> is still open")
            self._close_top()
        self._close_top()

    def handle_data(self, data):
        if self.skip_title:
            return
        if not self.stack and not data.strip():
            self.out.append(data if "\n" not in data else "")
            return
        if not self.stack:
            # loose text: give it a paragraph so the result stays valid
            self.out.append("<p>")
            self.stack.append(("p", "</p>"))
        self.out.append(html.escape(data, quote=False))

    def handle_comment(self, data):
        pass

    def handle_decl(self, decl):
        pass

    def handle_pi(self, data):
        pass


def normalise(html_body, marker):
    """Well-formed, prefixed, safe HTML for the legal-text box, or SystemExit saying why not."""
    p = _Normaliser(marker)
    p.feed(html_body)
    p.close()
    while p.stack:
        if p.stack[-1][0] not in OPTIONAL_END:
            _fail(marker, f"<{p.stack[-1][0]}> is never closed")
        p._close_top()
    return "".join(p.out).strip()


def body_of(document):
    """The content of <body>, else of <main>, else the whole text (an exported fragment)."""
    for tag in ("body", "main"):
        m = re.search(rf"<{tag}\b[^>]*>(.*)</{tag}\s*>", document, re.S | re.I)
        if m:
            return m.group(1)
    return document


def put(page, html_body, marker):
    """Replace what sits between the page's two markers with the document, in a legal-text box."""
    page = Path(page)
    start, end = f"<!-- legal:{marker}:start -->", f"<!-- legal:{marker}:end -->"
    text = page.read_bytes().decode("utf-8")
    if text.count(start) != 1 or text.count(end) != 1:
        _fail(marker, f"{page.name} needs exactly one {start} and one {end}")
    a = text.index(start) + len(start)
    b = text.index(end)
    if b < a:
        _fail(marker, f"{page.name}: the end marker comes before the start marker")
    body = normalise(html_body, marker)
    new = text[:a] + '\n<div class="legal-text">' + body + "</div>\n" + text[b:]
    if new != text:
        page.write_bytes(new.encode("utf-8"))


def import_all(folder, site):
    """Fill privacy.html and legal.html from the exported folder and copy the notices. All or nothing."""
    folder, site = Path(folder), Path(site)
    for needed in [d[0] for d in DOCUMENTS] + [NOTICES]:
        if not (folder / needed).is_file():
            raise SystemExit(f"Not found: {needed} (looked in {folder})")
    bodies = {}
    for file, marker, _ in DOCUMENTS:      # check every document before touching any page
        bodies[marker] = body_of((folder / file).read_text(encoding="utf-8"))
        normalise(bodies[marker], marker)
    for file, marker, page in DOCUMENTS:
        put(site / page, bodies[marker], marker)
    notices = (folder / NOTICES).read_bytes().replace(b"\r\n", b"\n")
    (site / NOTICES).write_bytes(notices)


def main():
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python tools/import_legal.py <folder from "python -m app.legal">')
    import_all(sys.argv[1], ROOT / "site")
    print("Legal text imported.")


if __name__ == "__main__":
    main()
