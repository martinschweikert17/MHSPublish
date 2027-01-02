# MHSPublish

[English](README.md) | Deutsch

Erzeugt aus einfachem XML ein vollständiges LaTeX-Dokument und ein PDF (pdfLaTeX), ein E-Book
(EPUB) oder eine Webseite. Alte LaTeX-Dokumente wandelt es wie LaTeX2Ebook in EPUB und HTML um.
Wie man damit schreibt, zeigt die [Anleitung](anleitung/anleitung_DE.pdf) mit Beispielen
([Quelle](anleitung/anleitung.xml)). Wer LaTeX kennt, findet im [Spickzettel](spickzettel/spickzettel_DE.pdf)
die LaTeX-Ausdrücke und ihre Entsprechung in mhspublish nebeneinander. Überlegungen dahinter: [Entwurf](ENTWURF.md).

## Installation

```
python3 -m venv .venv
.venv/bin/pip install -e .
```

Das Programm als einzelne Datei, die ohne diese Umgebung läuft (nach Änderungen neu bauen):

```
.venv/bin/pip install pyinstaller
.venv/bin/python -m PyInstaller --noconfirm --clean --distpath ~/bin mhspublish.spec
```

Benötigt Python ≥ 3.10, `lxml`, TeX Live mit `latexmk` und `biber`.

Jedes Dokument lädt `mhsdefault.tex` mit den gemeinsamen Befehlen aus dem eigenen TeX-Verzeichnis
(meist `~/texmf`). Register und das Bibel-Modul brauchen außerdem `mhs.ist`, `bibleref.tex` und
`übersetzungen.tex`. Alle vier liegen hier unter `texmf/`, [`multind.sty`](https://ctan.org/pkg/multind) kommt von CTAN. `cp -n` lässt vorhandene
Dateien unverändert:

```
TEXMF=$(kpsewhich -var-value TEXMFHOME)
mkdir -p "$TEXMF/tex/latex/multind"
cp -rn texmf/. "$TEXMF/"
curl -Lf -o "$TEXMF/tex/latex/multind/multind.sty" \
  https://mirrors.ctan.org/macros/latex209/contrib/misc/multind.sty
```

Meldet LaTeX „mhsdefault.tex ist veraltet“, die installierte Datei durch die von hier ersetzen:
`cp texmf/tex/latex/mhspublish/mhsdefault.tex "$(kpsewhich mhsdefault.tex)"`

## Benutzung

```
mhspublish text.xml              LaTeX und PDF text_DE.pdf erzeugen
mhspublish text.xml --lang en    PDF der englischen Fassung text_EN.pdf
mhspublish text.xml --tex        nur LaTeX
mhspublish text.xml --check      nur prüfen
mhspublish text.xml --nowarnings ohne Warnungen (leere Angaben in <meta>)
mhspublish text.xml --epub       E-Book text_DE.epub
mhspublish text.xml --html       Webseite text_DE.html
mhspublish altes.tex --epub      E-Book aus einem vorhandenen LaTeX-Dokument (auch --html)
mhspublish altes.ini             dasselbe mit einer Konfiguration von LaTeX2Ebook
mhspublish --emacs               Einrichtung für Emacs anzeigen
mhspublish --cjhebrew='mElEk:'   cjhebrew-Eingabe als hebräische Zeichen ausgeben
mhspublish --explain bible@show  Hilfe zu einem Element (und Attribut), wie F1 in Emacs
mhspublish text.xml --force      von Hand geänderte .tex ersetzen (mit Sicherung)
```

Neben `text.xml` entstehen `text.tex`, `go` und `latexmkrc`. Vorhandene `go` und
`latexmkrc` bleiben unverändert. Leerzeichen und Umlaute im Dateinamen werden ersetzt.

Ein langer Lauf zeigt, was er gerade macht, z. B. `LaTeX, 2. Durchgang … Seite 640 von 1200 … 1:23`: im
Terminal in einer Zeile, die am Ende verschwindet, in Emacs mit einer Zeile je Durchgang. Wird die
Fehlerausgabe umgeleitet, erscheint nichts.

### Oberfläche

`mhspublish --gui` öffnet ein Fenster (braucht `python3-tk`; im Binary ist es enthalten):

- **Projekte:** „Neu …“ legt Unterverzeichnis und XML-Datei mit Gerüst an, „Öffnen …“ nimmt eine vorhandene Datei,
  „Wählen“ zeigt die bekannten Projekte, „Verwalten …“ ändert den Projekttitel und nimmt Projekte aus der Liste
  (die Dateien bleiben). Der Projekttitel gilt nur für die Oberfläche, die XML-Datei ändert er nicht.
- **Tabs:** Jedes offene Projekt hat seinen Tab; × oder `Strg+W` schließt ihn, `Strg+Tab` wechselt. Mehrere Projekte
  können gleichzeitig laufen (▸ im Tab). Beim nächsten Start sind dieselben Tabs wieder da.
- **Transformieren** erzeugt das gewählte Format in der gewählten Sprache. Die Auswahl merkt sich das
  Programm je Projekt. „Nur prüfen“ entspricht `--check`, „Warnungen ausblenden“ `--nowarnings`, „Manuell geänderte
  .tex ersetzen“ `--force` (nur für den nächsten Lauf).
- **Fehler:** Ein Klick auf `datei.xml:18` in der Ausgabe öffnet die Datei im Editor bei dieser Zeile (Emacs, vi,
  nano, gedit, xed, Geany, Kate, VS Code, PyCharm; andere Editoren öffnen nur die Datei).
- **Tools → Bibelstelle formatieren …** (`Strg+B`): macht aus `Joh 3,16` das fertige `<bible ref="Jn 3:16"/>`,
  mit Wahl von Ausgabeart und Registereintrag wie `C-l TAB s r` in Emacs,
  auf Wunsch fett (`<strong>`).
  „In Emacs einfügen“ (Enter) setzt es an die Cursorposition der zuletzt benutzten XML-Datei in Emacs (nur
  mit `emacsclient` als Editor, gespeichert wird nicht), „In Zwischenablage“ (`Strg+Enter`) kopiert es. Das Fenster ist selbständig und kann beim Arbeiten offen bleiben.
- **Tools → Importiere MD …:** wandelt einen Text aus Claude (Markdown) in XML um, siehe unten.
- **Tools → Environment einfügen, Block einfügen:** dieselben Punkte wie im Menü MHSPublish von Emacs. Ausgeführt
  werden sie im laufenden Emacs an der Cursorposition der zuletzt benutzten XML-Datei; Nachfragen stellt Emacs. Braucht
  `emacsclient` als Editor und `mhspublish-mode.el`.
- **Hilfe:** Anleitung und Spickzettel als PDF, Hilfe zu einem Element (wie `--explain`).
- **Konfiguration:** Verzeichnis für neue Projekte, Editor und Viewer. Alles steht in `~/.config/mhspublish/gui.ini`.

Voreingestellter Editor ist `emacsclient -n -a emacs`: „Im Editor öffnen“ gibt der Datei im laufenden Emacs ein eigenes
Fenster; hat sie schon eines, kommt es nach vorn. Bei Dokumenten mit `<include>` wählen Radiobuttons unter dem
Projekttitel, ob das Hauptdokument oder ein Teildokument geöffnet wird. Dafür gehört in `~/.emacs`:

```elisp
(require 'server)
(unless (server-running-p) (server-start))
```

Eintrag im Startmenü, wenn das Programm in `~/bin` liegt:

```sh
cp src/mhspublish/icons/mhspublish.png ~/.local/share/icons/
sed "s|HOME|$HOME|" src/mhspublish/icons/mhspublish.desktop > ~/.local/share/applications/mhspublish.desktop
```

### Text aus Claude übernehmen

**Tools → Importiere MD …** zeigt links das Markdown, rechts das XML. Ein mehrzeiliger Text in der Zwischenablage steht
beim Öffnen schon da; „Aus Datei …“ liest eine Datei. „In Emacs einfügen“ setzt das Ergebnis an die Cursorposition,
passend eingerückt, „In Zwischenablage“ (`Strg+Enter`) kopiert es. Der Cursor muss dafür in einer `<textunit>` stehen, nicht in `<p>`.

- Überschriften werden zu verschachtelten `<textunit>`, ohne Nummer (`numbered="no"`), solange „Überschriften nummerieren“
  nicht angekreuzt ist; dazu Listen, Tabellen, Zitate, Code, Links und Fußnoten.
- Beginnt jeder Punkt einer Liste mit `**Begriff:**`, entsteht `<list type="terms">`.
- Anführungszeichen («…», „…“, "…") werden zu `<quote>`, griechische und hebräische Wörter zu `<greek>` und `<hebrew>`,
  mit `index="no"`, wenn sie nicht ins Wortregister sollen (Voreinstellung).
- `Mt 1,22` wird zu `<bible ref="Mt 1:22"/>`. Für Stellen ohne Buch (`1,22`) lässt sich ein Buch angeben, sonst bleiben
  sie Text.

### Feinschliff

`text.tex` ist vollständig und enthält alle Sprachen (`\ifbool{LANG_DE}{…}%LANG_DE`).
Man kann sie von Hand ändern und mit `./go`, `./go en`, `./go neu` setzen. `mhspublish`
erkennt Änderungen von Hand und überschreibt die Datei dann nur mit `--force`.
**Änderungen im LaTeX fließen nicht ins XML zurück**, der Feinschliff gehört also ans Ende.

### E-Book

EPUB und HTML entstehen direkt aus dem XML; Feinschliff im LaTeX wirkt dort nicht. Für
PDF-Bilder wird `pdftocairo` gebraucht. Der Weg für alte LaTeX-Dokumente steckt in
`src/mhspublish/latex2ebook/` und ist das frühere eigenständige Programm LaTeX2Ebook.

## Dokument

```xml
<?xml version="1.0" encoding="UTF-8"?>
<document type="article" lang="de">
  <meta>
    <title>Titel</title>
    <author>Name</author>
  </meta>

  <textunit title="Überschrift" id="eins">

    Ein Absatz.<fn>Fußnote</fn>

    Eine Leerzeile beginnt den nächsten. Siehe <ref to="zwei"/>.

    <textunit title="Eine Ebene tiefer" id="zwei">
      Text
    </textunit>
  </textunit>
</document>
```

Beispiele: `beispiele/beispiel_buch.xml` (Text), `beispiele/artikel/beispiel_artikel.xml`
(Tabellen, Bilder, Literatur, Register), `beispiele/bibel/beispiel_bibel.xml` (Bibel-Modul)
und `beispiele/teile/beispiel_teile.xml` (Buch aus mehreren Dateien).

- `type`: `book`, `report`, `article`. `top="chapter"` legt die oberste Ebene fest.
- In XML schreibt man `&` als `&amp;` und `<` als `&lt;`; alle anderen Zeichen direkt.

| Bereich | Elemente |
|---|---|
| Dokument | `meta`, `preamble` (eigenes LaTeX), `front`, `back` |
| Angaben in `meta` | `title`, `subtitle`, `author`, `year`, `publisher`, `legal`, `contact`, `dedication`, `description`, `keywords` |
| Mehrere Dateien | `include` (`src`, `part="yes"`: auch unterhalb von Kapiteln mit `./go` einzeln setzbar, beginnt eine neue Seite), `block` (äußerstes Element einer eingebundenen Datei mit mehreren Überschriften) |
| Gliederung | `textunit` (`title`, `short`, `id`, `numbered="no"`, `toc="no"`), `title` (`short`; statt des Attributs, wenn der Titel Auszeichnungen enthält oder in zwei Sprachen dasteht), `minihead` |
| Blöcke | `p`, `paragraphs` (`style="indented\|spaced"`: Absätze darin mit Einzug bzw. Abstand; ohne `style` wie in der Einstellung `paragraphs`), `blockquote`, `center`, `right`, `rule`, `pagebreak`, `toc` |
| Listen | `list` (`type="bullet\|plain\|number\|alpha\|roman\|terms"`, `continue`, `start`, `compact`, `bold="no"`: Begriffe nicht fett), `item` (`term`), `term` (Begriff mit Auszeichnungen, am Anfang von `item`) |
| Im Text | `em`, `strong`, `sc`, `sup`, `sub`, `code`, `color` (`name="red\|blue\|…"`), `quote`, `person`, `num`, `br`, `hyphen`, `thin` (schmales Leerzeichen: `z.<thin/>B.`), `born`, `died`, `married`, `divorced` (`<born/>` \*, `<died/>` †, `<married/>` ⚭, `<divorced/>` ⚮), `ellipsis` (Auslassungspunkte, `\ldots{}`; drei getippte Punkte ebenso), `span` |
| Verweise | `fn`, `ref` (`to`, `show="full\|number\|title\|page"`), `anchor` (`id`, `title`), `link` (`href`) |
| Tabellen, Bilder | `table` (`cols`, `id`, `style`, `width`, `justify`, `valign`, `spacing`, `split`, `float`), `column` (`justify="left\|center\|right\|full"`, `width`, `heading`), `row` (Zeile; `heading="yes"`: Kopfzeile), `cell` (Zelle; `span`), `figure` (`src`, `width`, `height`), `caption`, `pdfpages` (Seiten aus einem anderen PDF: `src`, `pages="1-3,5"`, `rotate`) |
| Literatur | `cite` (`key`, `at`, `note="yes"`, `show="title\|full"`), `bibliography` (`title`, `also`, `keys`) |
| Register | `index` (`name`, `sort`), `printindex` (`name`, `title`) |
| Textbausteine | `define` in `meta`, `use` (`name`); eingebaut: `strongno`, `adloc`, `heiden`, `frohbotschaftnominativ`, `frohbotschaftdativ`, englisch `epistle`, `Epistle` |
| Fremdsprache | `foreign` (`language="de\|en\|fr\|la\|it\|es\|nl"`) |
| Bibel | `bible`, `verse` (`quotes="no"`, `showversion="yes"`, `showref="no"`), `vn`, `hl`, `version`, `printversions` (`title`, `align="left"`), `yhwh`, `hebrew`, `greek`, `translit` |
| 1:1 | `verbatim` (wird gedruckt), `tex` (wird an LaTeX durchgereicht), `math` (`display="yes"`) |

Hat man keine hebräischen Zeichen zur Hand, genügt `<hebrew cj="b*:tUlAh"/>` in der Schreibweise des
LaTeX-Pakets `cjhebrew`; die Zeichen für EPUB und HTML entstehen daraus.

Jedes `<hebrew>` und `<greek>` kommt von selbst ins Wortregister seiner Sprache, mit den hebräischen bzw.
griechischen Zeichen und ohne die Umschrift; ein eigenes `<index>` ist nicht nötig. Gedruckt werden die
beiden mit `<printindex name="hebrew"/>` und `<printindex name="greek"/>`, sortiert nach dem hebräischen
bzw. griechischen Alphabet. Auch `<index><greek>λόγος</greek></index>` gehört dorthin; mit
`name="general"` kommt es ins allgemeine Register.
`index="no"` lässt den Eintrag weg, etwa bei ganzen Sätzen. Jeder andere Inhalt kommt statt des Textes
ins Register, z. B. die Grundform: `<greek index="νομικός">νομικοί</greek>`.

`lang="de"` oder `lang="en"` beschränkt jedes Element auf eine Sprache, `only="pdf"` oder
`only="epub"` auf eine Ausgabeart. Bei `<document>` ist `lang` die Hauptsprache. `<span>`
fasst Textstücke zusammen.

### Textbausteine

Ein Textbaustein steht an einer Stelle und wird überall eingesetzt, in der Sprache der jeweiligen Fassung. Einige
gibt es schon als Element, etwa `<heiden/>`; `<strongno>` nimmt die Nummer auf. Eigene legt man mit
`<define>` in `<meta>` an und setzt sie mit `<use name="…"/>` ein:

| Element | Deutsch | Englisch |
|---|---|---|
| `strongno` | Strong-Nr. | Strong's no. |
| `adloc` | zur Stelle | ad loc. |
| `heiden` | Heiden | gentiles |
| `frohbotschaftnominativ` | gute Nachricht | – |
| `frohbotschaftdativ` | guten Nachricht | – |
| `epistle`, `Epistle` | – | epistle, Epistle |

```xml
<document type="article" lang="de">
  <meta>
    <title lang="de">Jungfrau</title>
    <title lang="en">Virgin</title>
    <define name="heiden" lang="de">Nationen</define>
    <define name="nt" lang="de">Neues Testament</define>
    <define name="nt" lang="en">New Testament</define>
  </meta>

  <strongno>H1330</strongno>, <heiden/>, <use name="nt"/>
</document>
```

Das ergibt deutsch „Strong-Nr. H1330, Nationen, Neues Testament“ und englisch „Strong’s no. H1330,
gentiles, New Testament“. `strongno` ist schon da, `heiden` wird hier nur für die deutsche Fassung
ersetzt, `nt` ist neu.

### Bibelstellen

Doppelpunkt zwischen Kapitel und Vers, Punkt zwischen Versen, Bindestrich für Spannen, Strichpunkt
zwischen Stellen. Gedruckt wird in der Schreibweise der Sprache:

| XML | Art | Deutsch | Englisch |
|---|---|---|---|
| `<bible ref="Gn 3:16"/>` |  | Gen 3,16 | Gn 3:16 |
| `<bible ref="Gn 3:16.18"/>` |  | Gen 3,16.18 | Gn 3:16.18 |
| `<bible ref="Gn 3:16-18"/>` | Versspanne | Gen 3,16–18 | Gn 3:16–18 |
| `<bible ref="Gn 2:15-3:19"/>` | über ein Kapitel hinaus | Gen 2,15–3,19 | Gn 2:15–3:19 |
| `<bible ref="Gn 3"/>` | ganzes Kapitel | Gen 3 | Gn 3 |
| `<bible ref="Gn 3-4"/>` | Kapitelspanne | Gen 3–4 | Gn 3–4 |
| `<bible ref="Dt 28:18; 30:1; Ex 7:26"/>` |  | Dtn 28,18; 30,1; Ex 7,26 | Dt 28:18; 30:1; Ex 7:26 |

`show` bestimmt, wie viel davon erscheint:

| XML | Art | Ausgabe | LaTeX |
|---|---|---|---|
| `<bible ref="Gn 3:16"/>` | Buch, Kapitel, Vers (Standard) | `Gen 3,16` | `\ibibleverse` |
| `<bible ref="Gn 3:16-18"/>` |  | `Gen 3,16–18` | `\ibibleverse` |
| `<bible ref="Gn 3:16" show="chvs"/>` | Kapitel, Vers | `3,16` | `\ibiblechvs` |
| `<bible ref="Gn 3:16-18" show="chvs"/>` |  | `3,16–18` | `\ibiblechvs` |
| `<bible ref="Gn 3:16" show="ch"/>` | Kapitel | `3` | `\biblechvs` und `\iibibleverse` |
| `<bible ref="Gn 3-4" show="ch"/>` |  | `3–4` | `\ibiblechvs` |
| `<bible ref="Gn 3:16" show="vs"/>` | Vers | `16` | `\ibiblevs` |
| `<bible ref="Gn 3:16-18" show="vs"/>` |  | `16–18` | `\ibiblevs` |
| `<bible ref="Gn 3:16" show="none"/>` | nur Eintrag ins Register | – | `\iibibleverse` |

Bei einer Kapitelspanne wie `Gn 3-4` ist es gleich, ob `show="ch"` oder `show="chvs"` dasteht.
`show="ch"` druckt nur das Kapitel, ins Register kommt aber die ganze Stelle. `show="vs"` passt
nur zu Versen innerhalb eines Kapitels; sonst meldet die Prüfung einen Fehler.

Lange Versreihen wie `Gn 3:1.3.5.7` dürfen nach jedem Punkt umbrechen, im PDF wie im E-Book.

Jede Stelle kommt ins Register der Bibelstellen (`<printindex name="scripture"/>`).
`<bible ref="Gn 3:16" index="no"/>` lässt den Eintrag weg; aus `\ibibleverse` wird dann
`\bibleverse`, entsprechend bei `show="chvs"` und `show="vs"`. `show="none"` braucht man, wenn
die Stelle im Text schon anders steht, etwa in einem Zitat mit anderer Abkürzung des Buches, und
trotzdem im Register erscheinen soll:

```xml
<quote>wie in Gen. 3, 16 geschrieben steht</quote><bible ref="Gn 3:16" show="none"/>
```

## Emacs

`mhspublish --emacs >> ~/.emacs` richtet Vervollständigung und Prüfung beim Schreiben ein
(nxml-mode, `C-M-i`). Das Schema `src/mhspublish/schema/mhspublish.rnc` wird aus `spec.py` erzeugt;
nach Änderungen dort: `.venv/bin/python -m mhspublish.schema`.

### mhspublish-mode

Der Minor-Mode ergänzt den nxml-mode um Tasten, die fertiges XML einfügen und PDF oder EPUB
erzeugen. Es sind dieselben `C-l`-Tasten, die `mhs-latex-functions.el` für LaTeX belegt. Er liegt
nicht hier, sondern in `~/emacs/mhspublish-mode.el` (Repository `elisp-scripts`, nicht öffentlich) und braucht von dort
auch `mhs-latex-functions.el`, `bibel.el` und `tnach.el`. Für `~/.emacs`, nachdem
`mhs-latex-functions.el` geladen ist:

```elisp
(add-to-list 'load-path "~/emacs")
(load-file "~/emacs/mhspublish-mode.el")
```

Er schaltet sich von selbst ein, wenn das äußerste Element `<document type="…">`, `<textunit>` oder
`<block>` ist; die Statuszeile zeigt dann `MPub`. Andere XML-Dateien bleiben unberührt. 

Der Menüpunkt **MHSPublish → Neues Dokument …** (`M-x mhspublish-new-document`) ist immer da. Er fragt nach
Art, Hauptsprache und den Angaben für `<meta>`, die sprachabhängigen auf Deutsch und auf Englisch. `RET` lässt
eine Angabe leer; bei Autor und Jahr holt `M-n` den eigenen Namen und das laufende Jahr. Das Gerüst kommt in die
aktuelle Datei, wenn sie eine leere `.xml`-Datei ist. Sonst fragt er zuletzt nach dem Dateinamen und schlägt den
Titel vor (`_` statt Leerzeichen); gespeichert wird mit `C-x C-s`.

**MHSPublish → Environment einfügen** legt abgesetzte Elemente an: Aufzählungen aller Arten, Tabelle, Bild,
Bibeltext, längeres Zitat, zentriert, rechtsbündig, Absätze mit Einzug oder Abstand, wörtlichen Text und
abgesetzte Formel. Sind ganze Zeilen markiert, kommen sie bei Zitat, Ausrichtung, Absätzen und wörtlichem Text
in das Element hinein. Das Untermenü ist nur in MHSPublish-Dokumenten wählbar. Das Menü steht hinter `XML`, direkt vor `Help`.

**Auszeichnen** – gilt für die Region, sonst für das Wort am Cursor:

| Taste | Wirkung |
|---|---|
| `C-l t` | `<tex>`, Inhalt geht 1:1 an LaTeX; auch um den Ausdruck am Cursor, etwa `z.\,B.` |
| `C-l b`, `C-l i` | `<strong>`, `<em>` |
| `C-l q`, `C-l p` | `<quote>` (vorhandene Anführungszeichen entfallen), `<person>` |
| `C-l g`, `C-l h` | `<greek>`, `<hebrew>`, die Umschrift kommt von selbst; `C-l h` nimmt statt hebräischer Zeichen auch cjhebrew (`b*:tUlAh`) |
| `C-l v e` | `<hl>`, Hervorhebung im Bibelvers |
| `C-l x` | gleichlautenden Registereintrag `<index>` anhängen |
| `C-l m v` | jede Zahl in der Region wird zur Versnummer `<vn>` |
| `C-l r a` | Kürzel einer Übersetzung wird zu `<version key="…"/>`, auch Spezialfälle wie `einh` → `EÜ` (`bibel-version-aliases`); ein unbekanntes Kürzel wird aus `übersetzungen.tex` ausgewählt, die ähnlichen zuerst. Mit Region: jedes Kürzel darin, in jeder Schreibweise (`alb, ngü`) |

**Einfügen** – `TAB` ist auch `C-i`:

| Taste | Wirkung |
|---|---|
| `C-l TAB f` | Fußnote `<fn>`, auch aus der Region |
| `C-l TAB t` | Tabelle; fragt nur Spalten, Kopfzeile, Zeilenzahl und Seitenumbruch ab, `?` zeigt Hilfe |
| `C-l TAB e`, `C-c C-e` | Liste; fragt Art und Anzahl der Punkte ab |
| ebenso, Cursor in einer Aufzählung oder Region | wandelt getippte Punkte (`- a`, `1. a`, `a) a`, `i) a`) in eine Liste um; tiefer eingerückte werden zu einer Liste im Punkt davor |
| `C-c C-j` | `<item>` |
| `C-l TAB q` | `<quote>` mit abgefragtem Text |
| `C-l TAB ,` | `<thin/>`, schmales Leerzeichen; in einer Region wie `z. B.` ersetzt es die Leerzeichen, in einer größeren jedes `\,` |
| `C-l TAB y` | `<yhwh/>`; fragt Fall und Schreibung ab |
| `C-l TAB b` | deutsche und englische Fassung, nummeriert (siehe unten) |
| `C-l TAB s r` | Bibelstelle `<bible/>`, aus der Region oder eingegeben; die Ausgabeart wählen ↑/↓ oder ein Mausklick, `M-i` schaltet den Registereintrag ab (`index="no"`), `TAB` ergänzt Buchkürzel |
| `C-l TAB s p` | Bibeltext `<verse>`, nachgeschlagen mit `lookupbv`: ein Vers oder mehrere Verse eines Kapitels |
| `C-l TAB h s`, `h u`, `h d` | Überschrift auf derselben Ebene, eine höher, eine tiefer |
| `C-l TAB C-b` | Banner aus großen Buchstaben als Kommentar über die Überschrift am Cursor (braucht `latexbanner`); mit `C-u` davor wird nach der Ebene gefragt |

**Zweisprachig schreiben:** `C-l TAB b` fragt nach dem Element (Eingabetaste: `<textunit>`) und legt es
deutsch und englisch an. Über und unter beiden steht dieselbe Nummer mit der Sprache, damit man in geteilter Ansicht die
zusammengehörenden Stellen findet:

```xml
<!-- BLOCK 4 DE -->
<textunit title="" lang="de">

</textunit>
<!-- BLOCK 4 DE -->

<!-- BLOCK 4 EN -->
<textunit title="" lang="en">

  <!-- TO BE TRANSLATED (BLOCK 4 EN) -->
</textunit>
<!-- BLOCK 4 EN -->
```

Die letzte Nummer steht am Ende der Datei in `<!-- TEXTBLOCK=4 -->`. Eine Region wird zur deutschen
Fassung; fertige Elemente darin bekommen `lang="de"`. Enthält sie schon beide Fassungen im Wechsel,
kommen nur die Nummern dazu. Mitten in der Zeile entsteht `<span>`, ohne Nummer.

Mit `ESC 1` davor entstehen nur die Kommentare, um die Region oder auf einer leeren Zeile; darunter kommt
gleich der englische Block mit `<!-- TO BE TRANSLATED (BLOCK 4 EN) -->`. So lassen sich lange Abschnitte
unabhängig von Überschriften aufteilen. In einem Element, das nur für eine Sprache gilt, etwa
`<textunit lang="de">`, entsteht nur der Block dieser Sprache. Der andere liegt dann bereit und wird an seinem
Platz mit `C-y` eingefügt; ebenso, wenn die Region mit einem englischen Element beginnt.

Beides steht auch im Menü unter **MHSPublish → Block einfügen**: **Komplett** und **Nur Nummer** (`ESC 1`).

**Hilfe:** `F1` erklärt das Element am Cursor: Attribute mit ihren Werten (das Attribut am Cursor ist mit → markiert),
was es enthalten darf, die Einstellungen in `mhspublish.ini` und den Abschnitt der Anleitung, die ein Knopf öffnet
(`mhspublish-manual`). Mit `C-u F1` fragt es nach dem Element. Die Hilfe von Emacs bleibt auf `C-h`.

**Vervollständigen:** `C-SPC` zeigt im Tag, was das Schema erlaubt, z. B. nach `<paragraphs style="` die Werte.
Ein Klick oder RET übernimmt die Wahl sofort, beim Wert samt schließendem Anführungszeichen; TAB grenzt vorher
ein. Im Text setzt `C-SPC` wie gewohnt die Markierung.
Steht der Cursor direkt vor einem Wort, umfasst das Tag es: Aus `<g|ἐκ` wird `<greek>|ἐκ`, und dahinter aus `</g`
dann `</greek>`. Sonst bleibt `<greek` offen für Attribute. `TAB` und `C-M-i` ergänzen ebenso.

**Springen:** `C-l j` springt vom öffnenden Tag zum schließenden und zurück, von jeder Stelle im Tag aus.
Im Text geht es zum öffnenden Tag des umgebenden Elements.

Beim Tippen ergänzt der Mode häufige Tags: Aus `<p` und Leerzeichen (oder `<p>`) wird `<p lang="de">`,
eine leere Zeile für den Text und `</p>`, mit der Sprache des umgebenden Elements (meist der von
`<document>`). Wer doch Attribute schreiben will, tippt `C-q SPC` oder macht es gleich rückgängig. Ebenso bei
`<textunit>`; `<row>` bekommt gleich eine `<cell>`; `<quote>`, `<em>`, `<strong>`, `<fn>`,
`<person>`, `<index>`, `<sc>`, `<code>` und `<cell>` werden gleich geschlossen. Die übrigen Tags ergänzt
das Schema, wenn es nötig ist: Pflichtattribute kommen gleich mit, der Cursor steht im ersten
(`<version key="|"/>`, `<link href="|"></link>`); leere Elemente werden geschlossen, ohne Attribute
ganz (`<br/>`), sonst bleibt der Cursor vor `/>` für weitere Attribute (`<printversions |/>`, `<yhwh |/>`).
Das gilt auch nach dem Vervollständigen mit `C-SPC`. In `<version key="` und `<verse bible="` bietet
`C-SPC` die Kürzel aus `übersetzungen.tex` an, mit vollem Namen daneben. Ist der Anfang eines Namens eindeutig, genügt er: `<text` wird sofort zu
`<textunit>` mit Titel, `<qu` zu `<quote>`, `<st` zu `<strong>`. Wer aus Gewohnheit weitertippt, verliert
nichts: Der Rest des Namens und ein `>` oder Leerzeichen danach verschwinden wieder. Welche Tags das
sind, legt `mhspublish-electric-tags` fest (`nil` schaltet es ab).

Bibelstellen versteht der Mode in den üblichen Schreibweisen: Aus `1. Sam 3,16.18; 4,1` wird
`1S 3:16.18; 4:1`.

**Erzeugen** – speichert vorher und findet bei einer eingebundenen Datei das Hauptdokument; mit
`C-u` davor wird nach der Sprache gefragt:

| Taste | Wirkung |
|---|---|
| `C-l c p`, `C-l c e`, `C-l c h` | PDF, EPUB, HTML |
| `C-l c c` | nur prüfen |
| `C-l c v` | das zuletzt Erzeugte ansehen |

``C-x ` `` springt zu den gemeldeten Fehlern.

Anpassen mit `M-x customize-group RET mhspublish`: `mhspublish-program` (sonst im Suchpfad, dann im
`.venv` dieses Projekts), `mhspublish-lookup-program` (`~/bin/lookupbv`) und `mhspublish-viewers`
(Okular, `ebook-viewer`, `xdg-open`). Wird das Hauptdokument nicht gefunden, nennt man es in der
Variablen `mhspublish-main-file`.

## Andere Editoren: DTD

Für Editoren, die RELAX NG nicht kennen, gibt es `src/mhspublish/schema/mhspublish.dtd`, ebenfalls aus
`spec.py` erzeugt. Man gibt sie im Dokument nach der ersten Zeile an, mit dem Pfad zur Datei:

```xml
<!DOCTYPE document SYSTEM "/pfad/zu/mhspublish.dtd">
```

In Dateien für `<include>` steht dort `textunit` oder `block` statt `document`. `mhspublish` selbst
braucht die Zeile nicht. Prüfen ohne Eintrag im Dokument:
`xmllint --noout --dtdvalid src/mhspublish/schema/mhspublish.dtd text.xml`. Eine DTD kann weniger
ausdrücken als das Schema; vollständig prüft nur `mhspublish --check`.

## Einstellungen

Es gibt zwei Dateien, beide sind freiwillig:

| Datei | gilt für |
|---|---|
| `~/.config/mhspublish.ini` (global) | alle Dokumente |
| `mhspublish.ini` neben dem Dokument (lokal) | die Dokumente in diesem Verzeichnis |

Die lokale Datei **ersetzt die globale nicht, sie ergänzt und ändert sie** Wert für Wert: Steht ein
Wert in beiden, gilt der lokale. Was lokal fehlt, kommt aus der globalen Datei, was auch dort fehlt,
aus den Vorgaben unten. Beispiel:

| | global | lokal | es gilt |
|---|---|---|---|
| `[document]` `paper` | `a5` | – | `a5` (global) |
| `[document]` `fontsize` | `11pt` | `10pt` | `10pt` (lokal) |
| `[document]` `twoside` | – | – | `yes` (Vorgabe) |

Was nach `#` steht, ist Kommentar. Jeder Abschnitt darf in einer Datei nur einmal vorkommen.

```ini
[text]
sz = aggressive      # ß nur in Zitaten

[bible]
emphasis = italic    # <hl> kursiv
```

| Abschnitt | Name | Vorgabe | Werte | gilt für |
|---|---|---|---|---|
| `[document]` | `paper` | `a4` | Papierformat: `a4`, `a5`, `letter` … | PDF |
| | `fontsize` | `12pt` | Schriftgröße, z. B. `11pt` | PDF |
| | `twoside` | `yes` | `yes`, `no`: zweiseitiger Druck | PDF |
| | `paragraphs` | `spaced` | Absätze: `spaced` mit Abstand, `indented` mit Einzug; auch für `<paragraphs>` ohne `style` | PDF; `<paragraphs>` auch HTML, EPUB |
| | `footnotes` | `continuous` | Zählung: `continuous` durchgehend, `chapter` in jedem Kapitel neu; nicht bei Artikeln | PDF |
| | `tocdepth` | `4` | Tiefe des Inhaltsverzeichnisses | alle |
| | `numbering` | `yes` | `no`: Überschriften ohne Nummern, in allen Formaten; Verweise zeigen dann den Titel | alle |
| `[text]` | `sz` | `normal` | `normal`: ß überall, `aggressive`: ß nur in Zitaten, sonst ss, `radical`: überall ss | alle |
| `[tables]` | `style` | `booktabs` | `booktabs`: waagrechte Linien, `lines`: Gitter mit schwarzer Kopfzeile, `plain`: ohne Linien | alle |
| | `justify` | `left` | Spalten mit Umbruch ohne eigene Angabe: `left` Flattersatz, `full` Blocksatz | alle |
| | `spacing` | `1` | Zeilenabstand in Tabellen als Faktor, z. B. `1.5` | alle |
| `[literature]` | `file` | `literatur.bib` | `.bib`-Dateien, mehrere durch Komma; gesucht neben dem Dokument und in `~/texmf` | alle |
| | `style` | `authortitle` | Stil von `biblatex` | PDF |
| | `italic` | `ad loc.` | Angaben in `at`, die kursiv stehen, mehrere durch Komma: `ad loc., passim` | alle |
| `[bible]` | `yhwh` | `Jahwe` | Gottesname `<yhwh/>`: `Jahwe`, `JHWH`, `HERR`, `hebrew` (hebräische Schrift) | alle |
| | `names` | `short` | Bibelbücher: `short` (Gen), `long` (Genesis, englisch Genesis/Matthew); einzeln mit `<bible name="…">` | alle |
| | `version` | `short` | Übersetzung `<version/>`: `short` (ELB), `long` (Elberfelder); `long="yes"` bzw. `long="no"` am Element weicht davon ab | alle |
| | `verse_version` | `short` | Übersetzung unter `<verse>`: `short` (ELB), `long` (Elberfelder) | alle |
| | `showversion` | `no` | `yes`: Übersetzung hinter `<verse>` drucken; `showversion="yes"` bzw. `"no"` am Element weicht davon ab | alle |
| | `showref` | `yes` | `no`: Stelle hinter `<verse>` nicht drucken; `showref="yes"` bzw. `"no"` am Element weicht davon ab | alle |
| | `version_italic` | `no` | `yes`: `<version/>` kursiv; `italic="yes"` bzw. `italic="no"` am Element weicht davon ab | alle |
| | `style_de` | `LThK` | Stil von `bibleref-german` | alle |
| | `style_en` | `jerusalem` | Stil von `bibleref` | alle |
| | `emphasis` | `bold` | Hervorhebung `<hl>`: `bold` fett, `italic` kursiv | alle |
| | `load` | `auto` | Bibel-Modul: `auto` bei Bedarf, `yes` immer | PDF |
| `[ebook]` | `footnotes` | `inline` | Fußnoten: `inline` gleich nach dem Wort, `end` am Kapitelende | EPUB |
| | `cover` | – | Titelbild | EPUB |
| | `css` | – | Datei mit eigenem CSS, ergänzt das mitgelieferte | EPUB, HTML |
| `[latex]` | `preamble` | – | Datei mit eigenen Paketen und Befehlen | PDF |
| `[pdf]` | `numbering` | – | `yes`, `no`: nur für das PDF; leer: wie in `[document]` | PDF |
| `[epub]` | `numbering` | – | ebenso für das E-Book | EPUB |
| `[html]` | `numbering` | – | ebenso für die Webseite | HTML |

Pfade bei `cover`, `css` und `preamble` gelten ab dem Verzeichnis der `.ini`, in der sie stehen.
Bei Abschnitten und Namen zählt die Groß- und Kleinschreibung nicht (`[Bible] Names = long`), bei den Werten schon.
„Alle“ heißt PDF, EPUB und HTML aus XML. Bei alten LaTeX-Dokumenten (`mhspublish altes.tex --epub`)
wirken nur `sz`, `yhwh`, `emphasis` und die Literaturdatei.

Das Programm hieß früher XML2LaTeX. Eine Datei `xml2latex.ini` gilt weiter, solange es am selben Ort
keine `mhspublish.ini` gibt.

Eine kommentierte Vorlage ist `beispiele/artikel/mhspublish.ini`.

## Tests

```
.venv/bin/python -m unittest discover -s tests
```

Für alle Tests braucht man die TeX-Dateien aus [Installation](#installation). Der Test mit Emacs
entfällt, wenn Emacs fehlt.

## Lizenz

[MIT](LICENSE). Einige kleine Teile sind von LaTeX-Paketen abgeleitet, siehe
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
