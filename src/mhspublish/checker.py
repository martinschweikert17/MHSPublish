"""Prüfungen vor dem Erzeugen von LaTeX. Alle Fehler werden gesammelt gemeldet."""

import difflib
import re
from pathlib import Path

from mhspublish import bible, build, spec
from mhspublish.config import Config

_WS = " \t\r\n"
_BLANK_LINE = re.compile(r"\n[ \t\r]*\n")
_HEBREW = re.compile(r"[֐-׿יִ-ﭏ]")
_GREEK = re.compile(r"[Ͱ-Ͽἀ-῿]")
_ID = re.compile(r"[A-Za-z0-9_.:-]+\Z")
_RENAMED = {"q": " Anführungszeichen heißen jetzt <quote>, ein eingerücktes Zitat <blockquote>.",
            "tr": " Eine Tabellenzeile heißt jetzt <row>, eine Kopfzeile <row heading=\"yes\">.",
            "td": " Eine Tabellenzelle heißt jetzt <cell>.",
            "th": " Überschriften stehen jetzt als <cell> in einer Kopfzeile <row heading=\"yes\">.",
            "heading": " Ein Abschnitt heißt jetzt <textunit title=\"…\">, geschlossen mit </textunit>.",
            "versions": " Es heißt jetzt <printversions>, mit title=\"…\" samt Überschrift."}
_MAX_QUOTES = 4     # wie \usepackage[maxlevel=4]{csquotes}


def check(root, filename: str, config: Config | None = None) -> list[str]:
    c = _Checker(root, filename, config or Config())
    if root.tag != "document":
        hint = " Ist das ein Teil für <include>? Dann bitte das Hauptdokument angeben." if root.tag in (
            "textunit", "block") else ""
        return [f"{filename}:{root.sourceline}: Das äußerste Element muss <document> sein, nicht <{root.tag}>.{hint}"]
    c.structure(root)
    if not c.messages:              # die inhaltlichen Prüfungen setzen gültige Struktur voraus
        # pdf und epub nur dann getrennt prüfen, wenn das Dokument sie unterscheidet
        split = any(spec.only_tokens(el)[1] for el in root.iter())
        for lang in spec.doc_langs(root):
            for target in spec.TARGETS if split else spec.TARGETS[:1]:
                c.variant(lang, target)
        c.literature()
        c.parts()
    return c.messages


def warnings(root, filename: str) -> list[str]:
    """Was auffällt, aber nichts verhindert: leere Angaben in <meta>."""
    out = []
    for el in root.iterfind("meta/*"):
        if el.tag in spec.META and spec.is_empty(el):
            attrs = "".join(f' {name}="{value}"' for name, value in el.attrib.items())
            out.append(f"{filename}:{el.sourceline}: Warnung: <{el.tag}{attrs}> ist leer.")
    return out


class _Checker:
    def __init__(self, root, filename, config):
        self.root, self.filename, self.config, self.messages = root, filename, config, []

    def error(self, el, text):
        msg = f"{spec.source(el, self.filename)}:{el.sourceline}: {text}"
        if msg not in self.messages:
            self.messages.append(msg)

    # ------------------------------------------------ Elemente und Attribute

    def structure(self, el):
        rule = spec.ELEMENTS[el.tag]
        for name, value in el.attrib.items():
            if name == "only" and el.tag != "document":
                self._words(el, name, value, spec.TARGETS)
            elif name == "lang" and el.tag != "document":
                self._words(el, name, value, spec.LANGS)
            elif name not in rule.attrs:
                hint = _similar(name, [*rule.attrs, "only", "lang"])
                self.error(el, f"<{el.tag}> kennt kein Attribut „{name}“.{hint}")
            elif rule.attrs[name] and value not in rule.attrs[name]:
                hint = ""
                if el.tag == "bible" and name == "show" and value in ("chapter", "verse"):
                    hint = f" Statt show=\"{value}\" heißt es jetzt show=\"{'chvs' if value == 'chapter' else 'vs'}\"."
                self.error(el, f"<{el.tag} {name}=\"{value}\">: erlaubt ist {', '.join(rule.attrs[name])}.{hint}")
        for name in rule.required:
            if not el.get(name):
                self.error(el, f"<{el.tag}> braucht das Attribut „{name}“.")
        if el.tag == "preamble" and (el.get("only") or el.get("lang")):
            self.error(el, "„only“ und „lang“ sind bei <preamble> nicht möglich.")
        self._special(el)

        texts = [el.text] + [child.tail for child in el]
        if not rule.text and any((t or "").strip(_WS) for t in texts):
            self.error(el, f"In <{el.tag}> darf kein Text direkt stehen.")
        if not rule.raw:
            self._characters(el, texts)
            if el.tag in spec.INLINE - {"fn", "span"} | {"title", "term", "p", "minihead", "caption", "define"} | set(spec.META):
                if any(_BLANK_LINE.search((t or "").strip(_WS)) for t in texts) and rule.text:
                    self.error(el, f"Leerzeile innerhalb von <{el.tag}>: Das Element darf "
                                   "nicht über mehrere Absätze gehen.")
        elif el.tag != "math":
            self._characters(el, texts)

        for child in el:
            if not isinstance(child.tag, str):
                self.error(el, "Unbekannte Entität.")
            elif child.tag not in spec.ELEMENTS:
                hint = _RENAMED.get(child.tag) or _similar(child.tag, spec.ELEMENTS)
                self.error(child, f"Unbekanntes Element <{child.tag}>.{hint}")
            elif child.tag not in rule.children:
                if rule.raw:
                    self.error(child, f"In <{el.tag}> sind keine Elemente möglich. "
                                      "Inhalt mit < oder & in <![CDATA[ ... ]]> einschließen.")
                else:
                    hint = (" <block> gibt es nur noch als äußerstes Element einer Datei für <include>; „lang“ und "
                            "„only“ bitte bei den einzelnen Elementen angeben.") if child.tag == "block" else ""
                    self.error(child, f"<{child.tag}> ist in <{el.tag}> nicht erlaubt.{hint}")
            else:
                self.structure(child)

    def _words(self, el, name, value, allowed):
        words = value.split()
        if words and all(w in allowed for w in words):
            return
        hint = ""
        if name == "only" and any(w in spec.LANGS for w in words):
            hint = " Für Sprachen gibt es das Attribut „lang“."
        elif name == "lang" and any(w in spec.TARGETS for w in words):
            hint = " Für die Ausgabeart gibt es das Attribut „only“."
        self.error(el, f"{name}=\"{value}\": erlaubt sind {', '.join(allowed)}.{hint}")

    def _special(self, el):
        if el.tag == "document":
            if el.get("type") and el.get("type") not in spec.DOC_TYPES:
                self.error(el, f"type=\"{el.get('type')}\" ist unbekannt; möglich sind book, report, article.")
            top = el.get("top")
            allowed = [x for x in spec.LEVELS
                       if not (x == "chapter" and spec.doc_class(el) == "scrartcl")]
            if top is not None and top not in allowed:
                self.error(el, f"top=\"{top}\" ist hier nicht möglich; erlaubt ist {', '.join(allowed)}.")
            for tag in ("meta", "preamble", "front", "back"):
                found = el.findall(tag)
                if len(found) > 1:
                    self.error(found[1], f"<{tag}> darf nur einmal vorkommen.")
        if "id" in el.attrib and not _ID.match(el.get("id")):
            self.error(el, f"id=\"{el.get('id')}\": erlaubt sind nur A-Z, a-z, 0-9 und _ . : -")
        if el.tag == "list" and el.get("start") and not el.get("start").isdigit():
            self.error(el, "start muss eine Zahl sein.")
        if el.tag == "list" and el.get("type", "bullet") in ("bullet", "plain", "terms"):
            for name in ("start", "continue"):
                if name in el.attrib:
                    self.error(el, f"„{name}“ ist nur bei nummerierten Listen sinnvoll.")
        if el.tag == "list" and "bold" in el.attrib and el.get("type") != "terms":
            self.error(el, "„bold“ ist nur in <list type=\"terms\"> möglich.")
        if el.tag == "item":
            terms = el.getparent().get("type") == "terms"
            found = el.findall("term")
            if terms and not el.get("term") and not found:
                self.error(el, "In einer Liste vom Typ terms braucht <item> einen Begriff, im Attribut „term“ oder als "
                               "<term>…</term>.")
            if not terms and (el.get("term") or found):
                self.error(el, "„term“ ist nur in <list type=\"terms\"> möglich.")
            if found and "term" in el.attrib:
                self.error(el, "Der Begriff steht entweder im Attribut „term“ oder in <term>, nicht in beiden.")
            if found and ((el.text or "").strip(_WS) or [c.tag for c in el[:len(found)]] != ["term"] * len(found)
                          or any((t.tail or "").strip(_WS) for t in found[:-1])):
                self.error(found[0], "<term> steht am Anfang von <item>, vor der Erklärung.")
        if el.tag == "quote" and sum(1 for a in el.iterancestors("quote", "verse")) >= _MAX_QUOTES:
            self.error(el, f"<quote> ist tiefer als {_MAX_QUOTES}-fach verschachtelt.")

        if el.tag == "textunit" and "short" in el.attrib and "title" not in el.attrib:
            self.error(el, "„short“ gehört zum Attribut „title“; mit <title> heißt es <title short=\"…\">.")

        if el.tag in ("cell", "column"):
            if el.get("lang") or el.get("only"):
                self.error(el, "„lang“ und „only“ sind bei <column> nicht möglich; Überschriften in mehreren "
                               "Sprachen stehen in einer Kopfzeile <row heading=\"yes\">." if el.tag == "column" else
                               "„lang“ und „only“ sind bei <cell> nicht möglich. Entweder die ganze "
                               "Zeile <row> beschränken oder den Inhalt in <span> einschließen.")
            if el.get("span") and not re.match(r"[1-9]\d*\Z", el.get("span")):
                self.error(el, "span muss eine Zahl sein.")
        if el.tag == "table":
            self._table(el)
        if el.tag == "figure":
            self._figure(el)
        if el.tag == "pdfpages":
            self._pdfpages(el)
        if el.tag in ("table", "figure") and el.get("id") and el.find("caption") is None:
            self.error(el, f"<{el.tag}> mit id braucht eine <caption>, sonst gibt es keine Nummer zum Verweisen.")
        if el.tag in ("define", "use") and not re.match(r"[A-Za-z]+\Z", el.get("name") or "x"):
            self.error(el, f"name=\"{el.get('name')}\": erlaubt sind nur die Buchstaben A-Z und a-z.")
        if el.tag in ("index", "printindex") and not re.match(r"[a-z]+\Z", el.get("name", "general")):
            self.error(el, f"name=\"{el.get('name')}\": erlaubt sind nur die Buchstaben a-z.")
        if el.tag == "printversions" and el.get("title") and "textunit" not in spec.ELEMENTS[el.getparent().tag].children:
            self.error(el, f"title ist in <{el.getparent().tag}> nicht möglich: Hier darf keine Überschrift stehen.")
        if el.tag == "index" and not "".join(el.itertext()).strip() and not any(
                child.tag in ("yhwh", "use", "version", *spec.SYMBOLS, *spec.PHRASE_TAGS) for child in el.iterdescendants()):
            self.error(el, "<index> ist leer.")
        if el.tag == "cite":
            if el.get("note") == "yes" and (any(True for _ in el.iterancestors("fn", "caption", "index"))
                                              or any(spec.is_head(r) for r in el.iterancestors("row"))):
                self.error(el, "note=\"yes\" ist hier nicht möglich (Fußnote in einer Fußnote, "
                               "Bildunterschrift oder Kopfzeile).")
            if el.get("at") and len(el.get("key", "").split()) > 1:
                self.error(el, "„at“ ist nur bei einem einzelnen Werk möglich.")
        if el.tag in bible.ELEMENTS:
            self._bible(el)

    def _bible(self, el):
        if el.tag in ("bible", "verse") and el.get("ref"):
            try:
                books = {p.book for p in bible.parse_ref(el.get("ref"))}
            except bible.RefError as err:
                self.error(el, f"ref=\"{el.get('ref')}\": {err}.")
            else:
                first = bible.parse_ref(el.get("ref"))[0].where
                if el.get("show") == "vs" and (not bible.has_verses(first) or ")-(" in first):
                    self.error(el, 'show="vs" passt nur zu Versen innerhalb eines Kapitels; '
                                   'für Kapitel und Vers show="chvs".')
                known = bible.known_books()
                for book in sorted(books - known) if known else ():
                    self.error(el, f"Unbekanntes Bibelbuch „{book}“.{_similar(book, known)}")
        key = el.get("key") if el.tag == "version" else el.get("bible") if el.tag == "verse" else None
        known = bible.known_versions()
        if key and known and key not in known:
            self.error(el, f"Unbekannte Bibelübersetzung „{key}“.{_similar(key, known)}")
        if el.tag in ("hebrew", "greek"):
            text = el.text or ""
            cj = (el.get("cj") or "").strip() if el.tag == "hebrew" else ""
            if not text.strip() and cj:
                try:
                    bible.from_cjhebrew(cj)
                except ValueError as err:
                    self.error(el, f"cj=\"{cj}\": {err}.")
            elif not text.strip():
                self.error(el, f"<{el.tag}> ist leer." + (
                    " Statt der hebräischen Zeichen genügt auch cj=\"…\"." if el.tag == "hebrew" else ""))
            if el.get("show") in ("both", "translit") and not el.get("translit"):
                self.error(el, f"show=\"{el.get('show')}\" braucht das Attribut „translit“.")
            if el.tag == "hebrew" and text.strip() and not cj:
                try:
                    bible.to_cjhebrew(text)
                except ValueError as err:
                    self.error(el, f"<hebrew>{text.strip()}</hebrew>: {err}. "
                                   "Die cjhebrew-Form lässt sich mit cj=\"…\" selbst angeben.")
            if el.tag == "greek" and re.search(r"[A-Za-z]", text):
                self.error(el, f"Lateinische Buchstaben in <greek>{text.strip()}</greek> "
                               "würden als griechische gedruckt.")
            if el.get("index", "yes") not in ("yes", "no"):
                self._index_word(el, el.get("index"))
        if el.tag == "hebrew" and re.search(r"[{}\\%#$&^_~]", el.get("cj") or ""):
            self.error(el, "cj enthält Zeichen, die in cjhebrew nicht vorkommen.")
        if el.tag == "yhwh" and el.get("article") == "yes" and el.get("case") != "dat":
            self.error(el, "„article“ gibt es nur bei case=\"dat\".")

    def _table(self, el):
        rows = spec.rows(el)
        if not rows:
            if el.find("tr") is None:       # alte <tr> meldet schon der Hinweis auf <row>
                self.error(el, "Die Tabelle hat keine Zeilen.")
            return
        for col in (el.get("cols") or "").split():
            if not spec.COLUMN.match(col):
                self.error(el, f"cols: „{col}“ ist keine Spaltenart. Möglich sind l, c, r (so breit wie der "
                               "Inhalt), X, C, R, J (mit Umbruch) und feste Breiten wie 3cm, "
                               "getrennt durch Leerzeichen.")
                return
        own = el.findall("column")
        if own and el.get("cols"):
            self.error(el, "Die Spalten stehen entweder in cols oder in <column>, nicht in beidem.")
            return
        for column in own:
            width = column.get("width") or "fill"
            if width not in ("fill", "content") and not spec.SIZE.match(width):
                self.error(column, f"width=\"{width}\": möglich sind content (so breit wie der Inhalt), fill (teilt "
                                   "sich den übrigen Platz) oder ein Maß wie 3cm oder 30%.")
            if width == "content" and column.get("justify") == "full":
                self.error(column, "Blocksatz (justify=\"full\") braucht eine Spalte mit Umbruch, nicht width=\"content\".")
        cols = spec.columns(el, "left")
        self._table_options(el, cols)
        expected = len(cols)
        for row in rows:
            if not len(row):
                self.error(row, "Die Tabellenzeile ist leer.")
            elif spec.row_width(row) != expected:
                self.error(row, f"Die Tabellenzeile hat {spec.row_width(row)} Spalten, erwartet sind {expected}.")
            if spec.is_head(row):
                self._head(row)
            position = 0
            for cell in row:
                # Spalten ohne feste Breite können nicht umbrechen
                if position < len(cols) and cols[position].width == "content" and (
                        any(c.tag in spec.BLOCKS | {"br"} - {"figure"} for c in cell.iter() if c is not cell)
                        or any(_BLANK_LINE.search((t or "").strip(_WS)) for t in [cell.text, *(c.tail for c in cell)])):
                    self.error(cell, "Absätze, Listen und <br/> sind in einer Spalte, die so breit wie der "
                                     "Inhalt ist (l, c, r), nicht möglich; bitte X oder eine feste Breite verwenden.")
                position += spec.span(cell)

    def _head(self, row):
        """Kopfzeilen wiederholen sich auf jeder Seite: nur kurzer Text, keine Fußnoten."""
        for cell in row:
            inner = [c for c in cell.iter() if c is not cell]
            if any(c.tag in ("fn", "index") or c.tag in spec.BLOCKS | {"br"} for c in inner) or any(
                    _BLANK_LINE.search((t or "").strip(_WS)) for t in [cell.text, *(c.tail for c in cell)]):
                self.error(cell, "In einer Kopfzeile sind Fußnoten, Registereinträge, Absätze und "
                                 "Zeilenumbrüche nicht möglich.")

    def _table_options(self, el, cols):
        width, spacing = el.get("width"), el.get("spacing")
        if width and not spec.SIZE.match(width):
            self.error(el, f"width=\"{width}\": erlaubt sind Maße wie 12cm oder 80%.")
        elif width and all(c.width != "fill" for c in cols):
            self.error(el, "„width“ braucht eine Spalte mit Umbruch ohne feste Breite (X, C, R, J), die den Platz füllt.")
        if spacing and not spec.FACTOR.match(spacing):
            self.error(el, f"spacing=\"{spacing}\": erlaubt ist ein Faktor wie 1.5.")
        if el.get("float") == "yes":
            if el.get("split") == "yes":
                self.error(el, "Eine Tabelle kann nicht zugleich gleiten (float) und über mehrere Seiten gehen (split).")
            if spec.has_notes(el):
                self.error(el, "Eine Tabelle mit Fußnoten kann nicht gleiten; bitte float=\"yes\" weglassen.")

    def _figure(self, el):
        src = el.get("src") or ""
        if el.getparent().tag == "cell" and el.find("caption") is not None:
            self.error(el, "In einer Tabelle ist <figure> nur ohne <caption> möglich.")
        for name in ("width", "height"):
            if el.get(name) and not spec.SIZE.match(el.get(name)) or (el.get(name) or "").endswith("%") and name == "height":
                self.error(el, f"{name}=\"{el.get(name)}\": erlaubt sind Maße wie 5cm" + (" oder 80%." if name == "width" else "."))
        if re.search(r"[%#{}\\~$&^]", src):
            self.error(el, f"Der Bildname „{src}“ enthält Zeichen, die LaTeX nicht verträgt.")
        elif src and not (self.config.directory / src).is_file():
            self.error(el, f"Bild nicht gefunden: {src}")
        elif src and not src.lower().endswith((".pdf", ".png", ".jpg", ".jpeg")):
            self.error(el, f"Bildformat wird von pdfLaTeX nicht unterstützt: {src} (möglich: pdf, png, jpg)")

    def _pdfpages(self, el):
        src, pages = el.get("src") or "", el.get("pages")
        if re.search(r"[%#{}\\~$&^]", src):
            self.error(el, f"Der Dateiname „{src}“ enthält Zeichen, die LaTeX nicht verträgt.")
        elif src and not src.lower().endswith(".pdf"):
            self.error(el, f"<pdfpages> bindet nur PDF-Dateien ein, nicht {src}; für Bilder gibt es <figure>.")
        elif src and not (self.config.directory / src).is_file():
            self.error(el, f"PDF nicht gefunden: {src}")
        if pages is not None and not spec.PAGES.match(pages):
            self.error(el, f"pages=\"{pages}\": erlaubt sind Seiten und Bereiche wie 1-3,5. Ohne „pages“ erscheinen alle.")

    def parts(self):
        names, document = {}, build.base_name(Path(self.filename))
        for el in self.root.iter("include"):
            if el.get("part") == "yes" and not spec.is_part(el):
                self.error(el, "part=\"yes\" ist hier nicht möglich: nicht in einem anderen Teil, nicht in einem Element "
                               "mit „lang“ oder „only“ und nur direkt in einer Überschrift, <front>, <back> oder <document>.")
            if spec.is_part(el):
                name = build.part_name(document, Path(el.get("src")))
                if name in names:
                    self.error(el, f"{el.get('src')} und {names[name]} ergäben dieselbe .tex-Datei. "
                                   "Jeder Teil braucht einen eigenen Namen.")
                names[name] = el.get("src")

    def _index_word(self, el, word):
        """index="…" bei <hebrew> und <greek>: das Wort, das statt des Textes ins Register kommt."""
        name, letters = ("hebräischen", _HEBREW) if el.tag == "hebrew" else ("griechischen", _GREEK)
        if not letters.search(word) or re.search(r'[A-Za-z!"@|]', word):
            self.error(el, f"index=\"{word}\": erlaubt ist no oder ein Wort in {name} Buchstaben. "
                           "Für Unterbegriffe und anderes gibt es <index>.")
        elif el.tag == "hebrew":
            try:
                bible.to_cjhebrew(word)
            except ValueError as err:
                self.error(el, f"index=\"{word}\": {err}.")

    def literature(self):
        wanted = [(el, key) for el in self.root.iter("cite", "bibliography")
                  for name in ("key", "keys", "also") for key in (el.get(name) or "").split()]
        if not wanted:
            return
        known = self.config.bib_keys()
        for el, key in wanted:
            if key not in known:
                self.error(el, f"Literaturschlüssel „{key}“ gibt es nicht in "
                               f"{', '.join(self.config.bib_files())}.{_similar(key, known)}")

    def _characters(self, el, texts):
        if el.tag == "title" and "title" in el.getparent().attrib:
            return                      # steht im Attribut und ist dort schon geprüft
        values = [*texts, el.get("short"), el.get("term"), el.get("title"), el.get("at")]
        for value in values:
            for tag, name, pattern in (("hebrew", "Hebräische", _HEBREW), ("greek", "Griechische", _GREEK)):
                m = pattern.search(value or "")
                if not m or el.tag in (tag, "tex", "preamble"):
                    continue
                inline = value in texts and tag in spec.ELEMENTS[el.tag].children
                advice = f"bitte in <{tag}> einschließen." if inline else "sind hier nicht möglich."
                if el.tag == "item" and value == el.get("term"):
                    advice = f"Im Attribut „term“ ist <{tag}> nicht möglich, bitte stattdessen <term>…</term> verwenden."
                if el.tag == "textunit" and value == el.get("title"):
                    advice = f"Im Attribut „title“ ist <{tag}> nicht möglich, bitte stattdessen <title>…</title> verwenden."
                self.error(el, f"{name} Zeichen („{m[0]}“) in <{el.tag}>: {advice}")

    # ---------------------------------- Inhalt, je Sprache und Ausgabeart

    def variant(self, lang, target):
        self.lang, self.target = lang, target
        ids, refs = {}, []
        for el in self._visible(self.root):
            if el.get("id"):
                if el.get("id") in ids:
                    self.error(el, f"id=\"{el.get('id')}\" gibt es schon in Zeile {ids[el.get('id')].sourceline}.")
                ids.setdefault(el.get("id"), el)
            if el.tag == "ref":
                refs.append(el)
            if el.tag == "list" and not any(spec.visible(i, lang, target) for i in el):
                self.error(el, f"Die Liste ist leer ({lang}, {target}).")
            name = spec.phrase_name(el)
            if name and name not in spec.PHRASES[lang] and not any(
                    self._is_visible(d) for d in self.root.findall("meta/define") if d.get("name") == name):
                self.error(el, f"Textbaustein „{name}“ ist nicht definiert (Fassung {lang}); "
                               "es fehlt <define> in <meta>.")
        for el in refs:
            if el.get("to") not in ids:
                hint = _similar(el.get("to"), ids)
                self.error(el, f"Verweisziel „{el.get('to')}“ gibt es nicht (Fassung {lang}, {target}).{hint}")

        titles = [t for t in self.root.findall("meta/title") if self._is_visible(t)]
        if len(titles) != 1:
            self.error(self.root, f"Das Dokument braucht genau einen <title> in <meta> (Fassung {lang}, {target}), "
                                  f"gefunden: {len(titles)}.")
        for item in self.root.iter("item"):
            terms = item.findall("term")
            if terms and self._is_visible(item):
                count = sum(spec.visible(t, lang, target) for t in terms)
                if count != 1:
                    self.error(item, f"<item> braucht genau einen <term> (Fassung {lang}, {target}), gefunden: {count}.")
        self._section(self.root, spec.top_level(self.root) - 1)

    def _is_visible(self, el):
        return all(spec.visible(x, self.lang, self.target) for x in [el, *el.iterancestors()])

    def _visible(self, el):
        if spec.visible(el, self.lang, self.target):
            yield el
            for child in el:
                yield from self._visible(child)

    def _section(self, el, level):
        """Prüft Verschachtelungstiefe, Titel und Text nach Unterüberschriften."""
        state = {"after": None, "reported": False}
        self._walk(el, level, state)

    def _walk(self, el, level, state):
        def content(what):
            if state["after"] is not None and not state["reported"]:
                state["reported"] = True
                after = state["after"]
                title = " ".join((after.get("title") or "".join(after.find("title").itertext())).split())
                self.error(what, "Text nach der Unterüberschrift "
                                 f"„{title}“ (Zeile {state['after'].sourceline}). Der Leser würde ihn dem "
                                 "Unterabschnitt zuordnen. Bitte davor stellen oder eine eigene "
                                 "Überschrift geben.")

        if (el.text or "").strip(_WS):
            content(el)
        for child in el:
            if spec.visible(child, self.lang, self.target):
                if child.tag == "textunit":
                    self._textunit(child, level + 1)
                    if child.find("title") is not None:
                        state["after"] = child
                elif child.tag == "printversions" and child.get("title"):
                    if level + 1 >= len(spec.LEVELS):
                        self._too_deep(child)
                    state["after"] = child
                elif child.tag in ("block", "include", "paragraphs"):
                    self._walk(child, level, state)
                elif child.tag in ("front", "back"):
                    self._section(child, spec.top_level(self.root, child.tag) - 1)
                elif child.tag not in ("meta", "preamble", "title", "pagebreak", "tex", "toc",
                                       "bibliography", "printindex"):
                    content(child)
            if (child.tail or "").strip(_WS):
                content(child)

    def _textunit(self, el, level):
        titles = [t for t in el.findall("title") if spec.visible(t, self.lang, self.target)]
        if len(titles) != 1:
            self.error(el, "<textunit> braucht genau einen Titel, im Attribut „title“ oder als <title> "
                           f"(Fassung {self.lang}, {self.target}), gefunden: {len(titles)}.")
        if level >= len(spec.LEVELS):
            self._too_deep(el)
            return
        self._section(el, level)

    def _too_deep(self, el):
        self.error(el, f"Überschrift zu tief verschachtelt: Unter „{spec.LEVELS[-1]}“ gibt es keine Ebene mehr.")


def _similar(word, known) -> str:
    match = difflib.get_close_matches(word or "", list(known), n=1)
    return f" Meinten Sie „{match[0]}“?" if match else ""
