"""Elemente nach LaTeX umsetzen.

Aufbau: content() erzeugt aus gemischtem Inhalt eine Zeichenkette, in der
_PAR (Absatz) und _BRK (Zeilenwechsel um einen Block) stehen; _finish() macht
daraus die endgültigen Zeilenumbrüche. _LINE-Marken merken sich die XML-Zeile
und werden erst ganz am Schluss entfernt (siehe write()).
"""

import re
import unicodedata
from dataclasses import dataclass, field, replace
from importlib import resources
from pathlib import Path

from lxml import etree

from mhspublish import bible, build, escape, spec
from mhspublish.config import Config

_LINE, _PAR, _BRK = "\ue001", "\ue002", "\ue003"
_WS = " \t\r\n"
_MARKS = re.compile(f"{_LINE}(\\d+):(\\d+){_LINE}")

_SIMPLE = {
    "em": "textit", "strong": "textbf", "sc": "textsc", "sup": "textsuperscript",
    "sub": "textsubscript", "num": "num", "person": "personenname",
    "vn": "versenumber", "hl": "verseemphasis", "translit": "transliteration",
}
# meta-Element -> Makroname (wie in den bisherigen Dokumenten)
_META = {
    "title": "fmtitle", "subtitle": "fmsubtitle", "author": "fmauthor", "year": "fmyear",
    "publisher": "fmeditor", "legal": "fmlegalblurb", "contact": "fmcontact",
    "dedication": "fmdedication", "description": "metadescription", "keywords": "metakeywords",
}


@dataclass(frozen=True)
class Context:
    level: int = -1          # Ebene der umgebenden Überschrift (Index in LEVELS)
    region: str = "main"     # main, front oder back
    quoted: bool = False     # in einem Zitat ({\szquoted})
    in_arg: bool = False     # im Argument eines Makros: verbatim ist dort unmöglich
    tt: bool = False         # Schreibmaschinenschrift
    plain: bool = False      # Kurztitel: ohne Fußnoten und Registereinträge
    title: bool = False      # in Überschrift, Beschriftung oder Registereintrag
    cell: bool = False       # in einer Tabellenzelle


@dataclass
class TexFile:
    name: str                                       # ohne .tex
    source: str                                     # XML-Datei
    text: str
    mapping: dict = field(default_factory=dict)     # LaTeX-Zeile -> (XML-Datei, Zeile)


@dataclass
class Output:
    files: list[TexFile]        # Hauptdatei, dann die Teile

    @property
    def text(self) -> str:
        return self.files[0].text


def write(root, config: Config | None = None, name: str = "dokument", source: str = "dokument.xml") -> Output:
    """Das ganze Dokument. Teile aus <include> kommen in eigene Dateien."""
    writer = _Writer(spec.version(root, "pdf"), config or Config(), name, source)
    main = writer.document()
    files = [TexFile(name, source, *_strip_marks(main, writer.sources))]
    for part, (xml, text) in writer.parts.items():
        files.append(TexFile(part, xml, *_strip_marks(text, writer.sources)))
    return Output(files)


def _strip_marks(marked: str, sources: list[str]) -> tuple[str, dict]:
    lines, mapping, current = [], {}, None
    for number, line in enumerate(marked.split("\n"), 1):
        marks = _MARKS.findall(line)
        if marks:
            current = sources[int(marks[0][0])], int(marks[0][1])
        if current is not None:
            mapping[number] = current
        if marks:
            current = sources[int(marks[-1][0])], int(marks[-1][1])
        lines.append(_MARKS.sub("", line))
    return "\n".join(lines), mapping


def _template(name: str, **values) -> str:
    text = resources.files("mhspublish").joinpath("templates", name).read_text(encoding="utf-8")
    return re.sub(r"@@([A-Z]+)@@", lambda m: values[m[1]], text)


class _Writer:
    def __init__(self, root, config, name, source):
        self.root, self.config, self.name, self.source = root, config, name, source
        self.sources = [source]
        self.parts = {}         # Name -> (XML-Datei, LaTeX)
        self.bible = bible.used(root, config)
        self.cls = spec.doc_class(root)
        self.numbering = config.numbered("pdf")
        self.langs = spec.doc_langs(root)
        self.targets = {}       # id -> "heading" | "plain" (ohne Nummer) | "anchor" | "table" | "figure"
        # Getrennte Literaturverzeichnisse: Schlüssel -> Name der biblatex-Kategorie
        self.categories = {}
        for el in root.iter("bibliography"):
            keys = tuple((el.get("keys") or "").split())
            if keys:
                self.categories.setdefault(keys, f"liste{chr(ord('A') + len(self.categories))}")
        self._collect(root, Context(spec.top_level(root) - 1))

    def _collect(self, el, ctx):
        for child in el:
            if child.tag == "textunit":
                below = replace(ctx, level=ctx.level + 1)
                if child.get("id"):
                    kind = "heading" if spec.is_numbered(self.root, child, below.level, below.region, self.numbering) else "plain"
                    self.targets[child.get("id")] = kind
                self._collect(child, below)
            elif child.tag in ("front", "back"):
                self._collect(child, self._region(child.tag))
            else:
                if child.tag in ("anchor", "table", "figure") and child.get("id"):
                    self.targets[child.get("id")] = child.tag
                self._collect(child, ctx)

    def _mark(self, el) -> str:
        source = spec.source(el, self.source)
        if source not in self.sources:
            self.sources.append(source)
        return f"{_LINE}{self.sources.index(source)}:{el.sourceline}{_LINE}"

    def _region(self, tag):
        return Context(spec.top_level(self.root, tag) - 1, tag)

    # --------------------------------------------------------------- Dokument

    def document(self) -> str:
        root, book = self.root, self.cls == "scrbook"
        article = self.cls == "scrartcl"
        conf = self.config
        own = root.find("preamble")
        preamble = ""
        if conf.preamble().strip():
            preamble = f"\n%% Aus {conf('latex', 'preamble')}\n{conf.preamble().strip()}\n"
        if own is not None and (own.text or "").strip(_WS):
            preamble += "\n%% Eigene Präambel aus <preamble>\n" + own.text.strip("\r\n") + "\n"
        options = "" if article else (
            ("open=right,            % Neue Kapitel nur auf rechter Seite anfangen\n" if book else "")
            + "titlepage,             % Titelseite auf extra Seite\n")
        if self.bible:
            options += "headheight=20pt,       % Platz für Hebräisch in der Kopfzeile\n"
        parts = [_template(
            "praeambel.tex", CLASS=self.cls, LANG=root.get("lang", "de").upper(),
            BOOKOPTIONS=options, PREAMBLE=preamble, META=self._meta(),
            PAPER=conf("document", "paper"), FONTSIZE=conf("document", "fontsize"),
            TWOSIDE="twoside,               % zweiseitig" if conf("document", "twoside") == "yes"
            else "oneside,               % einseitig",
            PDFPAGES="\\usepackage{pdfpages}             % \\includepdf\n" if root.find(".//pdfpages") is not None else "",
            SZ=self._sz_mode(), FOREIGN=self._foreign_languages(), BIBLATEX=self._biblatex(),
            INDEX=self._registers(), TOCDEPTH=conf("document", "tocdepth"),
            PARAGRAPHS="separated" if conf("document", "paragraphs") == "spaced" else "indented",
            **self._bible_parts(),
            FOOTNOTES="" if article or conf("document", "footnotes") == "chapter" else
            "\\counterwithout{footnote}{chapter} % Fußnoten durchgehend nummerieren\n",
        )]
        if article:
            has_author = any(not spec.is_empty(el) for el in root.iterfind("meta/author"))
            parts.append(_template("titel_artikel.tex", AUTHOR=(
                "{\\Large\\ifbool{LANG_DE}{Von}{By} \\fmauthor\\par}" if has_author else "")))
        else:
            dedication = any(not spec.is_empty(el) for el in root.iterfind("meta/dedication"))
            parts.append(_template(
                "titel_buch.tex",
                FRONTMATTER="\\frontmatter\n" if book else "",
                DEDICATION=("\n%% Widmung\n\\thispagestyle{empty}\n\\vspace*{3em}\n"
                            "{\\centering\\LARGE\\fmdedication\\par}\n\\newpage\n" if dedication else "")))
            if not any(t.get("of", "contents") == "contents" for t in root.iter("toc")):
                parts.append(self._el_toc(root, None))

        front, back = root.find("front"), root.find("back")
        if front is not None:
            parts.append(self._wrap_block(front, self.content(front, self._region("front"))))
        if book:
            parts.append("\\mainmatter\n")
        parts.append(self.content(root, Context(spec.top_level(root) - 1)))
        if back is not None:
            if book:
                parts.append("\\backmatter\n")
            parts.append(self._wrap_block(back, self.content(back, self._region("back"))))
        parts.append("\\end{document}\n")
        # Nach jedem Teil eine Leerzeile, sonst nimmt \\ifbool den nächsten Befehl als Argument
        return "\n\n".join(p.strip("\n") for p in parts if p.strip("\n")) + "\n"

    def _sz_mode(self) -> str:
        mode = {"normal": "NORMAL", "aggressive": "AGGRESSIV", "radical": "RADIKAL"}[self.config("text", "sz")]
        return "\n".join(("" if m == mode else "%") + f"\\booltrue{{SZ_{m}}}"
                         for m in ("NORMAL", "AGGRESSIV", "RADIKAL"))

    def _bible_parts(self) -> dict[str, str]:
        if not self.bible:
            return {"BABEL": "", "BIBLEPACKAGES": "", "BIBLEDOC": "", "BIBLE": ""}
        conf = self.config
        chosen = {"Jahwe": "JHWH_Jahwe", "JHWH": "JHWH_JHWH", "HERR": "JHWH_HERR",
                  "hebrew": "JHWH"}[conf("bible", "yhwh")]
        yhwh = "\n".join(("" if b == chosen else "%") + f"\\booltrue{{{b}}}"
                         for b in ("JHWH_Jahwe", "JHWH_JHWH", "JHWH_HERR", "JHWH"))
        return {
            "BABEL": "polutonikogreek,", "BIBLEPACKAGES": _template("bibel_pakete.tex"),
            "BIBLE": _template("bibel.tex", YHWH=yhwh,
                               EMPHASIS="\\textbf" if conf("bible", "emphasis") == "bold" else "\\textit"),
            "BIBLEDOC": _template("bibel_dokument.tex", STYLEDE=conf("bible", "style_de"),
                                  STYLEEN=conf("bible", "style_en"),
                                  FORMAT="kurz" if conf("bible", "names") == "short" else "lang",
                                  FORMATEN="" if conf("bible", "names") == "short" else "\n  \\brfullname"),
        }

    def _foreign_languages(self) -> str:
        names = sorted({spec.FOREIGN[el.get("language")] for el in self.root.iter("foreign")} - {"ngerman", "english"})
        # nicht als babel-Option: Französisch würde dann z.B. ! in Registereinträgen verändern
        return "".join(f"\\babelprovide[import]{{{name}}}\n" for name in names)

    def _biblatex(self) -> str:
        if self.root.find(".//cite") is None and self.root.find(".//bibliography") is None:
            return ""
        categories = ""
        if self.categories:
            names = list(self.categories.values())
            categories = "".join(f"\\DeclareBibliographyCategory{{{n}}}\n" for n in names)
            rest = " and ".join(f"not category={n}" for n in names)
            categories = ("\n%% Getrennte Literaturverzeichnisse\n" + categories
                          + f"\\defbibfilter{{uebrige}}{{{rest}}}\n")
        return _template("literatur.tex", STYLE=self.config("literature", "style"), CATEGORIES=categories,
                         RESOURCES="\n".join(f"\\addbibresource{{{f}}}" for f in self.config.bib_files()))

    def _registers(self) -> str:
        names = registers(self.root, self.config)
        if not names:
            return ""
        scripture = "\\renewcommand{\\biblerefindex}{\\index{scripture}} % Register der Bibelstellen\n"
        return _template("register.tex", SCRIPTURE=scripture if self.bible else "", MAKEINDEX="\n".join(f"\\makeindex{{{n}}}" for n in names),
                         LEVEL=self._index_level(0))

    def _index_level(self, depth: int) -> str:
        return spec.LEVELS[spec.top_level(self.root, "back") + depth]

    def _meta(self) -> str:
        meta = self.root.find("meta")
        used = self.langs if len(self.langs) > 1 else [None]
        out = []
        per_lang = {lang: [] for lang in used}
        for tag, macro in _META.items():
            found = meta.findall(tag) if meta is not None else []
            default = "\\the\\year" if tag == "year" else ""

            def line(el):
                return f"\\newcommand{{\\{macro}}}{{{default if el is None or spec.is_empty(el) else self._inline(el, Context(title=True, plain=True))}}}"

            if any(spec.only_tokens(el)[0] for el in found) and used != [None]:
                for lang in used:
                    hit = next((el for el in found if spec.visible(el, lang, "pdf")), None)
                    per_lang[lang].append("  " + line(hit))
            else:
                out.append(line(found[0] if found else None))
        for define in meta.findall("define") if meta is not None else []:
            langs, name = spec.only_tokens(define)[0], define.get("name")
            line = f"\\newcommand{{\\{name}}}{{{self._inline(define, Context())}}}"
            if any(name in phrases for phrases in spec.PHRASES.values()):
                line = f"\\let\\{name}\\relax" + line      # ersetzt den aus mhsdefault.tex
            if langs and used != [None]:
                for lang in langs:
                    per_lang[lang].append("  " + line)
            else:
                out.append(line)
        for lang, lines in per_lang.items():
            if lines:
                out.append("\n" + _lang_block(lang, "\n".join(lines)))
        return "\n".join(out)

    # --------------------------------------------------------------- Inhalt

    def content(self, el, ctx) -> str:
        return _finish(self._raw(el, ctx))

    def _raw(self, el, ctx) -> str:
        """Gemischter Inhalt mit _PAR und _BRK."""
        out = [self._text(el.text, ctx)]
        for child in el:
            if child.tag not in ("meta", "preamble", "front", "back", "title", "term", "caption"):
                out.append(self.element(child, ctx))
            tail = self._text(child.tail, ctx)
            if child.tag == "br":
                tail = tail.lstrip(_WS)         # _el_br endet schon mit einem Zeilenwechsel
                if tail[:1] in ("[", "*"):
                    tail = "{}" + tail      # sonst Argument von \\
                elif tail[:1] in ("~", "\u00a0"):
                    tail = "\\null" + tail   # am Zeilenanfang verschwindet ein festes Leerzeichen sonst
            out.append(tail)
        return "".join(out)

    def _inline(self, el, ctx) -> str:
        """Inhalt eines Elements innerhalb eines Absatzes."""
        return self.content(el, replace(ctx, in_arg=True)).replace("\n\n", "\n")

    def _text(self, s, ctx) -> str:
        if not s:
            return ""
        s = s.replace("\r\n", "\n")
        s = re.sub(r"[ \t]*\n[ \t]*", "\n", s)
        s = re.sub(r"[ \t]+", " ", s)
        parts = re.split(r"\n{2,}", s)
        if ctx.tt:
            return _PAR.join(escape.typewriter(p) for p in parts)
        if ctx.title:           # in den Lesezeichen des PDFs gibt es keine Ligaturen
            parts = [p.replace("---", "—").replace("--", "–") for p in parts]
        return _PAR.join(self._esc(p, ctx) for p in parts)

    def _esc(self, s, ctx=Context()) -> str:
        return escape.text(s, ctx.quoted)

    def element(self, el, ctx) -> str:
        langs = spec.only_tokens(el)[0]
        inner = replace(ctx, in_arg=True) if langs else ctx
        mark = self._mark(el)
        if el.tag in spec.INLINE:
            handler = getattr(self, "_el_" + el.tag, None)
            out = mark + (handler(el, inner) if handler else self._simple(el, inner))
            return _wrap_inline(out, langs)
        body = mark + getattr(self, "_el_" + el.tag)(el, inner)
        if langs:
            return _PAR + self._wrap_block(el, _finish(body)) + _PAR
        if el.tag in ("textunit", "p", "block", "paragraphs", "minihead", "toc", "pagebreak", "rule", "table", "figure", "pdfpages",
                      "bibliography", "printindex", "include"):
            return _PAR + body + _PAR
        return _BRK + body + _BRK

    def _wrap_block(self, el, body) -> str:
        for lang in spec.only_tokens(el)[0]:
            body = _lang_block(lang, body)
        return body

    # ------------------------------------------------------------ Überschriften

    def _el_textunit(self, el, ctx) -> str:
        ctx = replace(ctx, level=ctx.level + 1)
        titles = []
        for title in el.findall("title"):
            titles.append(self._wrap_block(title, self._mark(title) + self._title(el, title, ctx)))
        return _PAR.join(titles) + _PAR + self._raw(el, ctx)

    def _title(self, el, title, ctx) -> str:
        command = spec.LEVELS[ctx.level]
        ctx = replace(ctx, title=True)
        long = self._inline(title, ctx)
        short = None
        if title.get("short"):
            short = self._esc(" ".join(title.get("short").split()))
        elif any(True for _ in title.iter(*_NOT_IN_TOC)) or any(map(_indexed, title.iter("hebrew", "greek"))):
            short = self._inline(title, replace(ctx, plain=True))
        label = f"\n\\label{{{el.get('id')}}}" if el.get("id") else ""

        in_toc = el.get("toc") != "no"

        if el.get("numbered") == "no" or not self.numbering:
            # \markboth/\markright: Kolumnentitel, den die Sternform nicht setzt
            extra = []
            first = LEVEL_CHAPTER if self.cls != "scrartcl" else LEVEL_CHAPTER + 1
            entry = short or long
            if in_toc:
                extra.append(f"\\addcontentsline{{toc}}{{{command}}}{{{entry}}}")
            if ctx.level == first:
                extra.append(f"\\markboth{{{entry}}}{{{entry}}}")
            elif ctx.level == first + 1:
                extra.append(f"\\markright{{{entry}}}")
            return "\n".join([f"\\{command}*{{{long}}}{label}", *extra])

        option = ""
        if not in_toc:
            option = "[tocentry={}" + (f",head={{{short}}}" if short else "") + "]"
        elif short and re.search(r"[=\]]", short):
            option = f"[tocentry={{{short}}},head={{{short}}}]"
        elif short:
            option = f"[{short}]"
        return f"\\{command}{option}{{{long}}}{label}"

    def _el_minihead(self, el, ctx):
        return f"\\minisec{{{self._inline(el, ctx)}}}"

    # ------------------------------------------------------------------ Blöcke

    def _el_p(self, el, ctx):
        return self._raw(el, ctx)

    def _el_block(self, el, ctx):
        return self._raw(el, ctx)

    def _el_paragraphs(self, el, ctx):
        indented = (el.get("style") or self.config("document", "paragraphs")) == "indented"
        first = next((x for x in el if x.tag != "anchor"), None)
        # Der erste Absatz steht ohne Einzug und mit dem bisherigen Abstand nach oben
        text = (el.text or "").strip(_WS) or first is not None and (
            first.tag in spec.INLINE or first.tag == "p" and not spec.only_tokens(first)[0])
        start = "\\noindent" if indented and text else ""
        return (f"\\begingroup\n{start}\\setparagraphs{'indented' if indented else 'separated'}\n"
                f"{self.content(el, ctx)}\n\\par\\endgroup")

    def _environment(self, name, el, ctx):
        return f"\\begin{{{name}}}\n{self.content(el, ctx)}\n\\end{{{name}}}"

    def _el_blockquote(self, el, ctx):
        return self._environment("quote", el, replace(ctx, quoted=True))

    def _el_center(self, el, ctx):
        return self._environment("center", el, ctx)

    def _el_right(self, el, ctx):
        return self._environment("flushright", el, ctx)

    def _el_rule(self, el, ctx):
        return "\\bigskip\n\\hrule\n\\bigskip"

    def _el_pagebreak(self, el, ctx):
        return "\\newpage"

    def _el_toc(self, el, ctx):
        return {"figures": "\\listoffigures", "tables": "\\listoftables"}.get(el.get("of"), "\\tableofcontents")

    def _el_include(self, el, ctx):
        if not spec.is_part(el):
            return self._raw(el, ctx)
        name = build.part_name(self.name, Path(el.get("src")))
        # Auch am Dateiende braucht \ifbool eine Leerzeile
        self.parts[name] = el.get("src"), self.content(el, ctx) + "\n\n"
        return f"%%%TEIL {name}\n\\include{{{name}}}"      # die Markierung liest "go"

    # --------------------------------------------------------- Tabellen, Bilder

    def _caption(self, el, ctx) -> str:
        """Text der Beschriftung; mehrere <caption> für verschiedene Sprachen werden verbunden."""
        out = ""
        for caption in el.findall("caption"):
            text = self._mark(caption) + self._inline(caption, replace(ctx, title=True))
            out += _wrap_inline(text, spec.only_tokens(caption)[0])
        return out

    def _el_table(self, el, ctx):
        """Wählt die Umgebung nach den Anforderungen.

                                        mit Umbruch    ohne (*)
        kurz                            tabularx       tabular      (mit Beschriftung in table)
        mehrseitig, Fußnoten, ortsfest  xltabular      longtable
        (*) keine Spalte, die sich den übrigen Platz teilt
        """
        rows = spec.rows(el)
        cols = spec.columns(el, self.config("tables", "justify"))
        style = el.get("style") or self.config("tables", "style")
        grid, rules = style == "lines", style == "booktabs"
        colspec = [_column(c, el.get("valign")) for c in cols]
        colspec = "|" + "|".join(colspec) + "|" if grid else "".join(colspec)

        heads = []
        while rows and spec.is_head(rows[0]):
            heads.append(rows.pop(0))
        if not rows:                    # nur Kopfzeilen: als gewöhnliche Zeilen setzen
            heads, rows = [], heads
        head = [self._row(r, cols, ctx, grid, dark=grid) for r in heads]
        top, middle = {"lines": ("\\hline", None), "plain": (None, None)}.get(style, ("\\toprule", "\\midrule"))
        head = [x for x in (top, *head, middle if heads else None) if x]

        caption = self._caption(el, ctx)
        plain = self._caption(el, replace(ctx, plain=True))     # ohne Registereinträge
        short = f"[{{{plain}}}]" if plain != caption else ""
        label = f"\\label{{{el.get('id')}}}" if caption and el.get("id") else ""

        # Kurze Tabellen bleiben auf einer Seite; lange müssen umbrechen können
        split = el.get("split") == "yes" or not el.get("split") and el.get("float") != "yes" and (
            len(rows) > _KEEP_ROWS or el.find(".//figure") is not None
            or len(" ".join("".join(el.itertext()).split())) > _KEEP_CHARS
            or _table_lines(rows, cols, float(el.get("spacing") or self.config("tables", "spacing"))) > _KEEP_LINES)
        floating = el.get("float") == "yes" or bool(caption) and el.get("float") != "no"
        long = split or spec.has_notes(el) or bool(caption) and not floating

        flexible = any(c.width == "fill" for c in cols)
        env = {(True, True): "xltabular", (True, False): "longtable",
               (False, True): "tabularx", (False, False): "tabular"}[long, flexible]
        width = f"{{{_width(el.get('width') or '100%')}}}" if flexible else ""
        begin, end = f"\\begin{{{env}}}{width}{{{colspec}}}", f"\\end{{{env}}}"
        body = [self._row(r, cols, ctx, grid, keep=long and not split and r is not rows[-1]) for r in rows]

        setup = []
        spacing = el.get("spacing") or self.config("tables", "spacing")
        if float(spacing) != 1:
            setup.append(f"\\renewcommand{{\\arraystretch}}{{{spacing}}}")
        if flexible and el.get("valign") in ("middle", "bottom"):
            setup.append(f"\\cells{el.get('valign')}")

        if not long:
            lines = [*setup, begin, *head, *body, *(["\\bottomrule"] if rules else []), end]
            if not floating:
                return "\n".join(["\\begin{center}", *lines, "\\end{center}"])
            title = [f"\\caption{short}{{{caption}}}{label}"] if caption else []
            return "\n".join(["\\begin{table}[htbp]", "\\centering", *title, *lines, "\\end{table}"])

        lines = [begin]
        if caption:
            lines += [f"\\caption{short}{{{caption}}}{label}\\\\", *head, "\\endfirsthead",
                      f"\\caption[]{{{plain} (\\continuedname)}}\\\\"]
        if head or caption:
            lines += [*head, "\\endhead"]
        if rules:
            lines += ["\\midrule", "\\endfoot", "\\bottomrule", "\\endlastfoot"]
        lines += [*body, end]
        return "\n".join(["\\begingroup", *setup, *lines, "\\endgroup"] if setup else lines)

    def _row(self, row, cols, ctx, grid, dark=False, keep=False) -> str:
        cells, position = [], 0
        for cell in row:
            n = spec.span(cell)
            text = self.content(cell, replace(ctx, in_arg=True, cell=True))
            if spec.is_head(row) and text:
                text = f"\\textbf{{{text}}}"
            if dark:
                text = f"\\textcolor{{white}}{{{text}}}"
            if n > 1:
                column = _span_column(cols[position:position + n], grid, position == 0)
                text = f"\\multicolumn{{{n}}}{{{column}}}{{{text}}}"
            elif not cells and re.match(f"(?:{_LINE}[0-9:]+{_LINE})*[\\[*]", text):
                text = "{}" + text      # sonst Argument des vorangehenden \\\\
            cells.append(text)
            position += n
        line = self._mark(row) + ("\\rowcolor{black}" if dark else "")
        line += " & ".join(cells) + " \\\\"
        if keep:                        # \\hline ließe einen Seitenwechsel zu
            line += f"\\keepline{{{len(cols)}}}" if grid else "\\keeprow"
        elif grid:
            line += "\\hline"
        return _wrap_inline(line, spec.only_tokens(row)[0], own_lines=True)

    def _el_figure(self, el, ctx):
        width, height = el.get("width"), el.get("height")
        options = []
        if width:
            options.append(f"width={_width(width)}")
        if height:
            options.append(f"height={height}")
        if not width:
            options.append("max width=\\linewidth")
        image = f"\\includegraphics[{','.join(options)}]{{{el.get('src')}}}"
        if ctx.cell:
            return image
        caption = self._caption(el, ctx)
        if not caption:
            return f"\\begin{{center}}\n{image}\n\\end{{center}}"
        label = f"\\label{{{el.get('id')}}}" if el.get("id") else ""
        plain = self._caption(el, replace(ctx, plain=True))
        short = f"[{{{plain}}}]" if plain != caption else ""
        return f"\\begin{{figure}}[htbp]\n\\centering\n{image}\n\\caption{short}{{{caption}}}{label}\n\\end{{figure}}"

    def _el_pdfpages(self, el, ctx):
        pages = re.sub(r"\s", "", el.get("pages") or "-")       # - steht für alle Seiten
        angle = f",angle={el.get('rotate')}" if el.get("rotate") else ""
        return f"\\includepdf[pages={{{pages}}}{angle}]{{{el.get('src')}}}"

    # -------------------------------------------------- Literatur und Register

    def _el_bibliography(self, el, ctx):
        keys = tuple((el.get("keys") or "").split())
        lines = []
        if el.get("also"):
            lines.append(f"\\nocite{{{','.join(el.get('also').split())}}}")
        options = ["heading=bibintoc"]
        if keys:
            joined = ",".join(keys)
            lines.append(f"\\nocite{{{joined}}}\\addtocategory{{{self.categories[keys]}}}{{{joined}}}")
            options.insert(0, f"category={self.categories[keys]}")
        elif self.categories:
            options.insert(0, "filter=uebrige")
        if el.get("title"):
            options.append(f"title={{{escape.text(el.get('title'))}}}")
        lines.append(f"\\printbibliography[{', '.join(options)}]")
        return "\n".join(lines)

    def _el_printindex(self, el, ctx):
        title = escape.text(el.get("title")) if el.get("title") else (
            {"scripture": "\\scripturename", "hebrew": "\\hebrewwordsname",
             "greek": "\\greekwordsname"}.get(el.get("name"), "\\registername"))
        # In einer Überschrift steht das Register im Inhaltsverzeichnis eine Ebene tiefer
        depth = ctx.level + 1 - spec.top_level(self.root, ctx.region)
        level = self._index_level(min(depth, len(spec.LEVELS) - 1 - spec.top_level(self.root, "back")))
        lines = [f"\\renewcommand{{\\indexlevel}}{{{level}}}", f"\\printindex{{{el.get('name', 'general')}}}{{{title}}}"]
        return "\n".join(lines)

    def _el_list(self, el, ctx):
        kind = el.get("type", "bullet")
        env = {"bullet": "itemize", "plain": "itemize", "terms": "description"}.get(kind, "enumerate")
        options = []
        if kind in ("alpha", "roman"):
            options.append({"alpha": "label=\\alph*)", "roman": "label=\\roman*)"}[kind])
        if kind == "plain":             # ohne Zeichen, Folgezeilen eingerückt
            options.append("label={},labelwidth=0pt,labelsep=0pt,leftmargin=1.5em,itemindent=-1em")
        if el.get("continue") == "yes":
            options.append("resume")
        if el.get("start"):
            options.append(f"start={el.get('start')}")
        if el.get("compact") == "yes":
            options.append("nosep")
        if any(i.find("term") is not None or len(i.get("term", "")) > 50 for i in el):
            options.append("style=unboxed")     # lange Begriffe brechen sonst nicht um
        if el.get("bold") == "no":
            options.append("font=\\normalfont")
        begin = f"\\begin{{{env}}}" + (f"[{','.join(options)}]" if options else "")
        lines = [begin]
        for item in el:
            langs = spec.only_tokens(item)[0]
            term = self._esc(item.get("term", ""), ctx) + "".join(
                _wrap_inline(self._inline(t, ctx).strip(), spec.only_tokens(t)[0]) for t in item.findall("term"))
            if term:
                term = f"[{{{term}}}]" if "]" in term else f"[{term}]"
            body = self.content(item, replace(ctx, in_arg=True) if langs else ctx)
            if item.find("term") is not None:
                body = body.lstrip()
            if not term and re.match(f"(?:{_LINE}[0-9:]+{_LINE})*\\[", body):
                body = "{}" + body          # sonst hielte LaTeX den Text für eine Marke
            lines.append(_wrap_inline(f"{self._mark(item)}\\item{term} {body}", langs, own_lines=True))
        return "\n".join([*lines, f"\\end{{{env}}}"])

    def _el_verbatim(self, el, ctx):
        text = spec.verbatim_text(el)
        if ctx.in_arg or "\\end{verbatim}" in text:
            return escape.verbatim_lines(text)
        return f"\\begin{{verbatim}}\n{text}\n\\end{{verbatim}}"

    # ----------------------------------------------------------------- Im Text

    def _simple(self, el, ctx):
        return f"\\{_SIMPLE[el.tag]}{{{self._inline(el, ctx)}}}"

    def _el_span(self, el, ctx):
        return self._inline(el, ctx)

    def _el_code(self, el, ctx):
        return f"\\texttt{{{self._inline(el, replace(ctx, tt=True))}}}"

    def _el_color(self, el, ctx):
        return f"\\textcolor{{{el.get('name')}}}{{{self._inline(el, ctx)}}}"

    def _el_quote(self, el, ctx):
        return f"\\enquote{{{self._inline(el, replace(ctx, quoted=True))}}}"

    def _el_br(self, el, ctx):
        return "\\newline\n" if ctx.cell else "\\\\\n"

    def _el_hyphen(self, el, ctx):
        return "{-}"

    def _el_thin(self, el, ctx):
        return "\\,"

    def _el_ellipsis(self, el, ctx):
        return "\\ldots{}"

    def _symbol(self, el, ctx):
        # {*}: nach \\ wäre der Stern sonst ein Teil des Befehls
        return "{*}" if el.tag == "born" else self._esc(spec.SYMBOLS[el.tag], ctx)

    _el_born = _el_died = _el_married = _el_divorced = _symbol

    def _el_tex(self, el, ctx):
        text = el.text or ""
        # Ein Kommentar in der letzten Zeile würde den folgenden Text verschlucken
        return text + "\n" if re.search(r"(?<!\\)%[^\n]*\Z", text) else text

    def _el_math(self, el, ctx):
        text = re.sub(r"\n\s*\n", "\n", (el.text or "").strip())
        return f"\\[{text}\\]" if el.get("display") == "yes" else f"${text}$"

    def _el_fn(self, el, ctx):
        if ctx.plain:
            return ""
        body = self.content(el, replace(ctx, in_arg=True, quoted=False, tt=False, cell=False, title=False))
        return f"\\{'pfootnote' if chr(10) * 2 in body else 'footnote'}{{{body}}}"

    def _el_cite(self, el, ctx):
        if ctx.plain and el.get("note") == "yes":
            return ""
        keys = ",".join(el.get("key").split())
        at = "".join(f"\\textit{{{self._esc(s, ctx)}}}" if i % 2 else self._esc(s, ctx)
                     for i, s in enumerate(self.config.split_italic(el.get("at") or "")))
        at = f"[{{{at}}}]" if "]" in at else f"[{at}]" if at else ""
        command = {"title": "citetitle", "full": "fullcite"}.get(el.get("show"), "cite")
        out = f"\\{command}{at}{{{keys}}}"
        if el.get("note") == "yes":
            return f"\\footcite{at}{{{keys}}}" if command == "cite" else f"\\footnote{{{out}.}}"
        return out

    def _el_use(self, el, ctx):
        return f"{{\\{spec.phrase_name(el)}}}"

    _el_adloc = _el_heiden = _el_epistle = _el_Epistle = _el_use
    _el_frohbotschaftnominativ = _el_frohbotschaftdativ = _el_use

    def _el_strongno(self, el, ctx):
        number = self._inline(el, ctx).strip()
        return self._el_use(el, ctx) + (f"~{number}" if number else "")

    def _el_foreign(self, el, ctx):
        name = spec.FOREIGN[el.get("language")]
        # Anführungszeichen der Sprache; Latein behält die der Umgebung
        quotes = f"\\setquotestyle{{{name}}}" if name != "latin" and el.find(".//quote") is not None else ""
        return f"\\foreignlanguage{{{name}}}{{{quotes}{self._inline(el, ctx)}}}"

    def _el_index(self, el, ctx):
        if ctx.plain:
            return ""
        name = _register(el)
        # Teile zwischen ! sind Haupt- und Unterbegriff: je (Druckform, Klartext)
        levels = [["", ""]]

        def add_text(s):
            for i, piece in enumerate((s or "").split("!")):
                if i:
                    levels.append(["", ""])
                piece = re.sub(r"[ \t\r\n]+", " ", piece)
                levels[-1][0] += escape.text(piece)
                levels[-1][1] += piece

        add_text(el.text)
        for child in el:
            levels[-1][0] += _MARKS.sub("", self.element(child, replace(ctx, quoted=False, title=True, plain=True)))
            words = name in bible.WORD_REGISTERS and child.tag in bible.WORD_REGISTERS
            levels[-1][1] += bible.alphabetical(child.text) if words else _plain_text(child)
            add_text(child.tail)
        sort = [s.strip() for s in (el.get("sort") or "").split("!")]
        entries = []
        for i, (printed, plain) in enumerate(levels):
            entries.append(_index_entry(printed, sort[i] if i < len(sort) and sort[i] else plain))
        entry = "!".join(entries)
        if name == "general":
            return f"\\idx{{{entry}}}"
        return f"\\idxin{{{name}}}{{{entry}}}"

    # ------------------------------------------------------------------- Bibel

    def _el_bible(self, el, ctx):
        index = el.get("index") != "no" and not ctx.plain
        show = el.get("show", "full")
        if show == "none":
            if not index:
                return ""
            return self._index_places(el.get("ref"))
        names = el.get("name")
        if not names:
            return self._places(el.get("ref"), index, show)
        # Buchnamen nur für diese Stelle umschalten, in einer Gruppe; der Registereintrag
        # steht außerhalb, damit er derselbe bleibt wie bei den anderen Stellen
        de, en = ("lang", "\\brfullname") if names == "long" else ("kurz", "\\brabbrvname")
        text = f"{{\\ifbool{{LANG_DE}}{{\\biblerefformat{{{de}}}}}{{{en}}}{self._places(el.get('ref'), False, show)}}}"
        if index:
            text += self._index_places(el.get("ref"))
        return text

    @staticmethod
    def _index_places(ref) -> str:
        """Nur die Registereinträge einer Stelle, ohne sichtbaren Text."""
        return "".join(f"\\iibibleverse{{{p.book}}}{p.where}" for p in bible.parse_ref(ref))

    def _places(self, ref, index, show="full") -> str:
        out, shown = [], None
        for p in bible.parse_ref(ref):
            form = {"": show, "book": "full", "chapter": "chvs", "verse": "vs"}[p.joined]
            if show == "ch" and bible.has_verses(p.where):
                # nur das Kapitel drucken, die ganze Stelle ins Register
                chapters = bible.chapters(p.where)
                text = f"\\iibibleverse{{{p.book}}}{p.where}" if index else ""
                if (p.book, chapters) != shown:
                    command = "bibleverse" if p.joined == "book" else "biblechvs"
                    text = ("; " if shown else "") + f"\\{command}{{{p.book}}}{chapters}" + text
                    shown = p.book, chapters
                out.append(text)
                continue
            if form == "ch":
                form = "chvs"
            command = {"full": "bibleverse", "chvs": "biblechvs", "vs": "biblevs"}[form]
            text = f"\\{'i' if index else ''}{command}{{{p.book}}}{p.where}"
            out.append({"": "", "verse": "{\\elemsep}"}.get(p.joined, "; ") + text)
            shown = p.book, bible.chapters(p.where)
        return "".join(out)

    def _el_verse(self, el, ctx):
        text = self.content(el, replace(ctx, quoted=True, in_arg=True))
        if el.get("quotes") != "no":
            text = f"\\enquote{{{text}}}"
        if el.get("bible") and self.config.shown(el, "showversion"):
            command = "longbiblename" if self.config("bible", "verse_version") == "long" else "biblename"
            text += f" (\\{command}{{{el.get('bible')}}})"
        index = el.get("index") != "no"
        if el.get("ref") and self.config.shown(el, "showref"):
            text += " ---\n" + self._places(el.get("ref"), index)
        elif el.get("ref") and index:
            text += self._index_places(el.get("ref"))
        return f"\\begin{{\\bibleverseformat}}\n{text}\n\\end{{\\bibleverseformat}}"

    def _long_version(self, el) -> bool:
        """long="yes"/"no" am Element, sonst die Einstellung [bible] version."""
        return el.get("long") == "yes" if el.get("long") else self.config("bible", "version") == "long"

    def _el_version(self, el, ctx):
        # \mhslongbiblename: der Name ohne das Kursiv, das mhsdefault.tex um \longbiblename legt
        text = f"\\{'mhslongbiblename' if self._long_version(el) else 'biblename'}{{{el.get('key')}}}"
        italic = el.get("italic") or self.config("bible", "version_italic")
        return f"\\textit{{{text}}}" if italic == "yes" else text

    def _el_printversions(self, el, ctx):
        """Tabelle der Übersetzungen, je Sprache die, die in ihrer Fassung vorkommen; title: mit Überschrift."""
        table = spec.versions_table(el, bible.version_names(), "pdf", spec.doc_langs(self.root))
        if not spec.rows(table):
            return ""
        text = self._el_table(table, ctx)
        if el.get("align") == "left":
            text = "\n".join(["\\begingroup", "\\setlength{\\LTleft}{0pt}\\setlength{\\LTright}{\\fill}", text,
                              "\\endgroup"])
        if not el.get("title"):
            return text
        heading = spec.versions_heading(el)
        text = self._title(heading, heading[0], replace(ctx, level=ctx.level + 1)) + _PAR + text
        # Ohne Übersetzungen in einer Sprache entfällt dort auch die Überschrift
        heads = [r.get("lang") for r in spec.rows(table) if spec.is_head(r)]
        return text if None in heads or len(heads) == len(self.langs) else _lang_block(heads[0], _finish(text))

    def _el_hebrew(self, el, ctx):
        return self._hebrew(el, ctx) + self._word_index(el, ctx)

    def _el_greek(self, el, ctx):
        return self._greek(el, ctx) + self._word_index(el, ctx)

    def _word_index(self, el, ctx) -> str:
        """Registereintrag für <hebrew> und <greek>, derselbe wie von Hand mit <index><greek>…</greek></index>.

        Er steht im Wortregister der Sprache. Ohne die Umschrift: Sie ist je nach Sprache verschieden, das Wort soll nur einmal im Register stehen.
        """
        if ctx.plain or not _indexed(el):
            return ""
        word = etree.Element(el.tag)
        own = el.get("index", "yes")        # ein eigenes Wort, meist die Grundform
        word.text = el.text if own == "yes" else own
        cj = el.get("cj")
        if own == "yes" and cj and not re.search("[|!]", cj):        # die beiden haben für makeindex eine eigene Bedeutung
            word.set("cj", cj)
        printed = (self._hebrew if el.tag == "hebrew" else self._greek)(word, replace(ctx, title=True))
        return f"\\idxin{{{el.tag}}}{{{_index_entry(printed, bible.alphabetical(word.text))}}}"

    def _hebrew(self, el, ctx):
        original = " ".join(el.text.split())
        cj = " ".join((el.get("cj") or "").split()) or " ".join(bible.to_cjhebrew(el.text).split())
        translit = self._esc(el.get("translit") or "")
        show = el.get("show") or ("both" if translit else "original")
        if show == "translit":
            return f"\\transliteration{{{translit}}}"
        if show == "both" and not ctx.title:
            return f"\\quotehebrew{{{{\\larger[1]\\cjRL{{{cj}}}}}}}{{{original}}}{{{translit}}}"
        return f"\\hdquotehebrew{{{cj}}}{{{translit}}}" if show == "both" else f"\\hdhebrew{{{cj}}}"

    def _greek(self, el, ctx):
        translit = self._esc(el.get("translit") or "")
        show = el.get("show") or ("both" if translit else "original")
        parts = []
        if show != "translit":
            parts.append(f"\\quotegreek{{{escape.text(bible.greek(' '.join(el.text.split())))}}}")
        if show != "original":
            parts.append(f"\\transliteration{{{translit}}}")
        return " ".join(parts)

    def _el_yhwh(self, el, ctx):
        if any(True for _ in el.iterancestors("index")):
            return "{\\jhwh}"
        case = {"nom": "N", "gen": "G", "dat": "D", "acc": "A"}[el.get("case", "nom")]
        return (f"{{\\jhwh{case}{'U' if el.get('cap') == 'yes' else 'L'}"
                f"{'A' if el.get('article') == 'yes' else ''}}}")

    def _el_anchor(self, el, ctx):
        if ctx.plain:
            return ""
        return f"\\anchor{{{el.get('id')}}}"

    def _el_link(self, el, ctx):
        url = escape.url(el.get("href"))
        text = self._inline(el, ctx)
        return f"\\href{{{url}}}{{{text}}}" if text else f"\\url{{{url}}}"

    def _el_ref(self, el, ctx):
        to = el.get("to")
        kind = self.targets.get(to)
        text = self._inline(el, ctx)
        show = el.get("show", "full")
        if text:
            return f"\\hyperref[{to}]{{{text}}}"
        if kind in ("table", "figure") and show in ("full", "number"):
            return (f"\\{kind}name~" if show == "full" else "") + f"\\ref{{{to}}}"
        if show == "number" and kind == "heading":
            return f"\\ref{{{to}}}"
        if show == "full" and kind == "heading":
            return f"\\fullref{{{to}}}"
        if show == "page" or kind == "anchor":
            return f"\\bilingualpageref{{{to}}}"
        return f"\\titleref{{{to}}}"         # Überschrift ohne Nummer


def registers(root, config: Config) -> list[str]:
    """Namen aller verwendeten Register."""
    names = {el.get("name", "general") for el in root.iter("printindex")} | {_register(el) for el in root.iter("index")}
    names |= {el.tag for el in root.iter(*bible.WORD_REGISTERS) if _indexed(el)}
    if bible.used(root, config):
        names.add("scripture")
    return sorted(names)


def _register(el) -> str:
    """Register eines <index>. Ohne name kommt ein hebräisches oder griechisches Hauptwort ins Wortregister."""
    if el.get("name"):
        return el.get("name")
    if len(el) and el[0].tag in bible.WORD_REGISTERS and not (el.text or "").strip():
        rest, sub, _ = (el[0].tail or "").partition("!")
        if not rest.strip() and (sub or len(el) == 1):
            return el[0].tag
    return "general"


def _indexed(el) -> bool:
    """Kommt <hebrew> oder <greek> von selbst ins Register? In <index> steht es schon, in <define> darf keines sein."""
    return el.get("index") != "no" and next(el.iterancestors("index", "define", "meta"), None) is None


def _index_entry(printed: str, sort: str) -> str:
    """Eine Ebene eines Registereintrags für makeindex: Sortierschlüssel@Druckform."""
    printed, key = printed.strip().replace("@", "{\\char64}").replace("|", "{\\char124}"), _sort_key(sort)
    return printed if key == printed or not key else f"{key}@{printed}"


def _plain_text(el) -> str:
    """Text zum Sortieren im Register."""
    if el.tag in ("hebrew", "greek"):
        if el.get("translit"):
            return el.get("translit")
        return bible.romanize(el.text) if el.tag == "greek" else el.get("cj") or bible.to_cjhebrew(el.text)
    if el.tag == "yhwh":
        return "Jahwe"
    if el.tag == "version":
        return el.get("key")
    if el.tag in spec.PHRASE_TAGS:
        phrase = spec.PHRASES[el.getroottree().getroot().get("lang", "de")].get(el.tag, el.tag)
        return f"{phrase} {el.text or ''}".strip()
    if el.tag in spec.SYMBOLS:
        return spec.SYMBOLS[el.tag]
    if el.tag in ("hyphen", "thin", "ellipsis"):
        return {"hyphen": "-", "thin": " ", "ellipsis": "…"}[el.tag]
    return (el.text or "") + "".join(_plain_text(child) + (child.tail or "") for child in el)


def _sort_key(s: str) -> str:
    """Sortierschlüssel für makeindex: Ä wie A, ß wie ss, ohne Sonderzeichen."""
    s = unicodedata.normalize("NFKD", s.replace("ß", "ss"))
    s = "".join(c for c in s if c.isascii() and (c.isalnum() or c in " -.,()/'"))
    return " ".join(s.split())


_RAGGED = {"left": "\\raggedright\\arraybackslash", "center": "\\centering\\arraybackslash",
           "right": "\\raggedleft\\arraybackslash", "full": ""}


def _column(col: spec.Column, valign: str | None) -> str:
    """Spaltenart in LaTeX. L, C, R und X richten sich senkrecht nach \\tabularxcolumn."""
    if col.width == "content":
        return col.justify[0]
    if col.width == "fill":
        return {"left": "L", "center": "C", "right": "R", "full": "X"}[col.justify]
    ragged = _RAGGED[col.justify] and f">{{{_RAGGED[col.justify]}}}"
    return f"{ragged}{ {'middle': 'm', 'bottom': 'b'}.get(valign, 'p') }{{{_width(col.width)}}}"


def _width(size: str) -> str:
    if not size.endswith("%"):
        return size
    factor = float(size[:-1]) / 100
    return "\\linewidth" if factor == 1 else f"{factor:g}\\linewidth"


def _span_column(cols, grid, first) -> str:
    """Spaltenart für eine Zelle, die mehrere Spalten überspannt."""
    n = len(cols)
    if all(c.width == "fill" for c in cols):
        rules = f"+{n - 1}\\arrayrulewidth" if grid else ""
        ragged = _RAGGED[cols[0].justify if len({c.justify for c in cols}) == 1 else "left"]
        column = f">{{\\hsize=\\dimexpr{n}\\hsize+{2 * (n - 1)}\\tabcolsep{rules}\\relax{ragged}}}X"
    else:
        column = "l"                    # schmale Spalten: kein Umbruch
    return f"{'|' if grid and first else ''}{column}{'|' if grid else ''}"


# Davon braucht das Inhaltsverzeichnis eine Fassung ohne Nebenwirkungen
_NOT_IN_TOC = ("fn", "anchor", "index", "cite", "bible")

# Bis zu dieser Größe werden Tabellen nicht auf zwei Seiten verteilt
_KEEP_ROWS, _KEEP_CHARS, _KEEP_LINES = 12, 1000, 30


def _table_lines(rows, cols, spacing) -> float:
    """Geschätzte Höhe in Zeilen: In schmalen Spalten braucht auch wenig Text viel Platz."""
    chars = 80 / len(cols)
    return sum(max((-(-len(" ".join("".join(c.itertext()).split())) // (chars * spec.span(c))) or 1) for c in row)
               + spacing - 1 for row in rows)

LEVEL_CHAPTER = spec.LEVELS.index("chapter")


def _lang_block(lang: str, body: str) -> str:
    """Sprachblock in der gewohnten Form.

    Dahinter muss eine Leerzeile stehen: \\ifbool nimmt sie als drittes Argument.
    """
    return f"\\ifbool{{LANG_{lang.upper()}}}{{\n\n{body.strip(chr(10))}\n\n}}%LANG_{lang.upper()}\n"


def _wrap_inline(body, langs, own_lines=False) -> str:
    nl = "\n" if own_lines else ""
    for lang in langs:
        body = f"\\ifbool{{LANG_{lang.upper()}}}{{{nl}{body}{nl}}}{{}}"
    return body


def _finish(s: str) -> str:
    mark = f"{_LINE}[0-9:]+{_LINE}"

    def gap(m):
        return ("\n\n" if _PAR in m[0] else "\n") + "".join(re.findall(mark, m[0])[-1:])
    s = re.sub(f"[{_WS}]*[{_PAR}{_BRK}](?:[{_WS}{_PAR}{_BRK}]|{mark}(?=[{_PAR}{_BRK}]))*", gap, s)
    return s.strip(_WS)
