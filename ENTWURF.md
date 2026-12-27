# MHSPublish – Entwurf (Version 1)

Status: freigegeben am 17.12.2026, **alle fünf Stufen sind programmiert**.

Änderungen bei der Freigabe: `\ifbool{LANG_DE}` usw. bleibt im erzeugten LaTeX erhalten,
das Skript `go` funktioniert weiter, und die `.tex` ist vollständig und für den Feinschliff
von Hand gedacht.

## 1. Entscheidungen

| Thema | Festlegung |
|---|---|
| Überschriften | `<textunit>` umschließt den ganzen Abschnitt, der Titel steht im Attribut `title`, mit Auszeichnungen in `<title>` |
| Wörtlicher Text | `<verbatim>` wird sichtbar gedruckt, `<tex>` reicht rohes LaTeX durch |
| Absätze | Leerzeile genügt, `<p>` ist erlaubt |
| LaTeX-Programm | **pdfLaTeX** |
| Hebräisch | Eingabe in Unicode, der Konverter erzeugt die cjhebrew-Form |
| E-Book | EPUB und HTML direkt aus dem XML; alte `.tex` über das übernommene LaTeX2Ebook (geändert, siehe 9) |
| Bibel-Elemente | eigenes Modul neben einem allgemeinen Kern |
| Umfang | XML → LaTeX → PDF und XML → HTML/EPUB; keine Umwandlung alter `.tex`-Dateien nach XML |
| Tag-Namen | englisch |

## 2. Beispiel

```xml
<?xml version="1.0" encoding="UTF-8"?>
<document type="article" lang="de">
  <meta>
    <title>Die Jungfrauengeburt als Zeichen</title>
    <author>Martin Schweikert</author>
  </meta>

  <textunit id="wort">
    <title short="Das Wort alma">Das Wort <hebrew translit="al:mah">עַלְמָה</hebrew></title>

    Erster Absatz.<fn>Eine Fußnote.</fn> Siehe <ref to="kontext"/>.

    Zweiter Absatz mit <quote>Zitat</quote> und 100 % Sonderzeichen: # $ _ { }

    <verse ref="Is 7:14" bible="ELB">Darum wird der Herr selbst euch ein Zeichen geben …</verse>

    <textunit title="Der Kontext" id="kontext">
      Text eine Ebene tiefer.
    </textunit>
  </textunit>

  <back>
    <bibliography/>
    <printindex/>
  </back>
</document>
```

## 3. Gliederung

| `type` | Klasse | Ebene 1 | danach |
|---|---|---|---|
| `book` | `scrbook` | part | chapter, section, subsection, subsubsection, paragraph, subparagraph |
| `report` | `scrreprt` | part | wie `book` |
| `article` | `scrartcl` | section | subsection, subsubsection, paragraph, subparagraph |

- `<document top="chapter">` legt die Startebene fest, z. B. für ein Buch ohne Teile.
- In `<front>` und `<back>` ist Ebene 1 bei Büchern immer `chapter`, bei Artikeln `section`.
- Attribute: `id`, `numbered="no"`, `toc="no"`. Kurztitel: `<title short="…">`.
- `<minihead>` ist eine Zwischenüberschrift ohne Ebene (`\minisec`).
- Zu tiefe Verschachtelung ist ein Fehler mit Zeilennummer.
- **Text nach einer Unterüberschrift ist ein Fehler.** Im Druck würde er scheinbar
  zum Unterabschnitt gehören:

```xml
<textunit title="A">
  <textunit title="B"> … </textunit>
  Dieser Text gehört laut XML zu A, der Leser hielte ihn für B.
</textunit>
```

## 4. Elemente des Kerns

### Dokument
| Element | Bedeutung |
|---|---|
| `<document>` | Wurzel: `type`, `lang`, `top` |
| `<meta>` | `title`, `subtitle`, `author`, `year`, `legal`, `contact`, `dedication`, `publisher`, `description`, `keywords` (werden zu `\fmtitle` usw.) |
| `<front>`, `<back>` | Vorspann, Anhang (optional); dazwischen steht der Hauptteil ohne eigenes Element |
| `<toc/>` | Inhaltsverzeichnis; bei Büchern automatisch, falls nicht angegeben |
| `<include src="teil1.xml"/>` | Teil aus eigener Datei; `part="yes"`: auch unterhalb von Kapiteln einzeln setzbar |
| `<define name="…">`, `<use name="…"/>` | eigener Textbaustein, ersetzt Makros wie `\heiden` |

### Blöcke
| Element | Bedeutung |
|---|---|
| `<p>` | Absatz (optional) |
| `<list type="bullet\|number\|alpha\|roman\|terms">` | mit `<item>`; bei `terms`: `<item term="…">`; `continue="yes"` zählt weiter |
| `<blockquote>` | abgesetztes Zitat |
| `<table cols="l X X">` | mit `<caption>`, `<row heading="yes">`, `<row>`, `<cell span="2">`; bricht über Seiten um und wiederholt die Kopfzeile. Ohne `cols`: gleich breite Spalten |
| `<figure src="…" width="80%">` | mit `<caption>` |
| `<paragraphs style="indented">…</paragraphs>` | Absätze darin mit Einzug statt Abstand, `spaced` umgekehrt; ohne Angabe gilt `paragraphs` aus der ini |
| `<pdfpages src="…" pages="1-3,5">` | ganze Seiten aus einem anderen PDF (`\includepdf`); `rotate="90\|180\|270"` |
| `<math>` | LaTeX-Formel; `display="yes"` abgesetzt |
| `<verbatim>` | 1:1 gedruckt, auch mehrzeilig; Inhalt mit `<` oder `&` in `<![CDATA[ … ]]>` |
| `<tex>` | 1:1 an LaTeX durchgereicht; Einfaches wie `z.\,B.` auch ins E-Book |
| `<center>`, `<right>`, `<rule/>`, `<pagebreak/>` | Ausrichtung, Linie, Seitenumbruch |

### Im Text
| Element | Bedeutung |
|---|---|
| `<em>`, `<strong>`, `<sc>`, `<sup>`, `<sub>`, `<code>` | Auszeichnung |
| `<color name="red">` | farbiger Text (`\textcolor`) |
| `<quote>` | Anführungszeichen, beliebig geschachtelt (`\enquote`) |
| `<fn>` | Fußnote; bei mehreren Absätzen automatisch `\pfootnote` |
| `<ref to="id" show="full\|number\|title\|page"/>` | Querverweis |
| `<anchor id="…"/>` | Verweisziel ohne Überschrift |
| `<link href="…">` | Webadresse |
| `<cite key="NSS" at="S. 188"/>` | Literaturzitat; `note="yes"` als Fußnote, `show="title\|full"` |
| `<index>Bündnis!bedingtes</index>` | Registereintrag, `!` trennt Unterbegriffe |
| `<person>`, `<foreign language="…">`, `<num>` | Personenname, Fremdsprache, Zahl |
| `<br/>` | Zeilenumbruch |
| ` - `, `--`, `---`, `<hyphen/>` | – (außer zwischen Zahlen), –, —, immer - |
| `<thin/>` | schmales Leerzeichen ohne Umbruch, in LaTeX `\,` |

### Verzeichnisse
`<bibliography/>` (optional `title`, `also`, `keys`), `<printindex/>` (optional `name`, `title`).

## 5. Bibel-Modul

| Element | Wird zu |
|---|---|
| `<bible ref="Gn 3:17-19"/>` | `\ibibleverse{Gn}(3:17-19)` |
| … `index="no"` | `\bibleverse` |
| … `show="chvs"` / `show="vs"` | `\ibiblechvs` / `\ibiblevs` |
| … `show="ch"` | `\biblechvs` (nur Kapitel), `\iibibleverse` (Register) |
| … `show="none"` | `\iibibleverse` (nur Register) |
| `<verse ref="…" bible="ELB">` | abgesetzter Bibeltext, Anführungszeichen und Stellenangabe automatisch |
| `<vn>3</vn>`, `<hl>` | `\versenumber`, `\verseemphasis` |
| `<version key="ELB"/>`, `long="yes"` | `\biblename`, `\longbiblename` |
| `<hebrew translit="…">` | `\quotehebrew`, in Überschriften `\hdquotehebrew` |
| `<greek translit="…">` | `\quotegreek` und `\transliteration` |
| `<translit>` | `\transliteration` |
| `<yhwh case="nom\|gen\|dat\|acc"/>` | `\jhwhNL` usw.; `cap="yes"` für Satzanfang, `article="yes"` |

- Buchkürzel wie bisher in `bibleref` (`Gn`, `IIK`, `Jr`); unbekannte Kürzel sind ein Fehler.
- Das Modul verwendet `mhsdefault.tex`, `bibleref.tex`, `übersetzungen.tex` und
  `literatur.bib` aus `~/texmf`.
- Bereiche über Kapitelgrenzen (`Ex 7:26-8:11`) werden in die vorhandenen Befehle zerlegt.

### Hebräisch unter pdfLaTeX
Aus `בְּתוּלָה` erzeugt der Konverter `\cjRL{b*:tUlAh}` und gibt beides in `\quotehebrew` aus.
Geprüft an den 112 verschiedenen `\quotehebrew`-Paaren der vorhandenen Texte: 107 stimmen
überein (gleichwertige Schreibweisen als gleich gezählt), bei den übrigen fünf sind
cjhebrew- und Unicode-Text schon in der Quelle verschieden oder unvollständig. `cj="…"` überschreibt die Automatik.

## 6. Varianten

An jedem Element sind erlaubt:

- `lang="de"` oder `lang="en"`: nur in dieser Sprache (bei `<document>`: die Hauptsprache)
- `only="pdf"` oder `only="epub"`: nur in dieser Ausgabeart

Beides lässt sich kombinieren: `lang="en" only="epub"`. Für reinen Text gibt es `<span lang="…">`.

Es entsteht **eine** `.tex` mit beiden Sprachen in der gewohnten Form `\ifbool{LANG_DE}{…}%LANG_DE`.
Was nur für das E-Book bestimmt ist, steht nicht darin.
`<block>` gibt es nur als äußerstes Element einer Datei für `<include>` mit mehreren Überschriften. Dieselbe `id` darf in
der deutschen und der englischen Fassung je einmal vorkommen.

## 7. Was der Konverter abnimmt

- **Sonderzeichen** `\ { } $ & # % _ ^ ~` werden maskiert. Auch `"`, das mit
  `ngerman` sonst Umlaute erzeugt. (`&` und `<` schreibt man in XML als `&amp;` und `&lt;`.)
- **Typografie:** `…`, `–`, `—` und geschützte Leerzeichen direkt eingeben; `--` und `---` gehen weiter.
- **ß:** normal schreiben. Innerhalb von `<quote>`, `<blockquote>` und `<verse>` wird daraus
  `{\szquoted}`, sonst `{\sz}`; der Modus steht in der Konfiguration.
- **Überschriften** mit Hebräisch, Griechisch oder Fußnoten: Kurztitel und
  PDF-Lesezeichen werden passend bereinigt.
- **`<verbatim>`** in Fußnoten und Tabellen, wo LaTeX es nicht erlaubt, wird ersatzweise
  maskiert in Schreibmaschinenschrift gesetzt.
- **Präambel:** kommentiert, nach dem Vorbild von `Generisch.tex`. Sie enthält Pakete und
  Einstellungen; die gemeinsamen Befehle stehen in `mhsdefault.tex`. Den Teil, der nur für
  MHSPublish gilt, schaltet `\MHSPUBLISH` ein. Ältere Dokumente lesen ihn nicht, sie definieren
  vieles davon selbst.
- **Prüfung vor dem Satz:** tote Verweise, doppelte `id`, unbekannte Elemente,
  Literaturschlüssel, Bibelkürzel und fehlende Bilder, jeweils mit Datei und Zeile.
- **LaTeX-Fehler** werden, soweit möglich, auf die XML-Zeile zurückgeführt.

## 8. Bedienung

```
mhspublish text.xml              LaTeX und PDF text_DE.pdf erzeugen
mhspublish text.xml --lang en    PDF der englischen Fassung text_EN.pdf
mhspublish text.xml --tex        nur LaTeX, kein PDF
mhspublish text.xml --epub       E-Book (--html: Webseite), ohne LaTeX
mhspublish altes.tex --epub      E-Book aus einem alten LaTeX-Dokument
mhspublish text.xml --check      nur prüfen
mhspublish text.xml --force      von Hand geänderte .tex ersetzen
```

Alle Dateien liegen neben dem XML, dazu `go` und `latexmkrc` aus der Vorlage `Generisch`
(vorhandene werden nie überschrieben). Eine Prüfsumme im Kopf der `.tex` erkennt Änderungen
von Hand; überschrieben wird dann nur mit `--force` und nach einer Sicherung in `Backup/`.

**Konfiguration:** `mhspublish.ini`, alles optional. Reihenfolge: Standardwerte,
`~/.config/mhspublish.ini`, Datei neben dem Dokument.
Inhalt: Schriftgröße, Papier, ein-/zweiseitig, Absatzabstand oder Einzug, Fußnotenzählung,
Tabellenstil, ß-Modus, Gottesname, Bibelstellenformat, `.bib`-Datei, eigene Präambel.

## 9. E-Book

Zuerst las `LaTeX2Ebook` dieselbe `.tex`, die dafür doppelte Fassungen (`\hidefromltoe`,
`\onlyforltoe`) enthielt. Nach Stufe 5 wurde LaTeX2Ebook übernommen. Seither gibt es zwei Wege:

- **Aus XML:** `htmlwriter` erzeugt HTML, `epub` verpackt es. Die Nummern sind dieselben wie im PDF,
  die `.tex` enthält keine Zusätze für das E-Book mehr. Register entfallen. Für schwierige
  Formeln und `<tex>` mit mehr als einfachem Text gibt es einen Hinweis.
- **Aus alten `.tex`:** das Paket `latex2ebook`, gleich im Ergebnis wie das frühere Programm.

## 10. Technik

- Python ≥ 3.10, einzige Abhängigkeit `lxml` (Zeilennummern, Schema, `<include>`).
- RELAX-NG-Schema, aus `spec.py` erzeugt: liefert Emacs (nxml-mode) die Vervollständigung. Die
  Prüfung in `mhspublish` macht `checker` selbst, mit verständlicheren Meldungen.

| Modul | Aufgabe |
|---|---|
| `cli` | Kommandozeile |
| `config` | Einstellungen |
| `spec` | welche Elemente und Attribute es gibt, Gliederungsebenen |
| `schema` | Schema für Emacs und DTD aus `spec` |
| `reader` | XML lesen, Dateien einbinden |
| `checker` | Aufbau und Inhalt prüfen |
| `escape` | Sonderzeichen, ß |
| `writer` | Elemente → LaTeX |
| `htmlwriter` | Elemente → HTML |
| `formula` | einfache Formeln → HTML |
| `epub` | EPUB schreiben |
| `latex2ebook` | altes LaTeX → HTML, EPUB |
| `bible` | Bibelstellen, Hebräisch, Griechisch |
| `build` | Dateien schreiben, `latexmk`, Fehlermeldungen |

**Tests:** je Element erwartetes LaTeX, ein Gesamtdokument bis zum PDF, die vorhandenen
Hebräisch-Paare, Aufbau und Verweise der EPUB-Dateien, ein altes LaTeX-Dokument im Vergleich mit LaTeX2Ebook.

## 11. Reihenfolge der Umsetzung

1. **(fertig)** Kern: Gliederung, Absätze, Maskierung, Listen, Fußnoten, Verweise, `verbatim`, `tex`, PDF
2. **(fertig)** Tabellen, Bilder, Literatur, Register, Textbausteine, Fremdsprachen, Konfigurationsdatei
3. **(fertig)** Bibel-Modul mit Hebräisch
4. **(fertig)** E-Book-Feinheiten, `<include>` mit Teilsatz
5. **(fertig)** Schema für Emacs, Anleitung mit Beispielen

## 12. Nicht in Version 1

Umwandlung von `.tex` nach XML, grafische Oberfläche, LuaLaTeX.
