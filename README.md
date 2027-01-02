# MHSPublish

English | [Deutsch](README.de.md)

MHSPublish turns simple XML into a complete LaTeX document and a PDF (pdfLaTeX), an e-book
(EPUB) or a web page. It can also convert existing LaTeX documents to EPUB and HTML.

- One source for PDF, EPUB and HTML, and for a German and an English version of the same text
- Tables, figures, footnotes, cross-references, bibliography and indexes
- A Bible module: references, quoted verses, scripture index, Hebrew and Greek
- Checks the document before typesetting and reports errors with file and line
- The generated `.tex` file is complete and readable, so you can fine-tune it by hand

> **Language:** the program's messages, the comments in the generated LaTeX, the
> [manual](anleitung/anleitung_DE.pdf) ([source](anleitung/anleitung.xml)) and the
> [cheat sheet](spickzettel/spickzettel_DE.pdf) (LaTeX next to MHSPublish) are in German. Documents
> can be written in German or English. The ideas behind the design are in [ENTWURF.md](ENTWURF.md)
> (German).

## Installation

```
git clone https://github.com/martinschweikert17/MHSPublish.git
cd MHSPublish
python3 -m venv .venv
.venv/bin/pip install -e .
```

To build the program as a single file that runs without this environment (rebuild after changes):

```
.venv/bin/pip install pyinstaller
.venv/bin/python -m PyInstaller --noconfirm --clean --distpath ~/bin mhspublish.spec
```

Requires Python ≥ 3.10, `lxml` (installed by `pip`) and TeX Live with `latexmk` and `biber`.
Developed and used on Linux.

Every document loads the common commands from `mhsdefault.tex` in your personal TeX directory (usually
`~/texmf`). Indexes and the Bible module also need `mhs.ist`, `bibleref.tex` and `übersetzungen.tex`.
All four are in `texmf/`;
[`multind.sty`](https://ctan.org/pkg/multind) comes from CTAN. `cp -n` leaves existing files alone:

```
TEXMF=$(kpsewhich -var-value TEXMFHOME)
mkdir -p "$TEXMF/tex/latex/multind"
cp -rn texmf/. "$TEXMF/"
curl -Lf -o "$TEXMF/tex/latex/multind/multind.sty" \
  https://mirrors.ctan.org/macros/latex209/contrib/misc/multind.sty
```

If LaTeX reports “mhsdefault.tex ist veraltet” (is outdated), replace the installed file:
`cp texmf/tex/latex/mhspublish/mhsdefault.tex "$(kpsewhich mhsdefault.tex)"`

## Usage

If the virtual environment is not active, call `.venv/bin/mhspublish`.

```
mhspublish text.xml              create LaTeX and the PDF text_DE.pdf
mhspublish text.xml --lang en    PDF of the English version
mhspublish text.xml --tex        LaTeX only
mhspublish text.xml --check      check only
mhspublish text.xml --nowarnings no warnings (empty elements in <meta>)
mhspublish text.xml --epub       e-book text_DE.epub
mhspublish text.xml --html       web page text_DE.html
mhspublish old.tex --epub        e-book from an existing LaTeX document (also --html)
mhspublish old.ini               the same with a LaTeX2Ebook configuration
mhspublish --emacs               show the setup for Emacs
mhspublish --cjhebrew='mElEk:'   print cjhebrew input as Hebrew characters
mhspublish --explain bible@show  help on an element (and attribute), like F1 in Emacs (German)
mhspublish text.xml --force      replace a .tex file edited by hand (keeps a backup)
```

Next to `text.xml` you get `text.tex`, `go` and `latexmkrc`. An existing `go` or `latexmkrc` is
left unchanged. Spaces and umlauts in the file name are replaced.

A long run shows what it is doing (in German), such as the LaTeX pass and the page: in a terminal on one line
that disappears at the end, in Emacs with one line per pass. Nothing is shown if standard error is redirected.

### Graphical interface

`mhspublish --gui` opens a window (in German) for choosing projects, converting them and viewing the results. It
needs `python3-tk` and keeps its settings in `~/.config/mhspublish/gui.ini`.

### Fine-tuning

`text.tex` is complete and contains all languages (`\ifbool{LANG_DE}{…}%LANG_DE`). You can edit it
by hand and typeset it with `./go`, `./go en` or `./go neu` (from scratch). `mhspublish` detects
manual changes and then overwrites the file only with `--force`. **Changes in the LaTeX file do not
flow back into the XML**, so leave fine-tuning until the end.

### E-book

EPUB and HTML are made directly from the XML; changes in the LaTeX file have no effect there. PDF
figures need `pdftocairo`. The path for old LaTeX documents is in `src/mhspublish/latex2ebook/`; it
used to be the separate program LaTeX2Ebook.

## Documents

```xml
<?xml version="1.0" encoding="UTF-8"?>
<document type="article" lang="en">
  <meta>
    <title>Title</title>
    <author>Name</author>
  </meta>

  <textunit title="Heading" id="one">

    A paragraph.<fn>Footnote</fn>

    A blank line starts the next one. See <ref to="two"/>.

    <textunit title="One level down" id="two">
      Text
    </textunit>
  </textunit>
</document>
```

Examples: `beispiele/beispiel_buch.xml` (text), `beispiele/artikel/beispiel_artikel.xml` (tables,
figures, bibliography, index), `beispiele/bibel/beispiel_bibel.xml` (Bible module) and
`beispiele/teile/beispiel_teile.xml` (a book in several files).

- `type`: `book`, `report`, `article`. `top="chapter"` sets the top level.
- In XML, write `&` as `&amp;` and `<` as `&lt;`; type all other characters directly.

| Area | Elements |
|---|---|
| Document | `meta`, `preamble` (your own LaTeX), `front`, `back` |
| Inside `meta` | `title`, `subtitle`, `author`, `year`, `publisher`, `legal`, `contact`, `dedication`, `description`, `keywords` |
| Several files | `include` (`src`, `part="yes"`: `./go` can typeset it alone, also below chapter level; starts a new page), `block` (outermost element of an included file with several headings) |
| Structure | `textunit` (`title`, `short`, `id`, `numbered="no"`, `toc="no"`), `title` (`short`; instead of the attribute when the title contains markup or exists in two languages), `minihead` |
| Blocks | `p`, `paragraphs` (`style="indented\|spaced"`: paragraphs inside are indented or spaced; without `style` as in the setting `paragraphs`), `blockquote`, `center`, `right`, `rule`, `pagebreak`, `toc` |
| Lists | `list` (`type="bullet\|plain\|number\|alpha\|roman\|terms"`, `continue`, `start`, `compact`, `bold="no"`: terms not in bold), `item` (`term`), `term` (a term with markup, at the start of `item`) |
| Inline | `em`, `strong`, `sc`, `sup`, `sub`, `code`, `color` (`name="red\|blue\|…"`), `quote`, `person`, `num`, `br`, `hyphen`, `thin` (narrow no-break space: `z.<thin/>B.`), `born`, `died`, `married`, `divorced` (`<born/>` \*, `<died/>` †, `<married/>` ⚭, `<divorced/>` ⚮), `ellipsis` (ellipsis, `\ldots{}`; three typed dots as well), `span` |
| References | `fn`, `ref` (`to`, `show="full\|number\|title\|page"`), `anchor` (`id`, `title`), `link` (`href`) |
| Tables, figures | `table` (`cols`, `id`, `style`, `width`, `justify`, `valign`, `spacing`, `split`, `float`), `column` (`justify="left\|center\|right\|full"`, `width`, `heading`), `row` (`heading="yes"`: heading row), `cell` (`span`), `figure` (`src`, `width`, `height`), `caption`, `pdfpages` (pages of another PDF: `src`, `pages="1-3,5"`, `rotate`) |
| Bibliography | `cite` (`key`, `at`, `note="yes"`, `show="title\|full"`), `bibliography` (`title`, `also`, `keys`) |
| Index | `index` (`name`, `sort`), `printindex` (`name`, `title`) |
| Reusable text | `define` inside `meta`, `use` (`name`); built in: `strongno`, `adloc`, `heiden`, in English `epistle`, `Epistle`, in German `frohbotschaftnominativ`, `frohbotschaftdativ` |
| Other languages | `foreign` (`language="de\|en\|fr\|la\|it\|es\|nl"`) |
| Bible | `bible`, `verse` (`quotes="no"`, `showversion="yes"`, `showref="no"`), `vn`, `hl`, `version`, `printversions` (`title`, `align="left"`), `yhwh`, `hebrew`, `greek`, `translit` |
| Verbatim | `verbatim` (is printed), `tex` (passed through to LaTeX), `math` (`display="yes"`) |

If you have no Hebrew characters at hand, `<hebrew cj="b*:tUlAh"/>` takes the input format of the LaTeX
package `cjhebrew` instead; the characters for EPUB and HTML are derived from it.

Every `<hebrew>` and `<greek>` is entered automatically in the word index of its language, in the original
script and without the transliteration. `<printindex name="hebrew"/>` and `<printindex name="greek"/>` print
these two, sorted by the Hebrew and Greek alphabet. `<index><greek>λόγος</greek></index>` belongs there as well;
`name="general"` puts it in the general index. `index="no"` leaves the entry out, for example for whole
sentences. Any other value is entered instead of the text, for example the base form:
`<greek index="νομικός">νομικοί</greek>`.

`lang="de"` or `lang="en"` limits any element to one language, `only="pdf"` or `only="epub"` to one
kind of output. On `<document>`, `lang` is the main language. `<span>` groups pieces of text.

### Reusable text

Reusable text is written once and inserted anywhere, in the language of the version being made. Some
pieces are built in as elements, such as `<heiden/>`; `<strongno>` takes the number. Add your own with
`<define>` inside `<meta>` and insert them with `<use name="…"/>`:

| Element | English | German |
|---|---|---|
| `strongno` | Strong's no. | Strong-Nr. |
| `adloc` | ad loc. | zur Stelle |
| `heiden` | gentiles | Heiden |
| `frohbotschaftnominativ` | – | gute Nachricht |
| `frohbotschaftdativ` | – | guten Nachricht |
| `epistle`, `Epistle` | epistle, Epistle | – |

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

The English version reads “Strong’s no. H1330, gentiles, New Testament”, the German one “Strong-Nr.
H1330, Nationen, Neues Testament”. `strongno` is built in, `heiden` is replaced for the German
version only, and `nt` is new.

### Bible references

A colon between chapter and verse, a period between verses, a hyphen for ranges, a semicolon between
references. They are printed in the style of the language:

| XML | Kind | English | German |
|---|---|---|---|
| `<bible ref="Gn 3:16"/>` |  | Gn 3:16 | Gen 3,16 |
| `<bible ref="Gn 3:16.18"/>` |  | Gn 3:16.18 | Gen 3,16.18 |
| `<bible ref="Gn 3:16-18"/>` | verse range | Gn 3:16–18 | Gen 3,16–18 |
| `<bible ref="Gn 2:15-3:19"/>` | across chapters | Gn 2:15–3:19 | Gen 2,15–3,19 |
| `<bible ref="Gn 3"/>` | whole chapter | Gn 3 | Gen 3 |
| `<bible ref="Gn 3-4"/>` | chapter range | Gn 3–4 | Gen 3–4 |
| `<bible ref="Dt 28:18; 30:1; Ex 7:26"/>` |  | Dt 28:18; 30:1; Ex 7:26 | Dtn 28,18; 30,1; Ex 7,26 |

`show` sets how much of it appears:

| XML | Kind | Output | LaTeX |
|---|---|---|---|
| `<bible ref="Gn 3:16"/>` | book, chapter, verse (default) | `Gn 3:16` | `\ibibleverse` |
| `<bible ref="Gn 3:16-18"/>` |  | `Gn 3:16–18` | `\ibibleverse` |
| `<bible ref="Gn 3:16" show="chvs"/>` | chapter, verse | `3:16` | `\ibiblechvs` |
| `<bible ref="Gn 3:16-18" show="chvs"/>` |  | `3:16–18` | `\ibiblechvs` |
| `<bible ref="Gn 3:16" show="ch"/>` | chapter | `3` | `\biblechvs` and `\iibibleverse` |
| `<bible ref="Gn 3-4" show="ch"/>` |  | `3–4` | `\ibiblechvs` |
| `<bible ref="Gn 3:16" show="vs"/>` | verse | `16` | `\ibiblevs` |
| `<bible ref="Gn 3:16-18" show="vs"/>` |  | `16–18` | `\ibiblevs` |
| `<bible ref="Gn 3:16" show="none"/>` | only the entry in the index | – | `\iibibleverse` |

For a chapter range like `Gn 3-4`, `show="ch"` and `show="chvs"` give the same result.
`show="ch"` prints only the chapter, but the whole reference goes into the index. `show="vs"` only
suits verses within one chapter; otherwise the check reports an error.

Long lists of verses like `Gn 3:1.3.5.7` may break after every period, in the PDF and the e-book.

Every reference goes into the index of Bible references (`<printindex name="scripture"/>`).
`<bible ref="Gn 3:16" index="no"/>` leaves the entry out; `\ibibleverse` then becomes `\bibleverse`,
likewise for `show="chvs"` and `show="vs"`. `show="none"` is for a reference that already
appears in the text in another form, for example in a quotation that abbreviates the book
differently, and should still be in the index:

```xml
<quote>as it is written in Gen. 3, 16</quote><bible ref="Gn 3:16" show="none"/>
```

## Emacs

`mhspublish --emacs >> ~/.emacs` sets up completion and validation while you write (nxml-mode,
`C-M-i`). The schema `src/mhspublish/schema/mhspublish.rnc` is generated from `spec.py`; after
changes there, run `.venv/bin/python -m mhspublish.schema`.

With `mhspublish-mode.el` (in the author's Emacs setup), `F1` explains the element at the cursor (in German):
attributes and their values, what it may contain, the settings in `mhspublish.ini` and the section of the
manual, which a button opens. `C-SPC` inside a tag offers what the schema allows; a click or RET inserts the
choice at once, with the closing quote for values; an element comes with its required attributes
(`<version key="|"/>`, `<link href="|"></link>`), and empty elements are closed. The same happens when
you type `<version ` or `<version>`. In `<version key="` and `<verse bible="` it offers the abbreviations of
the Bible translations from `übersetzungen.tex`, with their full names. In text it sets the mark.

## Other editors: DTD

For editors without RELAX NG support there is `src/mhspublish/schema/mhspublish.dtd`, also generated
from `spec.py`. Refer to it after the first line of the document, with the path to the file:

```xml
<!DOCTYPE document SYSTEM "/path/to/mhspublish.dtd">
```

In files for `<include>`, write `textunit` or `block` instead of `document`. `mhspublish` itself does
not need this line. To validate without it:
`xmllint --noout --dtdvalid src/mhspublish/schema/mhspublish.dtd text.xml`. A DTD can express less than
the schema; only `mhspublish --check` checks everything.

## Settings

There are two files, both optional:

| File | Applies to |
|---|---|
| `~/.config/mhspublish.ini` (global) | all documents |
| `mhspublish.ini` next to the document (local) | the documents in that directory |

The local file **does not replace the global one; it adds to it and overrides it** value by value. If
both set a value, the local one wins. Values missing from the local file come from the global file,
and values missing there too come from the defaults below. Example:

| | global | local | result |
|---|---|---|---|
| `[document]` `paper` | `a5` | – | `a5` (global) |
| `[document]` `fontsize` | `11pt` | `10pt` | `10pt` (local) |
| `[document]` `twoside` | – | – | `yes` (default) |

Text after `#` is a comment. Each section may appear only once per file.

```ini
[text]
sz = aggressive      # ß only in quotations

[bible]
emphasis = italic    # <hl> in italics
```

| Section | Name | Default | Values | Applies to |
|---|---|---|---|---|
| `[document]` | `paper` | `a4` | paper size: `a4`, `a5`, `letter` … | PDF |
| | `fontsize` | `12pt` | font size, e.g. `11pt` | PDF |
| | `twoside` | `yes` | `yes`, `no`: two-sided printing | PDF |
| | `paragraphs` | `spaced` | `spaced`: space between paragraphs, `indented`: first line indented; also for `<paragraphs>` without `style` | PDF; `<paragraphs>` also HTML, EPUB |
| | `footnotes` | `continuous` | numbering: `continuous`, or `chapter` to restart in each chapter; not for articles | PDF |
| | `tocdepth` | `4` | depth of the table of contents | all |
| | `numbering` | `yes` | `no`: headings without numbers, in every format; references then show the title | all |
| `[text]` | `sz` | `normal` | `normal`: ß everywhere, `aggressive`: ß only in quotations, otherwise ss, `radical`: ss everywhere | all |
| `[tables]` | `style` | `booktabs` | `booktabs`: horizontal lines, `lines`: grid with a black header row, `plain`: no lines | all |
| | `justify` | `left` | wrapped columns without their own setting: `left` ragged right, `full` justified | all |
| | `spacing` | `1` | line spacing in tables as a factor, e.g. `1.5` | all |
| `[literature]` | `file` | `literatur.bib` | `.bib` files, separated by commas; searched next to the document and in `~/texmf` | all |
| | `style` | `authortitle` | `biblatex` style | PDF |
| | `italic` | `ad loc.` | words in `at` set in italics, separated by commas: `ad loc., passim` | all |
| `[bible]` | `yhwh` | `Jahwe` | the divine name `<yhwh/>`: `Jahwe`, `JHWH`, `HERR`, `hebrew` (Hebrew script) | all |
| | `names` | `short` | names of biblical books: `short` (Gen), `long` (Genesis, Matthew); per reference with `<bible name="…">` | all |
| | `version` | `short` | translation `<version/>`: `short` (ELB), `long` (Elberfelder); `long="yes"` or `long="no"` on the element overrides it | all |
| | `verse_version` | `short` | translation named below `<verse>`: `short` (ELB), `long` (Elberfelder) | all |
| | `showversion` | `no` | `yes`: print the translation after `<verse>`; `showversion="yes"` or `"no"` on the element overrides it | all |
| | `showref` | `yes` | `no`: do not print the reference after `<verse>`; `showref="yes"` or `"no"` on the element overrides it | all |
| | `version_italic` | `no` | `yes`: `<version/>` in italics; `italic="yes"` or `italic="no"` on the element overrides it | all |
| | `style_de` | `LThK` | `bibleref-german` style | all |
| | `style_en` | `jerusalem` | `bibleref` style | all |
| | `emphasis` | `bold` | emphasis `<hl>`: `bold`, `italic` | all |
| | `load` | `auto` | Bible module: `auto` when needed, `yes` always | PDF |
| `[ebook]` | `footnotes` | `inline` | footnotes: `inline` right after the word, `end` at the end of the chapter | EPUB |
| | `cover` | – | cover image | EPUB |
| | `css` | – | file with your own CSS, added to the built-in CSS | EPUB, HTML |
| `[latex]` | `preamble` | – | file with your own packages and commands | PDF |
| `[pdf]` | `numbering` | – | `yes`, `no`: only for the PDF; empty: as in `[document]` | PDF |
| `[epub]` | `numbering` | – | the same for the e-book | EPUB |
| `[html]` | `numbering` | – | the same for the web page | HTML |

Section and setting names are case-insensitive (`[Bible] Names = long`), values are not.
Paths in `cover`, `css` and `preamble` are relative to the directory of the `.ini` file that contains
them. "All" means PDF, EPUB and HTML made from XML. For old LaTeX documents
(`mhspublish old.tex --epub`) only `sz`, `yhwh`, `emphasis` and the bibliography file have an effect.

The program used to be called XML2LaTeX. An `xml2latex.ini` is still read if there is no
`mhspublish.ini` in the same place.

`beispiele/artikel/mhspublish.ini` is a commented template (in German).

## Tests

```
.venv/bin/python -m unittest discover -s tests
```

For all tests you need the TeX files from [Installation](#installation). The test with Emacs is
skipped if Emacs is missing.

## License

[MIT](LICENSE). A few small parts are derived from LaTeX packages, see
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
