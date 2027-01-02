"""Elemente direkt nach HTML umsetzen, als Webseite oder für ein EPUB.

Aufbau: _raw() erzeugt aus gemischtem Inhalt eine Zeichenkette. Darin steht _PAR für eine
Absatzgrenze und _BLOCK<n>_BLOCK für einen fertigen Block (Liste, Tabelle, Fußnote ...);
_pieces() teilt sie an diesen Stellen und schließt und öffnet dabei offene Elemente wie <em>.
"""

import base64
import re
import shutil
import subprocess
from dataclasses import dataclass, field, replace
from datetime import date
from html import escape as esc, unescape
from importlib import resources
from pathlib import Path
from urllib.parse import quote

from mhspublish import bible, epub, formula, progress, spec
from mhspublish.config import Config
from mhspublish.latex2ebook import bib, literature
from mhspublish.latex2ebook.personal_settings import _JHWH_COMMANDS as YHWH

_PAR, _BLOCK, _SPLIT, _TOC, _MODE = "\ue001", "\ue002", "\ue003", "\ue004", "\ue005"
_WS = " \t\r\n"
_INVISIBLE = re.compile("[\u200e\u200f\ufeff\ue000-\ue0ff]")
_TAG = re.compile(r"<(/?)([a-z0-9]+)\b[^>]*?(/?)>")

_SIMPLE = {"em": "em", "strong": "strong", "sup": "sup", "sub": "sub"}
_SPANS = {"sc": "smallcaps", "person": "personname", "vn": "versenumber", "hl": "verseemphasis",
          "translit": "transliteration"}
# wie csquotes; Französisch mit festem Leerzeichen
_QUOTES = {"de": ("„“", "‚‘"), "en": ("“”", "‘’"), "fr": (("«\u00a0", "\u00a0»"), "“”"), "it": ("«»", "“”"),
           "es": ("«»", "“”"), "nl": ("„”", "‚’")}
_WORDS = {
    "de": dict(contents="Inhaltsverzeichnis", figures="Abbildungsverzeichnis", tables="Tabellenverzeichnis",
               table="Tabelle", figure="Abbildung", notes="Fußnoten", bibliography="Literatur", by="Von",
               page="S.", pages="S.", others="u. a."),
    "en": dict(contents="Contents", figures="List of Figures", tables="List of Tables", table="Table",
               figure="Figure", notes="Footnotes", bibliography="Bibliography", by="By",
               page="p.", pages="pp.", others="et al."),
}
# Befehle in <tex>, die nur den Satz auf Papier betreffen
_LAYOUT = re.compile(r"\\(?:[,\-/]|(?:vspace|hspace|needspace|enlargethispage|looseness|vskip)\*?(?:=?-?\d+|\s*\{[^{}]*\})?"
                     r"|(?:big|med|small)skip|new(?:page|line)|clear(?:double)?page|noindent|par|(?:line|page)break"
                     r"|nobreak|allowbreak|vfill|hfill|raggedbottom|sloppy|fussy)(?![A-Za-z])|%[^\n]*|\s+|\{\}")

# Einfaches LaTeX in <tex>, das auch im E-Book geht
_TEX_TOKEN = re.compile(
    r"\\(?P<style>textbf|textit|textsc|texttt|textrm|textnormal|emph)\s*\{(?P<body>(?:[^{}\\]|\\.)*)\}"
    r"|\\(?P<word>[A-Za-z]+)(?:\{\}|\s+|(?![A-Za-z]))|\\(?P<sign>[^A-Za-z])|\$(?P<math>(?:[^$\\]|\\.)+)\$"
    r"|(?P<text>[^\\{}$&#^_%~]+)|(?P<tie>~)|(?P<empty>\{\})", re.S)
_TEX_STYLES = {"textbf": ("<strong>", "</strong>"), "textit": ("<em>", "</em>"), "emph": ("<em>", "</em>"),
               "textsc": ('<span class="smallcaps">', "</span>"), "texttt": ("<code>", "</code>"),
               "textrm": ("", ""), "textnormal": ("", "")}
_TEX_SIGNS = {",": "\u202f", " ": " ", "\n": " ", "%": "%", "&": "&", "#": "#", "_": "_", "$": "$", "{": "{", "}": "}",
              "-": "", "/": ""}
_TEX_WORDS = {"ldots": "…", "dots": "…", "textellipsis": "…", "LaTeX": "LaTeX", "TeX": "TeX", "S": "§", "ss": "ß",
              "textendash": "–", "textemdash": "—", "textasciitilde": "~", "textbackslash": "\\"}


@dataclass(frozen=True)
class Context:
    level: int = -1
    region: str = "main"
    quoted: bool = False        # in einem Zitat (für ß)
    indented: bool = False      # Absätze mit Einzug statt Abstand
    depth: int = 0              # Verschachtelung der Anführungszeichen
    foreign: str = ""           # Sprache in <foreign>, wenn sie eigene Anführungszeichen hat
    tt: bool = False
    plain: bool = False         # ohne Fußnoten, Anker und Verweise (Verzeichnisse)
    tight: bool = False         # nicht unterbrechbar: Fußnoten kommen hinter den Block


@dataclass
class Output:
    title: str
    chapters: list[str]         # Inhalt von <body>, für EPUB an Kapiteln geteilt
    toc: list                   # (Ebene, Text, id)
    meta: dict
    images: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def write(root, config: Config | None = None, lang: str | None = None, target: str = "html",
          source: str = "dokument.xml") -> Output:
    lang = lang or root.get("lang", "de")
    return _Writer(spec.version(root, "epub", lang), config or Config(), lang, target, source).document()


def page(out: Output, config: Config, lang: str) -> str:
    """Vollständige Webseite."""
    head = [f'<meta name="{name}" content="{esc(out.meta[key])}">' for name, key in
            (("author", "author"), ("description", "description"), ("keywords", "keywords")) if out.meta.get(key)]
    return ('<!DOCTYPE html>\n' f'<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n' + "".join(h + "\n" for h in head)
            + f"<title>{esc(out.title)}</title>\n<style>\n{css(config, 'html')}</style>\n</head>\n<body>\n"
            + "\n".join(out.chapters) + "\n</body>\n</html>\n")


def write_epub(out: Output, config: Config, lang: str, path: Path) -> None:
    epub.write(epub.Book(title=out.title, lang=lang, css=css(config, "epub"), chapters=out.chapters, toc=out.toc,
                         cover=config.file("ebook", "cover"), images=out.images, **out.meta), path)


def css(config: Config, target: str) -> str:
    def template(name):
        return resources.files("mhspublish").joinpath("templates", name).read_text(encoding="utf-8")
    text = template("ebook.css").replace("@@EMPHASIS@@", "font-weight: bold;" if config(
        "bible", "emphasis") == "bold" else "font-style: italic;")
    if target == "html":
        text += template("webseite.css")
    own = config.file("ebook", "css")
    return text + (f"\n/* aus {own.name} */\n" + own.read_text(encoding="utf-8") if own else "")


def plain(html: str) -> str:
    """Reiner Text für Metadaten."""
    return " ".join(unescape(re.sub(r"<[^>]*>", "", html.replace("<br/>", " "))).split())


class _Writer:
    def __init__(self, root, config, lang, target, source):
        self.root, self.config, self.lang, self.target, self.source = root, config, lang, target, source
        self.words = _WORDS[lang]
        self.cls = spec.doc_class(root)
        self.inline_notes = target == "epub" and config("ebook", "footnotes") == "inline"
        self.notes = []             # Hinweise für den Benutzer
        self.blocks = []
        self.footnotes = []         # (Nummer, HTML), noch nicht ausgegeben
        self.footnote_count = 0
        self.waiting = []           # Fußnoten aus Überschriften, die hinter den Block gehören
        self.toc = {"contents": [], "figures": [], "tables": []}    # (Ebene, HTML, id)
        self.images, self.image_names = {}, {}
        self.converted = 0          # aus PDF umgewandelte Bilder
        self.list_ends = {}         # Verschachtelung -> letzte Nummer
        self.numbers, self.ids, self.targets, self.home = {}, {}, {}, {}
        self.cited = []
        self._prepare()

    # ------------------------------------------------------- Nummern vorab

    def _prepare(self):
        """Nummern wie in LaTeX, weil Verweise auch nach hinten zeigen."""
        counters = dict.fromkeys((*spec.LEVELS, "table", "figure"), 0)
        article = self.cls == "scrartcl"

        def reset(level):
            for name in spec.LEVELS[max(level, 1) + 1:]:       # <part> setzt die Kapitel nicht zurück
                counters[name] = 0

        def number(level, region):
            name = spec.LEVELS[level]
            if name == "part":
                return _roman(counters["part"])
            first = 2 if article or self.cls == "scrbook" and region != "main" else 1
            return ".".join(str(counters[x]) for x in spec.LEVELS[min(first, level):level + 1])

        def walk(el, level, region, heading):
            for child in el:
                if child.tag in ("meta", "preamble", "front", "back"):
                    continue
                here, below = heading, level
                if child.tag == "textunit":
                    here, below = child, level + 1
                    if spec.is_numbered(self.root, child, below, region, self.config.numbered(self.target)):
                        counters[spec.LEVELS[below]] += 1
                        if not (article and below == 0):
                            reset(below)
                        self.numbers[child] = number(below, region)
                        if spec.LEVELS[below] == "chapter":
                            counters["table"] = counters["figure"] = 0
                    elif region != "main" and spec.LEVELS[below] == "chapter":
                        reset(below)
                elif child.tag in ("table", "figure") and child.find("caption") is not None:
                    counters[child.tag] += 1
                    chapter = "" if article or not counters["chapter"] else f"{counters['chapter']}."
                    self.numbers[child] = f"{chapter}{counters[child.tag]}"
                elif child.tag == "cite":
                    self.cited += child.get("key").split()
                if child.get("id"):
                    self.targets[child.get("id")] = child
                    self.home[child.get("id")] = heading
                walk(child, below, region, here)

        for region, el in (("front", self.root.find("front")), ("main", self.root), ("back", self.root.find("back"))):
            if el is not None:
                walk(el, self._top(region) - 1, region, None)
        self.listed = list(self.root.iter("bibliography"))
        self.bib = {}
        if self.cited or self.listed:
            literature.use_language(self.lang)
            for path in self.config.bib_paths():
                for key, entry in bib.load_bib(path).items():
                    self.bib[key] = {name: value if name.startswith("url") else value.replace("---", "—").replace("--", "–")
                                     for name, value in entry.items()}

    def _top(self, region="main") -> int:
        return spec.top_level(self.root) if region == "main" else spec.top_level(self.root, region)

    def _note(self, el, text) -> None:
        if not any(n.endswith(text) for n in self.notes):
            self.notes.append(f"{spec.source(el, self.source)}:{el.sourceline}: {text}")

    # --------------------------------------------------------------- Dokument

    def document(self) -> Output:
        root, meta = self.root, self.root.find("meta")
        found = {tag: meta.find(tag) if meta is not None else None for tag in spec.META}
        self.meta = {tag: "" if el is None else self._inline(el, Context(plain=True)).strip() for tag, el in found.items()}
        self.meta["year"] = self.meta["year"] or str(date.today().year)

        # Vorspann und Kapitel: an _SPLIT beginnt im EPUB eine neue Datei
        body = [self._title_page()]
        front, back = root.find("front"), root.find("back")
        if front is not None:
            body.append(self._flow(front, Context(self._top("front") - 1, "front")))
        body.append(self._flow(root, Context(self._top() - 1)))
        if back is not None:
            body.append(self._flow(back, Context(self._top("back") - 1, "back")))
        if self.footnotes:
            if self.target == "html":
                body.append(self._section_heading(self.words["notes"], "x2l-notes", toc=False))
            body.append(self._collected_notes())
        html = re.sub(f"{_TOC}(\\w+){_TOC}", lambda m: self._toc(m[1]), "\n".join(b for b in body if b))
        chapters = [c.strip() for c in html.split(_SPLIT) if c.strip()]
        if self.target == "html":
            chapters = ["\n".join(chapters)]
        names = {"author": "author", "publisher": "publisher", "description": "description", "keywords": "keywords",
                 "date": "year"}
        return Output(plain(self.meta["title"]), chapters, [(n, plain(t), i) for n, t, i in self.toc["contents"]],
                      {key: plain(self.meta[tag]) for key, tag in names.items()}, self.images, self.notes)

    def _title_page(self) -> str:
        m = self.meta

        def line(tag, text, kind="p"):
            return [f'<{kind} class="{tag}">{text}</{kind}>'] if text else []
        article = self.cls == "scrartcl"
        author = f"{self.words['by']} {m['author']}" if article and m["author"] else m["author"]
        out = ['<header class="titlepage">', *line("title", m["title"], "h1"), *line("subtitle", m["subtitle"]),
               *line("author", author)]
        if article:
            return "\n".join([*out, "</header>"])
        out += [*line("year", m["year"]), "</header>"]
        imprint = [*line("copyright", f"© {m['year']} by {m['author']}" if m["author"] else ""),
                   *line("legal", m["legal"]), *line("publisher", m["publisher"]), *line("contact", m["contact"])]
        if imprint:
            out += ['<div class="imprint">', *imprint, "</div>"]
        if m["dedication"]:
            out.append(f'<div class="dedication"><p>{m["dedication"]}</p></div>')
        if not any(t.get("of", "contents") == "contents" for t in self.root.iter("toc")):
            out.append(f"{_TOC}contents{_TOC}")
        return "\n".join(out)

    # --------------------------------------------------------------- Inhalt

    def _raw(self, el, ctx) -> str:
        out = [self._text(el.text, ctx)]
        for child in el:
            if child.tag not in ("meta", "preamble", "front", "back", "title", "term", "caption"):
                handler = getattr(self, "_el_" + child.tag, self._simple)
                html = handler(child, ctx)
                if child.tag in spec.INLINE:
                    out.append(html)
                elif child.tag in ("p", "block", "include", "textunit", "paragraphs") or (
                        child.tag == "printversions" and child.get("title")):
                    out.append(_PAR + html + _PAR)      # noch nicht in Absätze geteilt
                elif html:
                    out.append(self._block(html))
            out.append(self._text(child.tail, ctx))
        return "".join(out)

    def _block(self, html) -> str:
        self.blocks.append(html)
        return f"{_BLOCK}{len(self.blocks) - 1}{_BLOCK}"

    def _text(self, s, ctx) -> str:
        if not s:
            return ""
        s = _INVISIBLE.sub("", s)
        if not ctx.tt:
            # wie die Ligaturen in LaTeX
            s = s.replace("---", "—").replace("--", "–").replace("'", "’")
            mode = self.config("text", "sz")
            if mode == "radical" or mode == "aggressive" and not ctx.quoted:
                s = s.replace("ß", "ss")
        s = re.sub(r"[ \t\r]*\n[ \t\r]*(?:\n[ \t\r\n]*)", _PAR, esc(s, quote=False))
        return re.sub(r"[ \t\r\n]+", " ", s)

    def _inline(self, el, ctx) -> str:
        """Inhalt, der innerhalb eines Absatzes bleibt."""
        return self._raw(el, ctx).replace(_PAR, " ")

    def _pieces(self, raw) -> list[tuple[str, str]]:
        """(„p“ | „block“, HTML)"""
        # Satzzeichen nach einer Fußnote im Text gehören noch zur Zeile davor
        raw = re.sub(f"({_BLOCK}\\d+{_BLOCK})([.,;:!?…“”‘’»«)\\]]+)",
                     lambda m: m[2] + m[1] if self.blocks[int(m[1].strip(_BLOCK))].startswith('<div class="note"') else m[0], raw)
        out, stack = [], []
        for i, part in enumerate(re.split(f"({_PAR}|{_BLOCK}\\d+{_BLOCK})", raw)):
            if i % 2:
                if part != _PAR:
                    out.append(("block", self.blocks[int(part.strip(_BLOCK))]))
                continue
            opened = "".join(re.sub(r' id="[^"]*"', "", tag) for _, tag in stack)
            for m in _TAG.finditer(part):
                if m[1]:
                    stack.pop()
                elif not m[3]:
                    stack.append((m[2], m[0]))
            part = opened + part + "".join(f"</{name}>" for name, _ in reversed(stack))
            while (empty := re.sub(r"<(\w+)(?![^>]* id=)[^>]*></\1>", "", part)) != part:
                part = empty
            if re.sub(r"<(?!img|br|span id)[^>]*>", "", part).strip(_WS):
                out.append(("p", part.strip(_WS)))
        return out

    def _flow(self, el, ctx) -> str:
        return _join(self._pieces(self._raw(el, ctx)))

    def _cell(self, el, ctx) -> str:
        """Für Listenpunkte und Tabellenzellen: ein einzelner Absatz braucht kein <p>."""
        pieces = self._pieces(self._raw(el, ctx))
        if [kind for kind, _ in pieces].count("p") == 1 and pieces[0][0] == "p":
            return pieces[0][1] + _join(pieces[1:])
        return _join(pieces)

    # ------------------------------------------------------------ Überschriften

    def _tag(self, level) -> str:
        """<h1> ist der Titel des Dokuments."""
        return f"h{min(6, 2 + max(0, level - min(self._top(), self._top('back'))))}"

    def _el_textunit(self, el, ctx):
        ctx = replace(ctx, level=ctx.level + 1)
        children = [c for c in el if c.tag != "title"]
        if children and all(c.tag == "printindex" for c in children) and not "".join(
                [el.text or "", *(c.tail or "" for c in el)]).strip():
            return _PAR                                 # Register gibt es im E-Book nicht
        title = el.find("title")
        html = self._inline(title, replace(ctx, tight=True)).strip()
        listed = self._text(title.get("short"), ctx) if title.get("short") else self._inline(
            title, replace(ctx, plain=True)).strip()
        number = self.numbers.get(el)
        ident = el.get("id") or f"x2l-{len(self.ids) + 1}"
        self.ids[el] = ident
        prefix = f'<span class="number">{number}</span> ' if number else ""
        if el.get("toc") != "no" and ctx.level - 1 <= int(self.config("document", "tocdepth")):
            self.toc["contents"].append((ctx.level, prefix + listed, ident))
        tag, name = self._tag(ctx.level), spec.LEVELS[ctx.level]
        head = f'<{tag} class="{name}" id="{esc(ident)}">{prefix}{html}</{tag}>'
        return self._split(ctx.level) + self._block(head) + self._waiting() + self._raw(el, ctx)

    def _split(self, level) -> str:
        """Neue Datei im EPUB ab Kapitel aufwärts; vorher die gesammelten Fußnoten."""
        if level > spec.LEVELS.index("chapter"):
            return _PAR
        notes = self._collected_notes() if self.target == "epub" else ""
        return self._block(notes + _SPLIT)

    def _waiting(self) -> str:
        out, self.waiting = "".join(self.waiting), []
        return out

    def _section_heading(self, title, ident, toc=True) -> str:
        level = self._top("back")
        if toc:
            self.toc["contents"].append((level, title, ident))
        tag = self._tag(level)
        split = ""
        if level <= spec.LEVELS.index("chapter") and self.target == "epub":
            split = self._collected_notes() + _SPLIT
        return f'{split}<{tag} class="{spec.LEVELS[level]}" id="{ident}">{title}</{tag}>'

    def _toc(self, kind) -> str:
        entries = self.toc[kind]
        if not entries:
            return ""
        top = min(level for level, _, _ in entries)
        lines = [f'<p class="toc{level - top}"><a href="#{esc(ident)}">{text}</a></p>' for level, text, ident in entries]
        return f'<nav class="toc">\n<p class="toctitle">{self.words[kind]}</p>\n' + "\n".join(lines) + "\n</nav>"

    def _el_minihead(self, el, ctx):
        return f'<p class="minihead">{self._inline(el, replace(ctx, tight=True)).strip()}</p>' + self._shown(self._waiting())

    def _shown(self, raw) -> str:
        return _join(self._pieces(raw)) if raw else ""

    # ------------------------------------------------------------------ Blöcke

    def _el_p(self, el, ctx):
        return self._raw(el, ctx)

    _el_block = _el_include = _el_p

    def _el_paragraphs(self, el, ctx):
        indented = (el.get("style") or self.config("document", "paragraphs")) == "indented"
        return (self._block(_MODE + "01"[indented]) + self._raw(el, replace(ctx, indented=indented))
                + self._block(_MODE + "01"[ctx.indented]))

    def _el_blockquote(self, el, ctx):
        return f"<blockquote>{self._flow(el, replace(ctx, quoted=True))}</blockquote>"

    def _el_center(self, el, ctx):
        return f'<div class="center">{self._flow(el, ctx)}</div>'

    def _el_right(self, el, ctx):
        return f'<div class="right">{self._flow(el, ctx)}</div>'

    def _el_rule(self, el, ctx):
        return "<hr/>"

    def _el_pagebreak(self, el, ctx):
        return '<div class="pagebreak"></div>'

    def _el_toc(self, el, ctx):
        return f"{_TOC}{el.get('of', 'contents')}{_TOC}"

    def _el_verbatim(self, el, ctx):
        return f"<pre>{esc(spec.verbatim_text(el), quote=False)}</pre>"

    def _el_list(self, el, ctx):
        kind = el.get("type", "bullet")
        classes = [c for c, on in (("plain", kind == "plain"), ("compact", el.get("compact") == "yes"),
                                  ("light", el.get("bold") == "no")) if on]
        attributes = f' class="{" ".join(classes)}"' if classes else ""
        items = list(el)
        if kind == "terms":
            lines = [f"<dt>{self._term(i, ctx)}</dt>\n<dd>{self._cell(i, ctx)}</dd>" for i in items]
            return f"<dl{attributes}>\n" + "\n".join(lines) + "\n</dl>"
        tag = "ul"
        if kind in ("number", "alpha", "roman"):
            tag = "ol"
            depth = sum(1 for a in el.iterancestors("list") if a.get("type") in ("number", "alpha", "roman"))
            start = int(el.get("start") or (self.list_ends.get(depth, 0) + 1 if el.get("continue") == "yes" else 1))
            self.list_ends[depth] = start + len(items) - 1
            attributes += {"alpha": ' type="a"', "roman": ' type="i"'}.get(kind, "")
            attributes += f' start="{start}"' if start != 1 else ""
        return f"<{tag}{attributes}>\n" + "\n".join(f"<li>{self._cell(i, ctx)}</li>" for i in items) + f"\n</{tag}>"

    def _term(self, item, ctx) -> str:
        term = item.find("term")
        return self._text(item.get("term"), ctx) if term is None else self._cell(term, ctx)

    # --------------------------------------------------------- Tabellen, Bilder

    def _caption(self, el, ctx, kind) -> str:
        """Beschriftung mit Nummer, zugleich Eintrag ins Verzeichnis."""
        caption = el.find("caption")
        if caption is None:
            return ""
        number = self.numbers[el]
        ident = el.get("id") or f"x2l-{kind}{number}"
        self.ids[el] = ident
        self.toc[kind + "s"].append((0, f'<span class="number">{number}</span> '
                                     + self._inline(caption, replace(ctx, plain=True)).strip(), ident))
        return f"{self.words[kind]} {number}: {self._inline(caption, replace(ctx, tight=True)).strip()}"

    def _ident(self, el) -> str:
        ident = el.get("id") or self.ids.get(el)
        return f' id="{esc(ident)}"' if ident else ""

    def _el_table(self, el, ctx):
        caption = self._caption(el, ctx, "table")
        rows = spec.rows(el)
        cols = spec.columns(el, self.config("tables", "justify"))
        heads = []
        while rows and spec.is_head(rows[0]):
            heads.append(rows.pop(0))
        style = el.get("style") or self.config("tables", "style")
        if el.get("valign", "top") != "top":
            style += " " + el.get("valign")
        factor = float(el.get("spacing") or self.config("tables", "spacing"))
        padding = f"{0.3 + 0.6 * (factor - 1):.2g}em" if factor != 1 else ""
        width = f' style="width: {el.get("width")}"' if el.get("width") else ""
        out = [f'<table class="{style}"{self._ident(el)}{width}>']
        if caption:
            out.append(f"<caption>{caption}</caption>")
        if any(c.width not in ("fill", "content") for c in cols):
            out.append("<colgroup>" + "".join("<col/>" if c.width in ("fill", "content") else
                                              f'<col style="width: {c.width}"/>' for c in cols)
                       + "</colgroup>")
        for tag, part in (("thead", heads), ("tbody", rows)):
            if part:
                out += [f"<{tag}>", *(self._row(r, cols, ctx, padding) for r in part), f"</{tag}>"]
        out.append("</table>")
        table = "\n".join(out)
        return f'<div class="wide">{table}</div>' if self.target == "html" else table

    def _row(self, row, cols, ctx, padding) -> str:
        cells, position = [], 0
        for cell in row:
            n = spec.span(cell)
            own = cols[position:position + n]
            align = own[0].justify if len({c.justify for c in own}) == 1 else "left"
            tag = "th" if spec.is_head(row) else "td"
            align = {"left": "", "full": "justify" if tag == "td" else ""}.get(align, align)
            css = [f"text-align: {align}"] * bool(align) + [f"padding-top: {padding}; padding-bottom: {padding}"] * bool(padding)
            # Solche Spalten brechen wie im PDF nicht um, solange andere Spalten nachgeben können
            if n == 1 and own[0].width == "content" and any(c.width == "fill" for c in cols) and (
                    re.fullmatch(r"(?=.*\s).{,20}", "".join(cell.itertext()).strip())):
                css.append("white-space: nowrap")
            attributes = (f' colspan="{n}"' if n > 1 else "") + (f' style="{"; ".join(css)}"' if css else "")
            cells.append(f"<{tag}{attributes}>{self._cell(cell, ctx)}</{tag}>")
            position += n
        return "<tr>" + "".join(cells) + "</tr>"

    def _el_figure(self, el, ctx):
        caption = self._caption(el, ctx, "figure")
        found = el.find("caption")
        alt = plain(self._inline(found, replace(ctx, plain=True))) if found is not None else ""
        size = "".join(f"{name}: {el.get(name)};" for name in ("width", "height") if el.get(name))
        src = self._image(el)
        style = f' style="{size}"' if size else ""
        image = f'<img src="{esc(src)}" alt="{esc(alt)}"{style}/>' if src else ""
        if el.getparent().tag == "cell":
            return f"<div>{image}</div>"
        return f"<figure{self._ident(el)}>{image}" + (f"<figcaption>{caption}</figcaption>" if caption else "") + "</figure>"

    def _el_pdfpages(self, el, ctx):
        path = self.config.directory / el.get("src")
        numbers = []
        for first, _, last in (p.strip().partition("-") for p in (el.get("pages") or "").split(",") if p):
            first, last = int(first), int(last or first)
            numbers += range(first, last + 1) if first <= last else range(first, last - 1, -1)
        images = [self._image(el, n) for n in numbers or range(1, _pdf_page_count(path) + 1)]
        turn = {"90": "rotate(-90deg) scale(0.7)", "180": "rotate(180deg)", "270": "rotate(90deg) scale(0.7)"}.get(
            el.get("rotate"))           # verkleinert, weil sich der Platz für das Bild nicht mitdreht
        turn = f' style="transform: {turn};"' if turn else ""
        return "\n".join(f'<figure><img src="{esc(src)}" alt=""{turn}/></figure>' for src in images if src)

    def _image(self, el, page=1) -> str:
        src = el.get("src")
        if (src, page) in self.image_names:
            return self.image_names[src, page]
        path, suffix = self.config.directory / src, Path(src).suffix.lower()
        name = quote(src)
        if suffix == ".pdf":                # kann kein Lesegerät anzeigen
            self.converted += 1             # das dauert, mehr als alles andere zusammen
            progress.current.detail(f"PDF-Bild {self.converted} ({src}, Seite {page})",
                                    "" if self.converted % 10 else f"PDF-Bild {self.converted}")
            data = _pdf_to_png(path, page)
            if data is None:
                self._note(el, f"Seite {page} von {src} fehlt im E-Book: Sie lässt sich nicht umwandeln."
                           if shutil.which("pdftocairo") else
                           "PDF-Bilder brauchen das Programm pdftocairo; im E-Book steht nur die Beschriftung.")
                return ""
            name, suffix = "data:image/png;base64," + base64.b64encode(data).decode("ascii"), ".png"
        elif self.target == "epub":
            data = path.read_bytes()
        if self.target == "epub":
            name = f"bild{len(self.images) + 1}{suffix}"
            self.images[name] = data
        self.image_names[src, page] = name
        return name

    # -------------------------------------------------- Literatur und Register

    def _el_bibliography(self, el, ctx):
        own = (el.get("keys") or "").split()
        others = {k for b in self.listed for k in (b.get("keys") or "").split()}
        keys = own or [k for k in dict.fromkeys(self.cited) if k not in others]
        keys = list(dict.fromkeys(keys + (el.get("also") or "").split()))
        entries = sorted((self.bib[k] for k in keys if k in self.bib), key=literature._sort_key)
        if not entries:
            return ""
        number = self.listed.index(el) + 1
        title = self._text(el.get("title"), ctx) if el.get("title") else self.words["bibliography"]
        earlier = {k for b in self.listed[:number - 1] for k in (b.get("keys") or b.get("also") or "").split()}
        lines = []
        for entry in entries:
            ident = "" if entry["_key"] in earlier else f' id="lit-{entry["_key"]}"'
            lines.append(f'<p class="literature"{ident}>{self._entry(entry)}</p>')
        return self._section_heading(title, f"x2l-lit{number}") + "\n" + "\n".join(lines)

    def _entry(self, entry) -> str:
        html = literature._format_entry(entry["_key"], entry).replace("u. a.", self.words["others"])
        html = re.sub(r"\A<p[^>]*>|</p>\Z", "", html)
        if not (entry.get("author") or entry.get("editor")):
            html = html.replace(f"<strong>{entry['_key']}</strong>: ", "", 1)
        html = _entities(re.sub(r' target="_blank"| rel="[^"]*"', "", html))
        return html if re.search(r"([.!?]|</a>)\Z", html) else html + "."

    def _el_printindex(self, el, ctx):
        return ""

    def _el_index(self, el, ctx):
        return ""

    def _el_cite(self, el, ctx):
        if el.get("note") == "yes":
            return "" if ctx.plain else self._footnote(f"<p>{self._citation(el, replace(ctx, quoted=False))}.</p>", ctx)
        return self._citation(el, ctx)

    def _citation(self, el, ctx) -> str:
        show, out = el.get("show", "short"), []
        for key in el.get("key").split():
            entry = self.bib.get(key, {"_key": key, "title": key})
            title = _entities(bib._short_title(entry))
            if show == "full":
                out.append(re.sub(r"\.\Z|</?strong>", "", self._entry(entry)))
                continue
            names = "" if show == "title" else self._authors(entry)
            text = f'<span class="smallcaps">{names}</span>: {title}' if names else title
            listed = any(key in (b.get("keys") or "").split() or not b.get("keys") for b in self.listed)
            out.append(f'<a class="cite" href="#lit-{key}">{text}</a>' if listed and not ctx.plain else text)
        at = " ".join((el.get("at") or "").split())
        if re.fullmatch(r"\d+[a-z]?", at):
            at = f"{self.words['page']}\u00a0{at}"
        elif re.fullmatch(r"\d+(?:\s*[-–,]+\s*\d+)+", at):
            at = f"{self.words['pages']}\u00a0{at}"
            at = re.sub(r"(?<=\d)\s*[-–]+\s*(?=\d)", "–", at)
        return "; ".join(out) + (f", {self._italic(at, ctx)}" if at else "")

    def _italic(self, at, ctx) -> str:
        return "".join(f"<em>{self._text(s, ctx)}</em>" if i % 2 else self._text(s, ctx)
                       for i, s in enumerate(self.config.split_italic(at)))

    def _authors(self, entry) -> str:
        """Wie biblatex: bis zu drei Namen, sonst der erste und „u. a.“"""
        names = bib.split_list(entry.get("shortauthor") or entry.get("author") or entry.get("shorteditor")
                               or entry.get("editor") or "")
        more = names and names[-1] in ("u. a.", "et al.")
        names = [_entities(literature._lastname(n)) for n in (names[:-1] if more else names)]
        if more or len(names) > 3:
            return f"{'/'.join(names if more else names[:1])} {self.words['others']}"
        return "/".join(names)

    # ----------------------------------------------------------------- Im Text

    def _simple(self, el, ctx):
        text = self._raw(el, ctx)
        if el.tag in _SIMPLE:
            return f"<{_SIMPLE[el.tag]}>{text}</{_SIMPLE[el.tag]}>"
        return f'<span class="{_SPANS[el.tag]}">{text}</span>'

    def _el_color(self, el, ctx):
        return f'<span style="color: {spec.COLORS[el.get("name")]}">{self._raw(el, ctx)}</span>'

    def _el_span(self, el, ctx):
        return self._raw(el, ctx)

    def _el_code(self, el, ctx):
        return f"<code>{self._raw(el, replace(ctx, tt=True))}</code>"

    def _el_num(self, el, ctx):
        text = self._raw(el, ctx)
        m = re.fullmatch(r"\s*([+-]?)(\d+)(?:[.,](\d+))?\s*", text)
        if not m:
            return text
        whole = re.sub(r"(?<=\d)(?=(?:\d{3})+\Z)", "\u202f", m[2]) if len(m[2]) >= 4 else m[2]
        return m[1].replace("-", "−") + whole + (f".{m[3]}" if m[3] else "")

    def _quoted(self, text, ctx) -> str:
        opening, closing = _QUOTES[ctx.foreign or self.lang][ctx.depth % 2]
        return f"{opening}{text}{closing}"

    def _el_quote(self, el, ctx):
        return self._quoted(self._raw(el, replace(ctx, quoted=True, depth=ctx.depth + 1)), ctx)

    def _el_br(self, el, ctx):
        return " " if ctx.plain else "<br/>"

    def _el_hyphen(self, el, ctx):
        return "-"

    def _el_thin(self, el, ctx):
        return "\u202f"

    def _el_ellipsis(self, el, ctx):
        return "…"

    def _symbol(self, el, ctx):
        return spec.SYMBOLS[el.tag]

    _el_born = _el_died = _el_married = _el_divorced = _symbol

    def _el_foreign(self, el, ctx):
        lang = el.get("language")
        # Anführungszeichen der Sprache; Latein behält die der Umgebung
        return f'<span lang="{lang}">{self._raw(el, replace(ctx, foreign=lang if lang in _QUOTES else ctx.foreign))}</span>'

    def _el_use(self, el, ctx):
        name = spec.phrase_name(el)
        define = next((d for d in self.root.findall("meta/define") if d.get("name") == name), None)
        return self._text(spec.PHRASES[self.lang][name], ctx) if define is None else self._inline(define, ctx)

    _el_adloc = _el_heiden = _el_epistle = _el_Epistle = _el_use
    _el_frohbotschaftnominativ = _el_frohbotschaftdativ = _el_use

    def _el_strongno(self, el, ctx):
        number = self._inline(el, ctx).strip()
        return self._el_use(el, ctx) + (f"\u00a0{number}" if number else "")

    def _el_tex(self, el, ctx):
        html = self._simple_tex(el.text or "", ctx)
        if html is not None:
            return html
        if _LAYOUT.sub("", el.text or ""):
            self._note(el, "<tex> fehlt im E-Book; mit only=\"epub\" lässt sich dafür etwas anderes schreiben.")
        return ""

    def _simple_tex(self, tex, ctx):
        """Einfaches LaTeX wie z.\\,B. als HTML, None bei allem, was darüber hinausgeht."""
        out, pos = [], 0
        while pos < len(tex):
            m = _TEX_TOKEN.match(tex, pos)
            if not m:
                return None
            pos, kind = m.end(), m.lastgroup
            if m["style"]:
                style = m["style"]
                body = self._simple_tex(m["body"], replace(ctx, tt=ctx.tt or style == "texttt"))
                piece = None if body is None else body.join(_TEX_STYLES[style])
            elif kind == "word":
                word = _TEX_WORDS.get(m["word"], spec.PHRASES[self.lang].get(m["word"]))
                piece = None if word is None else self._text(word, ctx)
            elif kind == "sign":
                piece = _TEX_SIGNS.get(m["sign"])
                piece = None if piece is None else esc(piece, quote=False)
            elif kind == "math":
                piece = formula.html(m["math"])
            elif kind == "text":
                piece = None if re.search(r"\n\s*\n", m["text"]) else self._text(m["text"], ctx)
            else:
                piece = "\u00a0" if kind == "tie" else ""
            if piece is None:
                return None
            out.append(piece)
        return "".join(out)

    def _el_math(self, el, ctx):
        html = formula.html(el.text or "")
        if html is None:
            html = f"<code>{esc(' '.join((el.text or '').split()), quote=False)}</code>"
            self._note(el, "Diese Formel ist zu schwierig für das E-Book, dort steht der LaTeX-Quelltext.")
        return self._block(f'<p class="formula">{html}</p>') if el.get(
            "display") == "yes" and not (ctx.tight or ctx.plain) else html

    def _el_fn(self, el, ctx):
        if ctx.plain:
            return ""
        return self._footnote(self._flow(el, replace(ctx, quoted=False, depth=0, tt=False, tight=False)), ctx)

    def _footnote(self, body, ctx) -> str:
        self.footnote_count += 1
        n = self.footnote_count
        if self.inline_notes:
            note = self._block(f'<div class="note" id="fn-{n}">{body}</div>')
            if ctx.tight:
                self.waiting.append(note)
                return ""
            return note
        self.footnotes.append((n, body))
        attributes = f' data-note="{esc(plain(body.replace("</p>", " ")))}"' if self.target == "html" else ' epub:type="noteref"'
        return f'<a class="noteref" id="fnref-{n}" href="#fn-{n}"{attributes}>{n}</a>'

    def _collected_notes(self) -> str:
        if not self.footnotes:
            return ""
        out = []
        for n, body in self.footnotes:
            back = f'<a class="back" href="#fnref-{n}">{n}</a> '
            body = re.sub(r"\A(<p>)?", lambda m: (m[1] or "") + back, body, count=1)
            tag, kind = ("aside", ' epub:type="footnote"') if self.target == "epub" else ("div", "")
            out.append(f'<{tag} class="footnote" id="fn-{n}"{kind}>{body}</{tag}>')
        self.footnotes = []
        return '<div class="footnotes">\n' + "\n".join(out) + "\n</div>\n"

    def _el_anchor(self, el, ctx):
        return "" if ctx.plain else f'<span id="{esc(el.get("id"))}"></span>'

    def _el_link(self, el, ctx):
        href = el.get("href").strip()
        text = self._raw(el, ctx) or esc(href)
        return text if ctx.plain else f'<a href="{esc(href.replace(" ", "%20"))}">{text}</a>'

    def _el_ref(self, el, ctx):
        to = el.get("to")
        text = self._raw(el, ctx).strip() or self._ref_text(to, el.get("show", "full"), ctx)
        return text if ctx.plain else f'<a class="ref" href="#{esc(to)}">{text}</a>'

    def _ref_text(self, to, show, ctx) -> str:
        target = self.targets[to]
        if target.tag == "anchor":
            if target.get("title"):
                return f"<em>{self._text(target.get('title'), ctx)}</em>"
            target = self.home[to]              # ohne Titel: der Abschnitt, in dem die Stelle liegt
            if target is None:
                return "→"
        number = self.numbers.get(target)
        title = target.find("title" if target.tag == "textunit" else "caption")
        title = "" if title is None else f"<em>{self._inline(title, replace(ctx, plain=True)).strip()}</em>"
        if show == "title" or not number:
            return title or "→"
        if target.tag != "textunit":
            return number if show == "number" else f"{self.words[target.tag]}\u00a0{number}"
        return number if show == "number" else f"{number} {title}"

    # ------------------------------------------------------------------- Bibel

    def _el_bible(self, el, ctx):
        show = el.get("show", "full")
        return "" if show == "none" else self._places(el.get("ref"), show, el.get("name"))

    def _places(self, ref, show="full", names=None) -> str:
        out, shown = [], None
        for p in bible.parse_ref(ref):
            form = {"": show, "book": "full", "chapter": "chvs", "verse": "vs"}[p.joined]
            where = p.where
            if show == "ch":
                where = bible.chapters(where)
                if (p.book, where) == shown:
                    continue
                form = "full" if p.joined == "book" else "chvs"
                joined = "" if shown is None else "chapter"
            else:
                joined = p.joined
            shown = p.book, bible.chapters(p.where) if show != "ch" else where
            where = where.replace(")-(", "-").strip("()").replace("-", "–")
            where = re.sub(r":(?=–|\Z)", "", where).replace(":", "," if self.lang == "de" else ":")
            if form == "vs":
                where = re.split("[,:]", where, maxsplit=1)[-1]
            name = self._book(p.book, names) if form == "full" else ""
            # nach dem Punkt einer Versreihe darf die Zeile umbrechen
            out.append({"": "", "verse": ".<wbr/>"}.get(joined, "; ") + "\u00a0".join(x for x in (name, where) if x))
        return "".join(out)

    def _book(self, code, names=None) -> str:
        """names: Attribut name von <bible>, sonst die Einstellung [bible] names."""
        style = self.config("bible", f"style_{self.lang}")
        long = (names or self.config("bible", "names")) == "long"
        name = bible.book_name(code, style, self.lang, long)
        if not bible.has_style(style):
            self._note(self.root, f"Bibelstellen im Stil „{style}“ gibt es im E-Book nicht; dort steht "
                                  f"{bible.DEFAULT_STYLE[self.lang]}.")
        return esc(name).replace(" ", "\u00a0")

    def _el_verse(self, el, ctx):
        quotes = el.get("quotes") != "no"
        text = self._raw(el, replace(ctx, quoted=True, depth=ctx.depth + quotes))
        text = re.sub(f"\\A[{_WS}{_PAR}]+|[{_WS}{_PAR}]+\\Z", "", text)
        if quotes:
            text = self._quoted(text, ctx)
        if el.get("bible") and self.config.shown(el, "showversion"):
            text += f" ({self._version(el.get('bible'), self.config('bible', 'verse_version') == 'long')})"
        if el.get("ref") and self.config.shown(el, "showref"):
            text += f" — {self._places(el.get('ref'))}"
        return f'<blockquote class="verse">{_join(self._pieces(text))}</blockquote>'

    def _version(self, key, long, italic=True) -> str:
        text = esc(bible.version_names().get(key, key)) if long else esc(key)
        return f"<em>{text}</em>" if italic and long else text

    def _el_version(self, el, ctx):
        long = el.get("long") == "yes" if el.get("long") else self.config("bible", "version") == "long"
        text = self._version(el.get("key"), long, italic=False)
        return f"<em>{text}</em>" if (el.get("italic") or self.config("bible", "version_italic")) == "yes" else text

    def _el_printversions(self, el, ctx):
        """Tabelle der Übersetzungen, die in dieser Fassung vorkommen; title: mit Überschrift."""
        table = spec.versions_table(el, bible.version_names(), "epub", [self.lang])
        if not spec.rows(table):
            return ""
        text = self._el_table(table, ctx)
        if el.get("align") == "left":
            text = text.replace("<table ", '<table style="margin-left: 0" ', 1)
        return self._el_textunit(spec.versions_heading(el), ctx) + self._block(text) if el.get("title") else text

    def _foreign_script(self, el, lang, kind) -> str:
        translit = self._text(el.get("translit") or "", Context())
        show = el.get("show") or ("both" if translit else "original")
        direction = ' dir="rtl"' if lang == "he" else ""
        out = [] if show == "translit" else [
            f'<span class="{kind}" lang="{lang}"{direction}>{esc(" ".join(el.text.split()))}</span>']
        return " ".join(out + ([] if show == "original" else [f'<span class="transliteration">{translit}</span>']))

    def _el_hebrew(self, el, ctx):
        return self._foreign_script(el, "he", "hebrew")

    def _el_greek(self, el, ctx):
        return self._foreign_script(el, "grc", "greek")

    def _el_yhwh(self, el, ctx):
        case = {"nom": "N", "gen": "G", "dat": "D", "acc": "A"}[el.get("case", "nom")]
        command = f"jhwh{case}{'U' if el.get('cap') == 'yes' else 'L'}{'A' if el.get('article') == 'yes' else ''}"
        text = YHWH[self.config("bible", "yhwh")][command]
        return re.sub(r"\{.*\}", '<span class="hebrew" lang="he" dir="rtl">יהוה</span>', text)


def _join(pieces) -> str:
    """Absätze mit Einzug (<paragraphs style="indented">) bekommen Klassen; _MODE schaltet um."""
    out, indented, first = [], False, False
    for kind, html in pieces:
        if html.startswith(_MODE):
            indented = first = html == _MODE + "1"
        elif kind == "p":
            out.append(("p", ["indented"] if indented and not first else [], html))
            first = False
        else:
            out.append((kind, [], html))
            first = indented and re.match(r"<h\d|<p class=\"minihead", html) is not None
    for (_, before, _), (_, classes, _) in zip(out, out[1:]):
        if "indented" in classes:
            before.append("tight")          # kein Abstand zum eingerückten Absatz
    return "\n".join((f'<p class="{" ".join(c)}">' if c else "<p>") + f"{html}</p>" if kind == "p" else html
                     for kind, c, html in out)


def _entities(s: str) -> str:
    return re.sub(r"&(?!#?\w+;)", "&amp;", s)


def _roman(n: int) -> str:
    out = ""
    for value, letters in ((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= value:
            out, n = out + letters, n - value
    return out


def _pdf_page_count(path: Path) -> int:
    if not shutil.which("pdfinfo"):
        return 1
    run = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True, errors="replace")
    m = re.search(r"^Pages:\s+(\d+)", run.stdout, re.M)
    return int(m[1]) if m else 1


def _pdf_to_png(path: Path, page: int = 1) -> bytes | None:
    if not shutil.which("pdftocairo"):
        return None
    run = subprocess.run(["pdftocairo", "-png", "-r", "200", "-f", str(page), "-singlefile",
                          str(path), "-"], capture_output=True)
    return run.stdout if run.returncode == 0 and run.stdout else None
