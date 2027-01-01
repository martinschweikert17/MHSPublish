"""Markdown, wie Claude es schreibt, in Elemente von MHSPublish umwandeln (Tools → Importiere MD)."""

import re
import textwrap
from dataclasses import dataclass, field

from mhspublish import bible, stelle

WIDTH = 78

_FENCE = re.compile(r" {0,3}(```+|~~~+)")
_HEADING = re.compile(r" {0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*\Z")
_RULE = re.compile(r" {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*\Z")
_ITEM = re.compile(r"( *)(?:([-*+•])|(\d{1,4})[.)])(?:[ \t]+|\Z)")
_NOTE = re.compile(r"\[\^([^\]\s]+)\]:[ \t]*(.*)")
_TABLE_LINE = re.compile(r"[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*\Z")

_GREEK = r"[\u0370-\u037d\u037f-\u0386\u0388-\u03ff\u1f00-\u1fff][\u0300-\u036f\u0370-\u037d\u037f-\u0386\u0388-\u03ff\u1f00-\u1fff]*[’᾽]?"
_HEBREW = r"[\u0591-\u05f4\ufb1d-\ufb4f]+"
_WORDS = re.compile(rf"(?P<greek>{_GREEK}(?: {_GREEK})*)|(?P<hebrew>{_HEBREW}(?:[ ]{_HEBREW})*)")

_VERSES = r"\d{1,3}(?:ff|[a-f](?![a-zäöüß]))?(?:[-–]\d{1,3}(?:[,:]\d{1,3})?[a-f]?(?![a-zäöüß])|\.\d{1,3}[a-f]?(?![a-zäöüß]))*"
_PLACE = rf"\d{{1,3}}[,:]{_VERSES}(?![\d%])"
_REF = re.compile(rf"(?<![\w.,])(?P<book>(?:[1-5]\.?[ \u00a0]?)?[A-ZÄÖÜ][A-Za-zäöüß]*\.?)[ \u00a0]?(?P<place>{_PLACE})")
_PSALM = re.compile(r"(?<!\w)(?P<book>Ps|Psalm)[ \u00a0](?P<place>\d{1,3})(?![\w,:]|\.\d)")
_NEXT = re.compile(rf"(?P<between>[;,] |,? (?:und|sowie|oder|and|or) )(?P<place>{_PLACE})")
_BARE = re.compile(rf"(?<![\w.,:–-])(?P<place>{_PLACE})(?! ?(?:Prozent|percent|Mio|Mrd|Millionen|Milliarden|Euro|[ck]?m\b|k?g\b|°|€))")

# öffnendes Zeichen -> schließende
_QUOTES = {"«": "»", "»": "«", "„": "“”", "“": "”", "‹": "›", "‚": "‘", '"': '"'}


@dataclass
class Options:
    bible: bool = True              # Stellenangaben als <bible/>
    bible_index: bool = True        # ... mit Registereintrag
    words_index: bool = False       # Griechisch und Hebräisch ins Wortregister
    numbered: bool = False          # Überschriften mit Nummer
    book: str = ""                  # Buch für Stellen ohne Buch („1,22“); leer: sie bleiben Text


def convert(text: str, options: Options | None = None) -> str:
    """Das XML, eingerückt und umbrochen, zum Einfügen in einen Abschnitt."""
    return _Converter(options or Options()).convert(text)


def chunks(xml: str) -> list[str]:
    """Das XML an den Zeilenanfängen geteilt, die man einrücken darf; in <verbatim> und bei Leerzeilen nicht."""
    parts = [""]
    raw = False
    for line in xml.splitlines(keepends=True):
        if raw or not line.strip() or not parts[-1]:
            parts[-1] += line
        else:
            parts.append(line)
        raw = "<![CDATA[" in line or raw and "]]>" not in line
    return parts


@dataclass
class _Section:
    level: int
    title: str
    blocks: list = field(default_factory=list)      # Zeilenlisten


class _Converter:
    def __init__(self, options: Options):
        self.options = options
        self.notes: dict[str, str] = {}
        self.book = stelle.book(options.book) if options.book.strip() else ""

    def convert(self, text: str) -> str:
        lines = text.replace("\r\n", "\n").expandtabs(4).replace("\u200b", "").strip("\n").split("\n")
        lines = textwrap.dedent("\n".join(lines)).split("\n")
        lines = self._collect_notes(lines)
        return "\n".join(self._sections(self._blocks(lines))).strip("\n") + "\n" if any(map(str.strip, lines)) else ""

    def _collect_notes(self, lines: list[str]) -> list[str]:
        rest, fence = [], ""
        for line in lines:
            if m := _FENCE.match(line):
                fence = "" if fence and m[1].startswith(fence) else fence or m[1]
            if not fence and (m := _NOTE.match(line)):
                self.notes[m[1]] = m[2]
            else:
                rest.append(line)
        return rest

    # ------------------------------------------------------------- Blöcke

    def _sections(self, blocks: list) -> list[str]:
        """Überschriften in verschachtelte <textunit>s umsetzen."""
        root = _Section(0, "")
        stack = [root]

        def close():
            done = stack.pop()
            title = self._inline(done.title)
            plain = "<" not in title
            number = "" if self.options.numbered else ' numbered="no"'
            out = [f'<textunit title="{title.replace(chr(34), "&quot;")}"{number}>' if plain else f"<textunit{number}>"]
            if not plain:
                out += _wrap(f"<title>{title}</title>", 2)
            for block in done.blocks:
                out += ["", *_indent(block)]
            stack[-1].blocks.append([*out, "</textunit>"])

        for i, (kind, value) in enumerate(blocks):
            if kind == "heading":
                level, title = value
                while stack[-1].level >= level:
                    close()
                stack.append(_Section(level, title))
            elif kind == "rule" and (i + 1 == len(blocks) or blocks[i + 1][0] == "heading"):
                continue                        # nur Trennlinie vor der nächsten Überschrift
            else:
                stack[-1].blocks.append(self._block(kind, value))
        while len(stack) > 1:
            close()
        return [line for block in root.blocks for line in ("", *block)]

    def _block(self, kind: str, value) -> list[str]:
        if kind == "text":
            return _wrap(self._inline(value))
        if kind == "heading":                   # in Zitaten und Listenpunkten
            return _wrap(f"<minihead>{self._inline(value[1])}</minihead>")
        if kind == "rule":
            return ["<rule/>"]
        if kind == "code":
            code = "\n".join(value).replace("]]>", "]]]]><![CDATA[>")
            return ["<verbatim><![CDATA[", *code.split("\n"), "]]></verbatim>"]
        if kind == "quote":
            return ["<blockquote>", *_indent(self._flow(value)), "</blockquote>"]
        if kind == "table":
            return self._table(value)
        return self._list(value)

    def _flow(self, lines: list[str]) -> list[str]:
        """Inhalt eines Zitats oder Listenpunkts."""
        blocks = self._blocks(lines)
        several = sum(kind == "text" for kind, _ in blocks) > 1
        out = []
        for kind, value in blocks:
            out += _wrap(f"<p>{self._inline(value)}</p>") if several and kind == "text" else self._block(kind, value)
        return out

    def _blocks(self, lines: list[str]) -> list[tuple]:
        """(Art, Inhalt) je Block."""
        blocks, i = [], 0
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                i += 1
            elif m := _FENCE.match(line):
                end = next((j for j in range(i + 1, len(lines)) if lines[j].strip().startswith(m[1])
                            and not lines[j].strip().strip(m[1][0])), len(lines))
                blocks.append(("code", lines[i + 1:end]))
                i = end + 1
            elif m := _HEADING.match(line):
                blocks.append(("heading", (len(m[1]), m[2])))
                i += 1
            elif _RULE.match(line):
                blocks.append(("rule", None))
                i += 1
            elif line.lstrip().startswith(">"):
                end = i
                while end < len(lines) and lines[end].lstrip().startswith(">"):
                    end += 1
                blocks.append(("quote", [re.sub(r"^\s*> ?", "", x) for x in lines[i:end]]))
                i = end
            elif self._table_at(lines, i):
                end = i + 2
                while end < len(lines) and "|" in lines[end]:
                    end += 1
                blocks.append(("table", lines[i:end]))
                i = end
            elif self._item(line):
                items, i = self._items(lines, i)
                blocks.append(("list", items))
            else:
                end = i + 1
                while end < len(lines) and lines[end].strip() and not self._interrupts(lines, end):
                    if re.fullmatch(r" {0,3}(=+|-+) *", lines[end]):
                        break
                    end += 1
                text = "\n".join(x.lstrip() for x in lines[i:end])
                if end < len(lines) and (m := re.fullmatch(r" {0,3}(=+|-{2,}) *", lines[end])):
                    blocks.append(("heading", (1 if m[1][0] == "=" else 2, " ".join(text.split()))))
                    end += 1
                else:
                    blocks.append(("text", text))
                i = end
        return blocks

    def _interrupts(self, lines: list[str], i: int) -> bool:
        """Beginnt hier auch ohne Leerzeile davor ein neuer Block?"""
        line = lines[i]
        item = self._item(line)
        return bool(_FENCE.match(line) or _HEADING.match(line) or line.lstrip().startswith(">")
                    or _RULE.match(line) and not re.fullmatch(r" *-+ *", line)
                    or item and (item[2] or item[3] == "1") or self._table_at(lines, i))

    @staticmethod
    def _table_at(lines: list[str], i: int) -> bool:
        return "|" in lines[i] and i + 1 < len(lines) and "|" in lines[i + 1] and bool(_TABLE_LINE.match(lines[i + 1]))

    @staticmethod
    def _item(line: str):
        """Beginn eines Listenpunkts; „1. Mose 3,15 …“ ist keiner."""
        m = _ITEM.match(line)
        if m and m[3] and (name := re.match(r"[A-ZÄÖÜ][a-zäöüß]+", line[m.end():])) and re.match(
                r"\.?\s*\d", line[m.end() + name.end():]):
            try:
                stelle.book(m[3] + name[0])
                return None
            except bible.RefError:
                pass
        return m

    def _items(self, lines: list[str], i: int) -> tuple[list, int]:
        """Die Punkte einer Liste als (Nummer oder "", Zeilen) und die Zeile dahinter."""
        first = self._item(lines[i])
        base, numbered = len(first[1]), bool(first[3])
        items = []
        while i < len(lines):
            m = self._item(lines[i])
            if not m or len(m[1]) > base + 1 or bool(m[3]) != numbered or _RULE.match(lines[i]):
                break
            indent = m.end() if m.end() < len(lines[i]) else len(m[1]) + 2
            body = [lines[i][m.end():]]
            i += 1
            while i < len(lines):
                line = lines[i]
                depth = len(line) - len(line.lstrip())
                if not line.strip():
                    # nach einer Leerzeile gehört nur Eingerücktes noch zum Punkt
                    after = next((x for x in lines[i:] if x.strip()), "")
                    if len(after) - len(after.lstrip()) < min(indent, base + 2):
                        break
                elif depth <= base + 1 and (self._item(line) or self._interrupts(lines, i) or not lines[i - 1].strip()):
                    break
                body.append(line[min(depth, indent):])
                i += 1
            items.append((m[3] or "", body))
            following = next((j for j in range(i, len(lines)) if lines[j].strip()), len(lines))
            if following < len(lines) and self._item(lines[following]) and len(self._item(lines[following])[1]) >= base:
                i = following
        return items, i

    def _list(self, items: list) -> list[str]:
        numbers = items[0][0]
        terms = [] if numbers else [re.match(r"\*\*(?=\S)((?:(?!\*\*).)+?)(?:(:)\*\*|\*\*(:))[ \n]*", "\n".join(body))
                                    for _, body in items]
        kind = ' type="number"' if numbers else ""
        if numbers and int(numbers) != 1:
            kind += f' start="{int(numbers)}"'
        if terms and all(terms):                # „**Begriff:** Erklärung“
            kind = ' type="terms"'
        out = [f"<list{kind}>"]
        for i, (_, body) in enumerate(items):
            before = ""
            if terms and all(terms):
                before = f"<term>{self._inline(terms[i][1])}:</term>"
                body = "\n".join(body)[terms[i].end():].split("\n")
            content = self._flow(body)
            if len(content) == 1 and len(before + content[0]) < WIDTH - 15 or not content:
                out.append(f"  <item>{before}{''.join(content)}</item>")
            else:
                out += ["  <item>", *([f"    {before}"] if before else []), *_indent(content, 4), "  </item>"]
        return [*out, "</list>"]

    def _table(self, lines: list[str]) -> list[str]:
        def cells(line):
            line = line.strip().removeprefix("|")
            return _split_cells(line[:-1] if line.endswith("|") and not line.endswith("\\|") else line)
        head, align, *rows = map(cells, lines)
        count = len(head)
        rows = [(row + [""] * count)[:count] for row in rows]
        longest = [max(len(re.sub(r"[*`]", "", row[c])) for row in [head, *rows]) for c in range(count)]
        wide = {c for c in range(count) if longest[c] > 28}
        if not wide and sum(longest) > 70:
            wide = {longest.index(max(longest))}
        side = [{(True, True): "c", (False, True): "r"}.get((x.startswith(":"), x.endswith(":")), "l") for x in align]
        cols = " ".join("X" if c in wide else (side + ["l"] * count)[c] for c in range(count))
        out = [f'<table cols="{cols}">']
        for number, row in enumerate([head, *rows]):
            if number == 0 and not any(row):
                continue
            out.append('  <row heading="yes">' if number == 0 else "  <row>")
            for cell in row:
                content = self._inline(cell)
                if number == 0:
                    content = re.sub(r"\A<strong>((?:(?!</?strong>).)*)</strong>\Z", r"\1", content)
                if len(content) < WIDTH - 17:
                    out.append(f"    <cell>{content}</cell>")
                else:
                    out += ["    <cell>", *_wrap(content, 6), "    </cell>"]
            out.append("  </row>")
        return [*out, "</table>"]

    # ------------------------------------------------------------- im Text

    def _inline(self, text: str) -> str:
        """Auszeichnungen im Text; weil jeder Inhalt für sich umgewandelt wird, ist das Ergebnis immer wohlgeformt."""
        out, plain, i = [], "", 0

        def flush():
            nonlocal plain
            out.append(self._plain(plain))
            plain = ""

        while i < len(text):
            found = self._markup(text, i)
            if found is None:
                plain += text[i]
                i += 1
            elif isinstance(found[0], tuple):   # nur ein Zeichen ohne Sonderbedeutung
                plain += found[0][0]
                i = found[1]
            else:
                flush()
                out.append(found[0])
                i = found[1]
        flush()
        return "".join(out)

    def _markup(self, text: str, i: int):
        """(XML, Ende) der Auszeichnung, die bei I beginnt, oder None."""
        c = text[i]
        if c == "\\" and text[i + 1:i + 2] and text[i + 1] in r"\`*_{}[]()#+-.!|<>~$&":
            return (text[i + 1],), i + 2
        if c == "\\" and text[i + 1:i + 2] == "\n" or c == " " and (m := re.compile(r" {2,}\n").match(text, i)):
            end = i + 2 if c == "\\" else m.end()
            return ("<br/>\n", end) if text[end:].strip() else ((" ",), end)
        if c == "`" and (m := re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S).match(text, i)):
            code = " ".join(m[2].split())
            # in <code> gibt es keine griechischen und hebräischen Zeichen
            return (self._plain(code) if _WORDS.search(code) else f"<code>{_escape(code)}</code>"), m.end()
        if c == "<" and (m := re.compile(r"<br\s*/?>\s*", re.I).match(text, i)):
            return ("<br/>\n" if text[m.end():].strip() else (" ",)), m.end()
        if c == "<" and (m := re.compile(r"<(https?://[^\s<>]+)>").match(text, i)):
            return f'<link href="{_attribute(m[1])}"/>', m.end()
        if c == "h" and (m := re.compile(r"https?://[^\s<>»“”\"]*[^\s<>»“”\".,;:!?)\]*]").match(text, i)) and not text[i - 1:i].isalnum():
            return f'<link href="{_attribute(m[0])}"/>', m.end()
        if c == "[":
            if (m := re.compile(r"\[\^([^\]\s]+)\]").match(text, i)) and m[1] in self.notes:
                note = self.notes[m[1]]
                return f"<fn>{self._inline(note)}</fn>", m.end()
            if m := re.compile(r"\[((?:[^\[\]]|\[[^\[\]]*\])+)\]\((\S+?)(?:\s+\"[^\"]*\")?\)").match(text, i):
                label = "" if m[1] == m[2] else re.sub(r"</?(?:link|fn)\b[^>]*>", "", self._inline(m[1]))
                tag = f'<link href="{_attribute(m[2])}"'
                return (f"{tag}>{label}</link>" if label else f"{tag}/>"), m.end()
        if c in "*_":
            word = r"(?<!\w)" if c == "_" else ""
            after = r"(?!\w)" if c == "_" else ""
            s = re.escape(c)
            for pattern, before, behind in (
                    (rf"{word}{s}{{3}}(?=\S)((?:(?!{s}{{3}}).)+)(?<=\S){s}{{3}}(?!{s}){after}", "<strong><em>", "</em></strong>"),
                    (rf"{word}{s}{s}(?=\S)((?:(?!{s}{s}(?!{s})).)+(?:{s}(?={s}{s}))?)(?<=\S){s}{s}{after}", "<strong>", "</strong>"),
                    (rf"{word}{s}(?![\s{s}])((?:{s}{s}(?:(?!{s}{s}).)+{s}{s}|[^{s}])+?)(?<=\S){s}(?!{s}){after}", "<em>", "</em>")):
                if m := re.compile(pattern, re.S).match(text, i):
                    return before + self._inline(m[1]) + behind, m.end()
            if m := re.compile(rf"{s}+").match(text, i):
                return (m[0],), m.end()         # * allein ist nur ein Zeichen
        if c == "~" and (m := re.compile(r"~~(?=\S)(.+?)(?<=\S)~~", re.S).match(text, i)):
            return self._inline(m[1]), m.end()
        if c in _QUOTES and (end := _quote_end(text, i)):
            return f"<quote>{self._inline(text[i + 1:end].strip())}</quote>", end + 1
        return None

    def _plain(self, text: str) -> str:
        """Text ohne Auszeichnungen: Bibelstellen, Griechisch und Hebräisch."""
        out, i = [], 0
        while self.options.bible:
            found = [m for p in (_REF, _PSALM, *([_BARE] if self.book else [])) if (m := p.search(text, i))]
            if not found:
                break
            m = min(found, key=lambda x: x.start())
            own = "book" in m.re.groupindex
            book = m["book"] if own else self.book
            element = self._bible(book, m["place"], full=own)
            out.append(self._words(text[i:m.start()]))
            if element is None:                 # kein Bibelbuch: „NA 28,5“
                out.append(self._words(text[m.start():m.start() + 1]))
                i = m.start() + 1
                continue
            out.append(element)
            i = m.end()
            while own and (more := _NEXT.match(text, i)):       # „Offb 6,11 und 9,4“
                out += [more["between"], self._bible(book, more["place"], full=False) or more["place"]]
                i = more.end()
        out.append(self._words(text[i:]))
        return "".join(out)

    def _bible(self, book: str, place: str, full: bool) -> str | None:
        if book == "NA":                        # Nestle-Aland, nicht Nahum
            return None
        try:
            return stelle.element(f"{book} {place}", "full" if full else "chvs", self.options.bible_index)
        except bible.RefError:
            return None

    def _words(self, text: str) -> str:
        index = "" if self.options.words_index else ' index="no"'
        out, i = [], 0
        for m in _WORDS.finditer(text):
            out += [_escape(text[i:m.start()]), f"<{m.lastgroup}{index}>{m[0]}</{m.lastgroup}>"]
            i = m.end()
        return "".join([*out, _escape(text[i:])])


def _quote_end(text: str, i: int) -> int:
    """Stelle des Anführungszeichens, das zu dem bei I gehört; 0, wenn es keines gibt."""
    opening, closing = text[i], _QUOTES[text[i]]
    if text[i + 1:i + 2].isspace() and opening != "«" or not text[i + 1:i + 2]:
        return 0
    if opening in '"»' and re.match(r"[\w.,;:!?)]", text[i - 1:i] if i else ""):
        return 0                                # schließt etwas oder heißt Zoll
    depth, j = 0, i + 1
    while j < len(text):
        c = text[j]
        if c == "`" and (end := text.find("`", j + 1)) > 0:
            j = end
        elif c in closing:
            if depth == 0:
                return j if j > i + 1 else 0
            depth -= 1
        elif c == opening:
            depth += 1
        j += 1
    return 0


def _split_cells(line: str) -> list[str]:
    """An | teilen, außer in `Code` und nach einem Backslash."""
    cells, code, i = [""], False, 0
    while i < len(line):
        if line.startswith("\\|", i):
            cells[-1] += "|"
            i += 2
            continue
        if line[i] == "`":
            code = not code and "`" in line[i + 1:]
        if line[i] == "|" and not code:
            cells.append("")
        else:
            cells[-1] += line[i]
        i += 1
    return [cell.strip() for cell in cells]


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _attribute(text: str) -> str:
    return _escape(text).replace('"', "&quot;")


def _indent(lines: list[str], width: int = 2) -> list[str]:
    """Einrücken, wörtlichen Text ausgenommen."""
    out, raw = [], False
    for line in lines:
        out.append(line if raw or not line else " " * width + line)
        raw = "<![CDATA[" in line or raw and "]]>" not in line
    return out


def _wrap(xml: str, indent: int = 0) -> list[str]:
    """Umbrechen, aber nicht mitten in einem Tag."""
    xml = re.sub(r"<[^>]*>", lambda m: m[0].replace(" ", "\0"), xml)
    lines = []
    for part in re.split(r"(?<=<br/>)\n", xml):
        lines += textwrap.wrap(" ".join(part.split()).replace("\u00a0", "\1"), WIDTH - indent, break_long_words=False,
                               break_on_hyphens=False)
    return [" " * indent + line.replace("\0", " ").replace("\1", "\u00a0") for line in lines]
