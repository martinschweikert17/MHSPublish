"""Welche Elemente es gibt, was sie enthalten dürfen und welche Attribute sie haben."""

import copy
import re
from dataclasses import dataclass, field

from lxml import etree

LANGS = ("de", "en")
TARGETS = ("pdf", "epub")
YESNO = ("yes", "no")

# Textbausteine, die es ohne <define> gibt, auch als Element: <heiden/>, <strongno>H1330</strongno>.
# Im LaTeX stehen sie in mhsdefault.tex
PHRASES = {
    "de": {"strongno": "Strong-Nr.", "adloc": "zur Stelle", "heiden": "Heiden",
           "frohbotschaftnominativ": "gute Nachricht", "frohbotschaftdativ": "guten Nachricht"},
    "en": {"strongno": "Strong's no.", "adloc": "ad loc.", "heiden": "gentiles",
           "epistle": "epistle", "Epistle": "Epistle"},
}
PHRASE_TAGS = tuple(dict.fromkeys(name for phrases in PHRASES.values() for name in phrases))

# Genealogische Zeichen: <born/> usw.
SYMBOLS = {"born": "*", "died": "†", "married": "⚭", "divorced": "⚮"}

INLINE = frozenset(
    "em strong sc sup sub code color quote fn ref anchor link math num person br hyphen thin ellipsis span tex "
    "cite index use foreign "
    "bible vn hl version hebrew greek translit yhwh".split()
) | set(PHRASE_TAGS) | set(SYMBOLS)
BLOCKS = frozenset(
    "p list blockquote verbatim center right rule pagebreak minihead toc table figure verse printversions".split()
)
FLOW = INLINE | BLOCKS          # in Listenpunkten, Zitaten, Fußnoten ...
SECTION = FLOW | {"textunit", "bibliography", "printindex", "include", "pdfpages", "paragraphs"}    # in Abschnitten
CELL = FLOW - {"table", "toc", "printversions", "pagebreak", "rule", "minihead"}
NOTE = FLOW - {"fn", "table", "figure", "toc", "printversions", "pagebreak", "minihead"}
# Sprachen für <foreign>: Kürzel -> babel-Name
FOREIGN = {"de": "ngerman", "en": "english", "fr": "french", "la": "latin", "it": "italian",
           "es": "spanish", "nl": "dutch"}
# Farben für <color> mit den Werten des LaTeX-Pakets xcolor
COLORS = {"red": "#ff0000", "green": "#00ff00", "blue": "#0000ff", "cyan": "#00ffff", "magenta": "#ff00ff",
          "orange": "#ff8000", "brown": "#bf8040", "violet": "#800080", "teal": "#008080", "gray": "#808080"}
META = (
    "title subtitle author year publisher legal contact dedication description keywords"
).split()


@dataclass(frozen=True)
class Element:
    children: frozenset = frozenset()
    text: bool = True                          # ist Text erlaubt?
    attrs: dict = field(default_factory=dict)  # Name -> erlaubte Werte oder None (beliebig)
    required: tuple = ()
    raw: bool = False                          # Inhalt wird 1:1 übernommen


def _e(children=(), **kw) -> Element:
    return Element(frozenset(children), **kw)


JUSTIFY = ("left", "center", "right", "full")     # full: Blocksatz

_EMPTY = dict(text=False)

ELEMENTS: dict[str, Element] = {
    # Dokument
    "document": _e(SECTION | {"meta", "preamble", "front", "back"},
                   attrs={"type": None, "lang": LANGS, "top": None}, required=("type",)),
    "meta": _e({*META, "define"}, text=False),
    "preamble": _e(raw=True),
    "front": _e(SECTION),
    "back": _e(SECTION),
    # Der Titel steht im Attribut; <title> ist für Auszeichnungen und mehrere Sprachen (siehe reader)
    "textunit": _e(SECTION | {"title"},
                   attrs={"title": None, "short": None, "id": None, "numbered": YESNO, "toc": YESNO}),
    "title": _e(INLINE, attrs={"short": None}),
    # Blöcke
    "p": _e(INLINE | {"list"}),
    "block": _e(SECTION),                  # nur als äußerstes Element einer Datei für <include>
    "paragraphs": _e(SECTION, attrs={"style": ("spaced", "indented")}),     # ohne style: [document] paragraphs
    "include": _e({"textunit", "block"}, text=False, attrs={"src": None, "part": YESNO}, required=("src",)),
    "list": _e({"item"}, text=False,
               attrs={"type": ("bullet", "plain", "number", "alpha", "roman", "terms"),
                      "continue": YESNO, "compact": YESNO, "start": None, "bold": YESNO}),
    "item": _e(FLOW | {"term"}, attrs={"term": None}),
    "term": _e(INLINE - {"fn"}),        # der Begriff, wenn er Auszeichnungen enthält
    "blockquote": _e(FLOW),
    "center": _e(FLOW),
    "right": _e(FLOW),
    "minihead": _e(INLINE),
    "verbatim": _e(raw=True),
    "rule": _e(**_EMPTY),
    "pagebreak": _e(**_EMPTY),
    "toc": _e(text=False, attrs={"of": ("contents", "figures", "tables")}),
    "table": _e({"caption", "column", "row"}, text=False,
                attrs={"cols": None, "id": None, "style": ("booktabs", "lines", "plain"), "width": None,
                       "justify": ("left", "full"), "valign": ("top", "middle", "bottom"), "spacing": None,
                       "split": YESNO, "float": YESNO}),
    "column": _e(text=False, attrs={"justify": JUSTIFY, "width": None, "heading": None}),
    "caption": _e(INLINE - {"fn", "index"}),
    "row": _e({"cell"}, text=False, attrs={"heading": YESNO}),
    "cell": _e(CELL, attrs={"span": None}),
    "figure": _e({"caption"}, text=False, required=("src",),
                 attrs={"src": None, "width": None, "height": None, "id": None}),
    "pdfpages": _e(text=False, attrs={"src": None, "pages": None, "rotate": ("90", "180", "270")}, required=("src",)),
    "bibliography": _e(text=False, attrs={"title": None, "keys": None, "also": None}),
    "printindex": _e(text=False, attrs={"name": None, "title": None}),
    # Im Text
    "quote": _e(INLINE),
    "color": _e(INLINE, attrs={"name": tuple(COLORS)}, required=("name",)),
    "fn": _e(NOTE),
    "ref": _e(INLINE - {"fn", "ref", "link"}, required=("to",),
              attrs={"to": None, "show": ("full", "number", "title", "page")}),
    "anchor": _e(text=False, attrs={"id": None, "title": None}, required=("id",)),
    "link": _e(INLINE - {"fn", "ref", "link"}, attrs={"href": None}, required=("href",)),
    "math": _e(raw=True, attrs={"display": YESNO}),
    "tex": _e(raw=True),
    "br": _e(**_EMPTY),
    "hyphen": _e(**_EMPTY),             # - auch dort, wo sonst ein Gedankenstrich entstünde
    "thin": _e(**_EMPTY),               # schmales festes Leerzeichen: z.<thin/>B.
    "ellipsis": _e(**_EMPTY),           # Auslassungspunkte: \ldots{}, sonst …
    **{name: _e(**_EMPTY) for name in SYMBOLS},
    "cite": _e(text=False, required=("key",),
               attrs={"key": None, "at": None, "note": YESNO, "show": ("short", "title", "full")}),
    "index": _e(INLINE - {"fn", "index", "anchor", "ref", "cite", "br", "tex", "bible", "vn"},
                attrs={"name": None, "sort": None}),
    "define": _e(INLINE - {"fn", "index", "anchor", "use", *PHRASE_TAGS}, attrs={"name": None}, required=("name",)),
    "use": _e(text=False, attrs={"name": None}, required=("name",)),
    **{name: _e(**_EMPTY) for name in PHRASE_TAGS},
    "strongno": _e(INLINE - {"strongno"}),      # mit der Nummer darin oder leer
    "foreign": _e(INLINE, attrs={"language": tuple(FOREIGN)}, required=("language",)),
}
_SHOW = ("both", "original", "translit")
# index bei hebrew und greek: yes, no oder das Wort, das statt des Textes ins Register kommt
ELEMENTS |= {
    "bible": _e(text=False, required=("ref",),
                attrs={"ref": None, "index": YESNO, "show": ("full", "chvs", "ch", "vs", "none"),
                       "name": ("short", "long")}),
    "verse": _e(INLINE | {"p"}, attrs={"ref": None, "bible": None, "index": YESNO, "quotes": YESNO,
                                       "showversion": YESNO, "showref": YESNO}),
    "version": _e(text=False, attrs={"key": None, "long": YESNO, "italic": YESNO}, required=("key",)),
    "printversions": _e(text=False, attrs={"title": None, "align": ("left", "center")}),
    "hebrew": _e(attrs={"translit": None, "cj": None, "show": _SHOW, "index": None}),
    "greek": _e(attrs={"translit": None, "show": _SHOW, "index": None}),
    "yhwh": _e(text=False, attrs={"case": ("nom", "gen", "dat", "acc"), "cap": YESNO, "article": YESNO}),
}
for _name in "vn hl translit em strong sc sup sub code person span num".split():
    ELEMENTS[_name] = _e(INLINE)
for _name in META[1:]:
    ELEMENTS[_name] = _e(INLINE - {"fn"})

# Gliederung
LEVELS = ("part", "chapter", "section", "subsection", "subsubsection", "paragraph", "subparagraph")

DOC_TYPES = {
    "book": "scrbook", "scrbook": "scrbook",
    "report": "scrreprt", "scrreprt": "scrreprt",
    "article": "scrartcl", "scrartcl": "scrartcl", "scrarticle": "scrartcl",
}
# Tiefste nummerierte Ebene (Voreinstellung der KOMA-Klassen)
DEEPEST_NUMBERED = {"scrbook": "subsection", "scrreprt": "subsection", "scrartcl": "subsubsection"}


COLUMN = re.compile(r"([lcrXCRJ]|\d+(\.\d+)?(cm|mm|em))\Z")
FACTOR = re.compile(r"[1-9](\.\d+)?\Z")
PAGES = re.compile(r"[1-9]\d*(-[1-9]\d*)?(,\s*[1-9]\d*(-[1-9]\d*)?)*\Z")
SIZE = re.compile(r"\d+(\.\d+)?(cm|mm|em|pt|%)\Z")


def span(cell) -> int:
    value = cell.get("span") or "1"
    return int(value) if value.isdigit() else 1


@dataclass(frozen=True)
class Column:
    width: str          # fill (teilt sich den Platz), content (so breit wie der Inhalt) oder ein Maß
    justify: str


_SHORT = {"l": ("content", "left"), "c": ("content", "center"), "r": ("content", "right"),
          "X": ("fill", None), "C": ("fill", "center"), "R": ("fill", "right"), "J": ("fill", "full")}


def columns(table, default: str) -> list[Column]:
    """Spalten aus <column>, cols oder der ersten Zeile; default gilt für Spalten ohne eigene Ausrichtung."""
    found = [(c.get("width") or "fill", c.get("justify")) for c in table.findall("column")]
    found = found or [_SHORT.get(c, (c, None)) for c in (table.get("cols") or "").split()]
    found = found or [("fill", None)] * row_width(rows(table)[0])
    return [Column(width, justify or ("left" if width == "content" else table.get("justify") or default))
            for width, justify in found]


def rows(table) -> list:
    """Alle Zeilen einer Tabelle, auch die Kopfzeilen."""
    return table.findall("row")


def is_head(row) -> bool:
    """Kopfzeile <row heading="yes">?"""
    return row.get("heading") == "yes"


def row_width(row) -> int:
    return sum(span(cell) for cell in row)


def doc_class(root) -> str:
    return DOC_TYPES.get(root.get("type", ""), "scrartcl")


def top_level(root, region: str = "main") -> int:
    """Index in LEVELS für die oberste Überschrift im Hauptteil bzw. in front/back."""
    cls = doc_class(root)
    if region != "main":
        return LEVELS.index("section" if cls == "scrartcl" else "chapter")
    if root.get("top") in LEVELS:
        return LEVELS.index(root.get("top"))
    return LEVELS.index("section" if cls == "scrartcl" else "part")


def only_tokens(el) -> tuple[frozenset, frozenset]:
    """(Sprachen, Ausgabearten), auf die ein Element beschränkt ist; leer = alle."""
    if el.tag == "document":        # dort ist lang die Hauptsprache, keine Einschränkung
        return frozenset(), frozenset()
    langs = set((el.get("lang") or "").split())
    targets = set((el.get("only") or "").split())
    if langs == set(LANGS):
        langs = set()
    if targets == set(TARGETS):
        targets = set()
    return frozenset(langs), frozenset(targets)


def visible(el, lang: str, target: str) -> bool:
    langs, targets = only_tokens(el)
    return (not langs or lang in langs) and (not targets or target in targets)


def is_numbered(root, heading, level: int, region: str, enabled: bool = True) -> bool:
    """enabled: Nummern in diesem Format überhaupt (Einstellung numbering in [pdf], [epub], [html])."""
    if not enabled or heading.get("numbered") == "no":
        return False
    cls = doc_class(root)
    if cls == "scrbook" and region != "main" and LEVELS[level] == "chapter":
        return False        # \frontmatter und \backmatter nummerieren Kapitel nicht
    return level <= LEVELS.index(DEEPEST_NUMBERED[cls])


def has_notes(el) -> bool:
    """Entstehen in diesem Element Fußnoten?"""
    return any(e.tag == "fn" or e.get("note") == "yes" for e in el.iter("fn", "cite"))


def verbatim_text(el) -> str:
    """Ohne den Rest der Zeile mit <verbatim> und die Einrückung vor </verbatim>."""
    text = (el.text or "").replace("\r\n", "\n").expandtabs(8)
    return re.sub(r"\n[ \n]*\Z", "", re.sub(r"\A[ ]*\n", "", text))


def version(root, target: str, lang: str | None = None):
    """Kopie des Dokuments ohne das, was für eine andere Ausgabe oder Sprache bestimmt ist."""
    root = copy.deepcopy(root)
    for el in list(root.iter()):
        langs, targets = only_tokens(el)
        if targets and target not in targets or lang and langs and lang not in langs:
            parent, before = el.getparent(), el.getprevious()
            if before is None:
                parent.text = (parent.text or "") + (el.tail or "")
            else:
                before.tail = (before.tail or "") + (el.tail or "")
            el.tail = None
            parent.remove(el)
    for table in root.iter("table"):        # <column heading="…"> ist eine Kopfzeile
        headings = [c.get("heading") for c in table.findall("column")]
        if any(headings):
            row = table.makeelement("row", heading="yes")
            for column, heading in zip(table.findall("column"), headings):
                etree.SubElement(row, "cell").text = heading
                row[-1].sourceline = row.sourceline = column.sourceline
            rows(table)[0].addprevious(row)
    _dashes(root)
    return root


_NO_DASHES = {"code", "hebrew", "greek", "translit", "num"}
_LONE_HYPHEN = re.compile(r"(?<!\S)-(?!\S)")


def dashes(s: str, before: str = " ", after: str = " ") -> str:
    """Ein - zwischen Leerzeichen ist ein Gedankenstrich und wird zu --, außer zwischen Zahlen (14 - 15 Uhr).

    before und after: was vor und hinter s steht, ein Leerzeichen oder ein anderes Zeichen.
    """
    s = before + s + after

    def dash(m):
        left, right = s[:m.start()].rstrip()[-1:], s[m.end():].lstrip()[:1]
        return "-" if left.isdigit() and right.isdigit() else "--"
    return _LONE_HYPHEN.sub(dash, s)[1:-1]


def _dashes(root) -> None:
    def is_edge(el):
        return el.tag == "br" or el.tag not in INLINE

    def walk(el):
        if ELEMENTS[el.tag].raw or el.tag in _NO_DASHES:
            return
        for name in ("short", "title", "term"):
            if el.get(name):
                el.set(name, dashes(el.get(name)).replace("...", "…"))
        # Am Rand eines Absatzes zählt der Strich als frei stehend, neben <em> usw. nicht
        edge = " " if is_edge(el) or el.tag == "fn" else "x"
        children = list(el)
        for i, owner in enumerate([None, *children]):
            text = el.text if owner is None else owner.tail
            if text and "..." in text:          # drei Punkte sind Auslassungspunkte wie <ellipsis/>
                text = text.replace("...", "…")
                if owner is None:
                    el.text = text
                else:
                    owner.tail = text
            if text and "-" in text:
                before = edge if owner is None else " " if is_edge(owner) else "x"
                after = edge if i == len(children) else " " if is_edge(children[i]) else "x"
                text = dashes(text, before, after)
                if owner is None:
                    el.text = text
                else:
                    owner.tail = text
        for child in children:
            walk(child)
    walk(root)


def phrase_name(el) -> str | None:
    """Name des Textbausteins, für den <use> oder ein Element wie <heiden/> steht."""
    return el.get("name") if el.tag == "use" else el.tag if el.tag in PHRASE_TAGS else None


def doc_langs(root) -> list[str]:
    """Im Dokument verwendete Sprachen, die Hauptsprache zuerst."""
    main = root.get("lang", "de")
    used = {main}
    for el in root.iter():
        used |= only_tokens(el)[0]
    return [main] + [x for x in LANGS if x in used and x != main]


_VERSIONS_HEAD = {"de": ("Kürzel", "Übersetzung"), "en": ("Abbreviation", "Translation")}


def versions_table(versions, names: dict, target: str, langs=None):
    """<printversions/> als <table>: die Übersetzungen, die im Dokument vorkommen, nach Kürzel sortiert.

    Jede Zeile gilt nur für die Sprachen, in deren Fassung die Übersetzung vorkommt (langs: alle
    Sprachen des Dokuments; ohne Angabe nur die Hauptsprache, wie im schon gefilterten E-Book).
    """
    root = versions.getroottree().getroot()
    langs = langs or [root.get("lang", "de")]
    used = {}
    for el in root.iter("version", "verse"):
        key = el.get("key") if el.tag == "version" else el.get("bible")
        if key:
            here = {lang for lang in langs if all(visible(a, lang, target) for a in (el, *el.iterancestors()))}
            used.setdefault(key, set()).update(here)
    # Lange Namen dürfen umbrechen, dann ist die Tabelle so breit wie der Satzspiegel
    wide = max((len(names.get(k, k)) for k, here in used.items() if here), default=0) > 50
    table = etree.Element("table", split="yes", cols="l X" if wide else "l l")
    table.sourceline = versions.sourceline

    def row(cells, row_langs, heading=False):
        r = etree.SubElement(table, "row", heading="yes") if heading else etree.SubElement(table, "row")
        if set(row_langs) != set(langs):
            r.set("lang", " ".join(sorted(row_langs)))
        for text in cells:
            etree.SubElement(r, "cell").text = text
        for e in r.iter():
            e.sourceline = versions.sourceline

    for lang in langs:
        if any(lang in here for here in used.values()):
            row(_VERSIONS_HEAD.get(lang, _VERSIONS_HEAD["en"]), [lang], heading=True)
    for key in sorted(used, key=str.casefold):
        if used[key]:
            row((key, names.get(key, key)), sorted(used[key]))
    return table


def versions_heading(versions):
    """<printversions title="…"> als <textunit>, wie die Register ohne Nummer."""
    heading = etree.Element("textunit", numbered="no")
    etree.SubElement(heading, "title").text = versions.get("title")
    return heading


def is_empty(el) -> bool:
    """Weder Text noch Elemente, etwa <subtitle></subtitle>?"""
    return not len(el) and not (el.text or "").strip()


def source(el, main: str) -> str:
    """Datei, aus der ein Element stammt (der Leser setzt src relativ zum Hauptdokument)."""
    include = next(el.iterancestors("include"), None)
    return main if include is None else include.get("src")


def is_part(el) -> bool:
    """Wird dieses <include> eine eigene .tex-Datei, die go einzeln setzen kann?

    Von selbst ab der Ebene Kapitel aufwärts, darunter mit part="yes".
    \\include beginnt eine neue Seite, kann nicht verschachtelt werden und nicht in
    einem Makroargument (Sprachblock) stehen.
    """
    above = list(el.iterancestors())
    root = above[-1]
    if el.get("part") == "no" or any(x.get("lang") or x.get("only") for x in [el, *above[:-1]]):
        return False
    if any(x.tag not in ("front", "back", "textunit", "block", "include") or x.tag == "include" and is_part(x)
           for x in above[:-1]):
        return False
    if el.get("part") == "yes":
        return True
    if doc_class(root) == "scrartcl":
        return False
    region = next((x.tag for x in above if x.tag in ("front", "back")), None)
    level = (top_level(root, region) if region else top_level(root)) + sum(x.tag == "textunit" for x in above)
    return level <= LEVELS.index("chapter")
