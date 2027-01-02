"""Hilfe zu einem Element: mhspublish --explain NAME oder NAME@ATTRIBUT (F1 in Emacs).

Erlaubte Werte und Pflichtangaben kommen aus spec, die Einstellungen aus config;
hier stehen nur die Erklärungen. Ein Test prüft, dass jedes Element eine hat.
"""

from mhspublish import config, spec

MANUAL = "anleitung/anleitung_DE.pdf"

# Element -> Beschreibung
ELEMENTS = {
    "document": "Das äußerste Element jedes Dokuments. type wählt die Art (article, report, book), "
                "lang die Hauptsprache.",
    "meta": "Angaben zum Dokument: Titel, Autor, Jahr, Impressum, Widmung, Beschreibung und Schlagwörter "
            "für E-Book und Webseite, Textbausteine mit <define>.",
    "preamble": "Eigenes LaTeX für die Präambel, wörtlich übernommen, etwa \\usepackage{…}. Nur im PDF.",
    "front": "Vorspann eines Buchs: Vorwort und Ähnliches, Seitenzahlen i, ii, iii, Kapitel ohne Nummer.",
    "back": "Anhang eines Buchs: Kapitel ohne Nummer, Verzeichnisse und Register.",
    "textunit": "Abschnitt samt Text und Unterabschnitten, mit dem Titel im Attribut title. Die Ebene (Teil, Kapitel, Abschnitt …) ergibt sich aus der "
               "Verschachtelung; Text darin wird zu Absätzen, Leerzeilen trennen sie.",
    "title": "Titel des Dokuments in <meta>. In <textunit> nur für Titel mit Auszeichnungen (<hebrew>, <fn> …) "
             "oder in mehreren Sprachen, sonst genügt dort das Attribut title.",
    "subtitle": "Untertitel auf der Titelseite.",
    "author": "Autor auf der Titelseite; im E-Book und auf der Webseite auch Autor der Datei.",
    "year": "Jahr für Titelseite und Impressum.",
    "publisher": "Verlag im Impressum (Buch und Bericht).",
    "legal": "Rechtliches im Impressum, z. B. „Alle Rechte vorbehalten.“",
    "contact": "Anschrift im Impressum.",
    "dedication": "Widmung auf einer eigenen Seite.",
    "description": "Kurze Beschreibung für E-Book und Webseite.",
    "keywords": "Schlagwörter für E-Book und Webseite, durch Komma getrennt.",
    "p": "Ein Absatz. Meist unnötig, weil eine Leerzeile genügt; nützlich mit lang oder only. "
         "Leerzeilen sind darin nicht erlaubt, mehrere Absätze fasst <paragraphs> zusammen.",
    "block": "Fasst mehrere Abschnitte in einer Datei für <include> zusammen; nur als äußerstes Element.",
    "paragraphs": "Mehrere Absätze, getrennt durch Leerzeilen, mit eigener Art: Abstand oder Einzug. "
                  "Mit lang auch für eine Einleitung in jeder Sprache.",
    "include": "Bindet eine andere Datei ein (Pfad ab der einbindenden Datei). Sie enthält eine <textunit> "
               "oder einen <block>.",
    "list": "Aufzählung mit <item>-Einträgen.",
    "item": "Ein Eintrag einer <list>.",
    "term": "Der Begriff eines <item> in <list type=\"terms\">, wenn er Auszeichnungen enthält; steht vor der Erklärung. "
            "Reiner Text geht kürzer im Attribut term.",
    "blockquote": "Längeres Zitat, eingerückt.",
    "center": "Zentrierter Text.",
    "right": "Rechtsbündiger Text.",
    "minihead": "Zwischenüberschrift ohne Nummer und ohne Eintrag im Inhaltsverzeichnis.",
    "verbatim": "Text genau wie getippt, in Schreibmaschinenschrift; bei viel Text in <![CDATA[ … ]]>.",
    "rule": "Waagrechte Linie.",
    "pagebreak": "Neue Seite (nur im PDF).",
    "toc": "Inhaltsverzeichnis, mit of auch Tabellen- oder Abbildungsverzeichnis. Ohne <toc/> steht das "
           "Inhaltsverzeichnis nach der Titelei.",
    "table": "Tabelle aus <row> und <cell>; Spalten mit cols oder <column>.",
    "column": "Eigenschaften einer Spalte; die <column>-Elemente stehen am Anfang der <table>.",
    "caption": "Unterschrift einer Tabelle oder eines Bilds; erst damit sind sie nummeriert.",
    "row": "Zeile einer Tabelle.",
    "cell": "Zelle einer Tabelle.",
    "figure": "Bild aus einer Datei, mit <caption> als Abbildung nummeriert.",
    "pdfpages": "Seiten eines PDFs einfügen (nur im PDF).",
    "bibliography": "Literaturverzeichnis; mit keys ein eigenes für bestimmte Werke.",
    "printindex": "Druckt ein Register, z. B. name=\"scripture\" für die Bibelstellen.",
    "quote": "Kurzes Zitat im Text; die Anführungszeichen richten sich nach Sprache und Verschachtelung.",
    "color": "Farbiger Text.",
    "fn": "Fußnote.",
    "ref": "Verweis auf eine Überschrift, Tabelle, Abbildung oder einen <anchor> mit dieser id.",
    "anchor": "Unsichtbare Sprungmarke im Text, Ziel für <ref>.",
    "link": "Link auf eine Webseite; ohne Text wird die Adresse gezeigt.",
    "math": "Formel in LaTeX-Schreibweise.",
    "tex": "Eigenes LaTeX, wörtlich übernommen; im E-Book entfällt es.",
    "br": "Zeilenwechsel ohne neuen Absatz.",
    "hyphen": "Bindestrich, auch dort, wo sonst ein Gedankenstrich entstünde.",
    "thin": "Schmales Leerzeichen, an dem die Zeile nicht umbricht: z.<thin/>B.",
    "born": "Geboren: *",
    "died": "Gestorben: †; das Zeichen direkt zu tippen geht genauso.",
    "married": "Verheiratet: ⚭; das Zeichen direkt zu tippen geht genauso.",
    "divorced": "Geschieden: ⚮; das Zeichen direkt zu tippen geht genauso.",
    "ellipsis": "Auslassungspunkte, im PDF \\ldots{}; das Zeichen … direkt zu tippen geht genauso.",
    "cite": "Verweis auf ein Werk aus der .bib-Datei.",
    "index": "Eintrag ins Register; der Text bleibt im Text unsichtbar.",
    "define": "Legt in <meta> einen Textbaustein fest, den <use> einsetzt.",
    "use": "Setzt einen mit <define> festgelegten Textbaustein ein.",
    "strongno": "Strong-Nummer: „Strong-Nr. H1330“; mit der Nummer darin oder leer.",
    "adloc": "Textbaustein „zur Stelle“ (ad loc.).",
    "heiden": "Textbaustein „Heiden“ (englisch gentiles).",
    "frohbotschaftnominativ": "Textbaustein „gute Nachricht“ (nur deutsch).",
    "frohbotschaftdativ": "Textbaustein „guten Nachricht“ (nur deutsch).",
    "epistle": "Textbaustein „epistle“ (nur englisch).",
    "Epistle": "Textbaustein „Epistle“ (nur englisch).",
    "foreign": "Text in einer anderen Sprache: Silbentrennung und Anführungszeichen dieser Sprache.",
    "bible": "Bibelstelle wie „Mt 5:3“, mit Eintrag ins Register der Bibelstellen.",
    "verse": "Bibelzitat, abgesetzt, mit Stelle und auf Wunsch Übersetzung.",
    "version": "Name einer Bibelübersetzung, z. B. ELB.",
    "printversions": "Tabelle aller Bibelübersetzungen, die im Dokument vorkommen (<version/>, <verse bible>), "
                "nach Kürzel sortiert; je Sprache nur die aus ihrer Fassung. Darf über Seiten gehen.",
    "hebrew": "Hebräischer Text, mit Umschrift.",
    "greek": "Griechischer Text, mit Umschrift.",
    "yhwh": "Der Gottesname, so wie [bible] yhwh es einstellt.",
    "vn": "Versnummer in einem Bibelzitat.",
    "hl": "Hervorhebung in einem Bibelzitat.",
    "translit": "Umschrift, kursiv.",
    "em": "Betont, kursiv.",
    "strong": "Stark betont, fett.",
    "sc": "Kapitälchen.",
    "sup": "Hochgestellt.",
    "sub": "Tiefgestellt.",
    "code": "Kurzer Text in Schreibmaschinenschrift; keine hebräischen oder griechischen Zeichen.",
    "person": "Name einer Person, auch fürs Register.",
    "span": "Fasst Text innerhalb eines Absatzes zusammen, etwa für lang oder only.",
    "num": "Zahl mit Tausenderabstand: 10000 wird 10 000.",
}

# Attribut -> Erklärung; "element.attribut" geht vor "attribut"
ATTRIBUTES = {
    "lang": "nur in dieser Sprache (de, en)",
    "document.lang": "Hauptsprache, Vorgabe de",
    "only": "nur in dieser Ausgabe: pdf, oder epub für E-Book und Webseite",
    "id": "Name, auf den <ref to=\"…\"> verweist",
    "document.type": "article (Artikel), report (Bericht), book (Buch)",
    "document.top": "oberste Ebene, z. B. chapter: Buch ohne Teile",
    "textunit.title": "Titel, reiner Text; mit Auszeichnungen stattdessen <title>…</title> darin",
    "textunit.short": "kürzerer Titel für Inhaltsverzeichnis und Kopfzeile",
    "textunit.numbered": "no: ohne Nummer",
    "textunit.toc": "no: nicht im Inhaltsverzeichnis",
    "title.short": "kürzerer Titel für Inhaltsverzeichnis und Kopfzeile",
    "paragraphs.style": "spaced: Abstand, indented: Einzug; ohne: wie [document] paragraphs",
    "include.src": "die Datei, Pfad ab der einbindenden Datei",
    "include.part": "yes: eigene .tex-Datei auch unterhalb der Kapitelebene, no: keine",
    "list.type": "bullet Punkte, number 1. 2., alpha a) b), roman i) ii), plain ohne Zeichen, "
                 "terms Begriffe mit <item term=\"…\">",
    "list.continue": "yes: zählt die vorige Liste weiter",
    "list.compact": "yes: ohne Abstand zwischen den Einträgen",
    "list.bold": "no: Begriffe bei type=\"terms\" nicht fett",
    "list.start": "Nummer des ersten Eintrags",
    "item.term": "der Begriff bei type=\"terms\", reiner Text; mit Auszeichnungen stattdessen <term>…</term> darin",
    "toc.of": "contents (Vorgabe), figures, tables",
    "table.cols": "Spalten in einem Wort: l links, c Mitte, r rechts, X Blocksatz mit Umbruch, z. B. \"l X\"",
    "table.style": "booktabs waagrechte Linien, lines Gitter, plain ohne Linien; ohne: [tables] style",
    "table.width": "Breite, z. B. 60%",
    "table.justify": "Spalten mit Umbruch: left Flattersatz, full Blocksatz; ohne: [tables] justify",
    "table.valign": "Zellen senkrecht: top (Vorgabe), middle, bottom",
    "table.spacing": "Zeilenabstand als Faktor, z. B. 1.5; ohne: [tables] spacing",
    "table.split": "yes: darf über mehrere Seiten gehen, no: bleibt zusammen",
    "table.float": "no: bleibt genau an dieser Stelle, yes: darf gleiten",
    "column.justify": "left, center, right oder full (Blocksatz)",
    "column.width": "Breite, z. B. 3cm, 30% oder content (so breit wie der Inhalt)",
    "column.heading": "Text der Kopfzeile für diese Spalte",
    "row.heading": "yes: Kopfzeile",
    "cell.span": "über so viele Spalten, z. B. 2",
    "figure.src": "Bilddatei, Pfad ab dem Hauptdokument",
    "figure.width": "Breite, z. B. 50%",
    "figure.height": "Höhe",
    "pdfpages.src": "PDF-Datei",
    "pdfpages.pages": "Seiten, z. B. 1-3,5; ohne: alle",
    "pdfpages.rotate": "gegen den Uhrzeigersinn drehen: 90, 180, 270",
    "bibliography.title": "Überschrift des Verzeichnisses",
    "bibliography.keys": "nur diese Werke, durch Leerzeichen getrennt",
    "bibliography.also": "nimmt weitere, nicht zitierte Werke auf",
    "printindex.name": "welches Register: scripture für Bibelstellen, hebrew und greek für die Wortregister, sonst der name aus <index>",
    "printindex.title": "Überschrift des Registers",
    "color.name": "die Farbe",
    "ref.to": "id des Ziels",
    "ref.show": "full Nummer und Titel, number nur die Nummer, title nur der Titel, page die Seite",
    "anchor.title": "Text, den <ref> statt einer Seitenzahl zeigt",
    "link.href": "die Adresse",
    "math.display": "yes: abgesetzt in eigener Zeile",
    "cite.key": "Schlüssel aus der .bib-Datei",
    "cite.at": "Stelle, z. B. S. 188",
    "cite.note": "yes: als Fußnote",
    "cite.show": "short kurz, title mit Titel, full vollständig",
    "index.name": "eigenes Register, das <printindex name=\"…\"> druckt",
    "index.sort": "wo der Eintrag einsortiert wird",
    "define.name": "Name des Bausteins",
    "use.name": "Name aus <define>",
    "foreign.language": "die Sprache",
    "bible.ref": "die Stelle, z. B. Mt 5:3, Gn 3:16-18, Ps 23, mehrere mit ;",
    "bible.index": "no: kein Eintrag ins Register",
    "bible.show": "full Buch, Kapitel und Vers; chvs ohne Buch; ch nur das Kapitel; vs nur der Vers; "
                  "none nur der Registereintrag",
    "bible.name": "long: Buch mit vollem Namen (Matthäus, Matthew), short: abgekürzt (Mt); "
                  "ohne: [bible] names",
    "verse.ref": "die Stelle",
    "verse.bible": "Kürzel der Übersetzung, z. B. ELB",
    "verse.index": "no: kein Eintrag ins Register",
    "verse.quotes": "no: ohne Anführungszeichen",
    "verse.showversion": "yes: die Übersetzung dahinter drucken, no: nicht; ohne: [bible] showversion",
    "verse.showref": "yes: die Stelle dahinter drucken, no: nicht (ins Register kommt sie trotzdem); "
                     "ohne: [bible] showref",
    "version.key": "Kürzel der Übersetzung, z. B. ELB",
    "version.long": "yes: ausgeschrieben, no: abgekürzt; ohne: [bible] version",
    "version.italic": "yes: kursiv, no: aufrecht; ohne: [bible] version_italic",
    "printversions.title": "Überschrift, ohne Nummer und im Inhaltsverzeichnis; ohne title nur die Tabelle",
    "printversions.align": "center (Vorgabe): mittig, left: linksbündig; die ganze Tabelle, nicht die Zellen",
    "hebrew.translit": "Umschrift",
    "hebrew.cj": "der Text in der Schreibweise von cjhebrew statt hebräischer Zeichen",
    "hebrew.show": "both (Vorgabe), original nur hebräisch, translit nur die Umschrift",
    "hebrew.index": "no: kein Eintrag ins Register; sonst das Wort, das statt des Textes ins Register kommt (Grundform)",
    "greek.translit": "Umschrift",
    "greek.show": "both (Vorgabe), original nur griechisch, translit nur die Umschrift",
    "greek.index": "no: kein Eintrag ins Register; sonst das Wort, das statt des Textes ins Register kommt (Grundform)",
    "yhwh.case": "Fall: nom, gen, dat, acc",
    "yhwh.cap": "yes: großer Anfangsbuchstabe (Satzanfang)",
    "yhwh.article": "yes: mit Artikel im Dativ",
}

# Element -> Einstellungen in mhspublish.ini, die es betreffen
SETTINGS = {
    "document": [("document", "paper"), ("document", "fontsize"), ("document", "twoside"),
                 ("document", "numbering"), ("pdf", "numbering"), ("epub", "numbering"), ("html", "numbering"),
                 ("ebook", "cover"), ("ebook", "css"), ("latex", "preamble")],
    "textunit": [("document", "tocdepth"), ("document", "numbering"), ("pdf", "numbering"), ("epub", "numbering"), ("html", "numbering")],
    "toc": [("document", "tocdepth")],
    "p": [("document", "paragraphs")],
    "paragraphs": [("document", "paragraphs")],
    "fn": [("document", "footnotes"), ("ebook", "footnotes")],
    "quote": [("text", "sz")],
    "table": [("tables", "style"), ("tables", "justify"), ("tables", "spacing")],
    "column": [("tables", "justify")],
    "cite": [("literature", "file"), ("literature", "style"), ("literature", "italic")],
    "bibliography": [("literature", "file"), ("literature", "style")],
    "bible": [("bible", "names"), ("bible", "style_de"), ("bible", "style_en"), ("bible", "load")],
    "verse": [("bible", "showversion"), ("bible", "showref"), ("bible", "verse_version"), ("bible", "emphasis")],
    "version": [("bible", "version"), ("bible", "version_italic")],
    "printversions": [("tables", "style")],
    "hl": [("bible", "emphasis")],
    "yhwh": [("bible", "yhwh")],
    "preamble": [("latex", "preamble")],
    "tex": [("latex", "preamble")],
    "description": [("ebook", "cover")],
}

# Element -> Abschnitt der Anleitung, in dem es erklärt ist (ein Test prüft das)
SECTIONS = {
    "document": "Das erste Dokument", "meta": "Das erste Dokument", "textunit": "Das erste Dokument",
    "title": "Das erste Dokument", "author": "Das erste Dokument", "br": "XML in fünf Regeln",
    "em": "XML in fünf Regeln", "minihead": "Besondere Überschriften",
    **dict.fromkeys(("front", "back", "toc", "subtitle", "year", "publisher", "legal", "contact", "dedication",
                     "description", "keywords"), "Vorspann, Anhang und Angaben zum Buch"),
    **dict.fromkeys(("p", "color", "strong", "sc", "sup", "sub", "code", "person", "num"),
                    "Absätze und Auszeichnungen"),
    "hyphen": "Striche", "thin": "Abkürzungen", "ellipsis": "Abkürzungen",
    **dict.fromkeys(("born", "died", "married", "divorced"), "Geboren, gestorben, verheiratet"),
    "blockquote": "Zitate", "quote": "Zitate", "paragraphs": "Absätze mit Einzug",
    **dict.fromkeys(("fn", "ref", "anchor", "link"), "Fußnoten und Verweise"),
    **dict.fromkeys(("center", "right", "rule", "pagebreak"), "Ausrichtung, Linien, Seitenwechsel"),
    **dict.fromkeys(("define", "use", "strongno", "adloc", "heiden", "frohbotschaftnominativ", "frohbotschaftdativ",
                     "epistle", "Epistle", "foreign"), "Fremdsprachen und Textbausteine"),
    "list": "Aufzählungen und Listen", "item": "Aufzählungen und Listen", "term": "Aufzählungen und Listen",
    **dict.fromkeys(("table", "column", "caption", "row", "cell"), "Tabellen"),
    "figure": "Bilder", "pdfpages": "Bilder",
    "bibliography": "Literatur", "cite": "Literatur", "printindex": "Register", "index": "Register",
    "bible": "Stellen", **dict.fromkeys(("verse", "version", "printversions", "yhwh", "vn", "hl"), "Bibeltext"),
    **dict.fromkeys(("hebrew", "greek", "translit"), "Hebräisch und Griechisch"),
    "span": "Mehrere Fassungen aus einer Datei", "block": "Mehrere Dateien", "include": "Mehrere Dateien",
    **dict.fromkeys(("preamble", "math", "tex", "verbatim"), "Wörtlicher Text, Formeln, eigenes LaTeX"),
}

_GLOBAL = ("lang", "only")


def _values(allowed) -> str:
    return f" ({', '.join(allowed)})" if allowed else ""


def explain(what: str) -> str:
    """Hilfe zu NAME oder NAME@ATTRIBUT; das Attribut wird hervorgehoben."""
    name, _, attribute = what.strip().lstrip("<").partition("@")
    name = name.strip("/> ")
    if name not in spec.ELEMENTS:
        raise ValueError(f"Unbekanntes Element „{name}“.")
    el = spec.ELEMENTS[name]
    lines = [f"<{name}>", "", ELEMENTS[name], ""]
    extra = () if name == "document" else _GLOBAL          # only gibt es bei <document> nicht
    attrs = {**el.attrs, **{a: None for a in extra if a not in el.attrs}}
    lines.append("Attribute:")
    for attr, allowed in attrs.items():
        text = ATTRIBUTES.get(f"{name}.{attr}") or ATTRIBUTES.get(attr, "")
        mark = "→" if attr == attribute else " "
        need = " (Pflicht)" if attr in el.required else ""
        values = _values(allowed)
        lines.append(f" {mark} {attr}{need}{values}: {text}".rstrip(": "))
    if attribute and attribute not in attrs:
        lines.append(f"   ({attribute} gibt es bei <{name}> nicht.)")
    inside = sorted(el.children, key=str.lower)
    lines += ["", "Darf enthalten: " + (", ".join(f"<{c}>" for c in inside) if inside else "keine Elemente")
              + ("" if el.text or el.raw else "; keinen Text")]
    settings = SETTINGS.get(name, [])
    if settings:
        lines += ["", "Einstellungen in mhspublish.ini:"]
        for section, key in settings:
            default, allowed = config.OPTIONS[section][key]
            values = _values(allowed if isinstance(allowed, tuple) else None)
            lines.append(f"   [{section}] {key} = {default or '…'}{values}")
    lines += ["", f"Anleitung: Abschnitt „{SECTIONS[name]}“ ({MANUAL})"]
    return "\n".join(lines)
