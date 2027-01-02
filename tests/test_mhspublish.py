import contextlib
import io
import itertools
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from lxml import etree

from mhspublish import bible, build, checker, cli, config, escape, formula, hilfe, htmlwriter, progress, reader, schema, spec, stelle, writer

SAMPLE = Path(__file__).parent.parent / "beispiele" / "beispiel_buch.xml"


def doc(body, attrs='type="article"', meta="<title>T</title>"):
    return f"<document {attrs}><meta>{meta}</meta>{body}</document>"


class Base(unittest.TestCase):
    def config(self, **values):
        conf = config.Config(self.dir)
        for name, value in values.items():
            conf._values[tuple(name.split("_", 1))] = value
        return conf

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)

    def root(self, xml):
        path = self.dir / "x.xml"
        path.write_text(xml, encoding="utf-8")
        return reader.read(path)

    def errors(self, *a, **k):
        return checker.check(self.root(doc(*a, **k)), "x.xml")

    def tex(self, *a, **k):
        root = self.root(doc(*a, **k))
        self.assertEqual(checker.check(root, "x.xml"), [])
        return writer.write(root, self.config()).text

    def body(self, *a, **k):
        return self.tex(*a, **k).split("  }\n\\vspace*{3\\baselineskip}\n")[1].split("\\end{document}")[0].strip()


class Levels(Base):
    NEST = "<textunit><title>A</title><textunit><title>B</title><textunit><title>C</title></textunit></textunit></textunit>"

    def test_levels_follow_nesting(self):
        for attrs, names in [('type="article"', "section subsection subsubsection"),
                             ('type="scrarticle"', "section subsection subsubsection"),
                             ('type="book"', "part chapter section"),
                             ('type="book" top="chapter"', "chapter section subsection")]:
            tex = self.tex(self.NEST, attrs)
            for name, title in zip(names.split(), "ABC"):
                self.assertIn(f"\\{name}{{{title}}}", tex, attrs)

    def test_front_starts_with_chapter(self):
        tex = self.tex("<front><textunit><title>V</title></textunit></front>" + self.NEST, 'type="book"')
        self.assertIn("\\chapter{V}", tex)
        self.assertLess(tex.index("\\chapter{V}"), tex.index("\\mainmatter"))

    def test_too_deep(self):
        xml = "x"
        for _ in range(6):
            xml = f"<textunit><title>T</title>{xml}</textunit>"
        self.assertIn("zu tief", self.errors(xml)[0])

    def test_title_attribute(self):
        """title="…" ergibt dasselbe wie <title>, in jeder Ausgabe."""
        tail = '\n\n  a <ref to="u"/>\n\n b<textunit id="u"{}>{}c</textunit></textunit>'
        forms = [f'<textunit{a}>{t}{tail.format(b, u)}' for a, t, b, u in (
            (' title="A &amp; &quot;B&quot; - c..." short="K - L"', "", ' title="U"', ""),
            ("", '<title short="K - L">A &amp; "B" - c...</title>', "", "<title>U</title>"))]
        self.assertEqual(*map(self.tex, forms))
        roots = [self.root(doc(f)) for f in forms]
        self.assertEqual(*[htmlwriter.write(r, self.config(), "de", "html", "x.xml").chapters for r in roots])

    def test_title_errors(self):
        for xml, message in [
                ('<textunit title="A"><title>B</title>c</textunit>', "genau einen Titel"),
                ("<textunit>c</textunit>", "genau einen Titel"),
                ('<textunit short="K"><title>B</title>c</textunit>', "„short“ gehört zum Attribut"),
                ('<textunit title="Zu λόγος">c</textunit>', "bitte stattdessen <title>…</title>"),
                ("<heading><title>A</title>b</heading>", 'heißt jetzt <textunit title="…">')]:
            errors = self.errors(xml)
            self.assertEqual(len(errors), 1, errors)
            self.assertIn(message, errors[0])
        (self.dir / "a.xml").write_text("<heading><title>A</title>b</heading>")
        with self.assertRaises(reader.XmlError) as caught:
            self.root(doc('<include src="a.xml"/>'))
        self.assertIn("textunit title=", str(caught.exception))

    def test_text_after_subheading(self):
        sub = "<textunit><title>A</title>{}<textunit><title>B</title>b</textunit>{}</textunit>"
        self.assertEqual(self.errors(sub.format("a", "")), [])
        self.assertIn("Unterüberschrift „B“", self.errors(sub.format("", "a"))[0])

    def test_options(self):
        self.assertIn("\\section[K]{Lang}", self.tex('<textunit><title short="K">Lang</title></textunit>'))
        self.assertIn("\\section[tocentry={}]{A}", self.tex('<textunit toc="no"><title>A</title></textunit>'))
        self.assertIn("\\section[A]{A\\footnote{f}}", self.tex("<textunit><title>A<fn>f</fn></title></textunit>"))


class Text(Base):
    def test_escape(self):
        self.assertEqual(escape.text("1 % & # $ _ {}"), r"1 \% \& \# \$ \_ \textbraceleft{}\textbraceright{}")
        self.assertEqual(escape.text('"a'), r"\textquotedbl{}a")
        self.assertEqual(escape.text("a\u00a0b\u200f"), "a~b")

    def test_sz(self):
        self.assertEqual(self.body("Maß <quote>Maß</quote>"), r"Ma{\sz} \enquote{Ma{\szquoted}}")

    def test_quotes_in_foreign(self):
        self.assertEqual(self.body('<foreign language="en">a <quote>b</quote></foreign> <quote>c</quote>'),
                         r"\foreignlanguage{english}{\setquotestyle{english}a \enquote{b}} \enquote{c}")
        self.assertEqual(self.body('<foreign language="la"><quote>b</quote></foreign>'),
                         r"\foreignlanguage{latin}{\enquote{b}}")

    def test_dashes(self):
        for xml, tex in [
                ("a - b", "a -- b"), ("a\n- b", "a\n-- b"), ("a -\nb", "a --\nb"), ("a\u00a0- b", "a~-- b"),
                ("E-Mail, Vor- und Nachteile, -weise", "E-Mail, Vor- und Nachteile, -weise"),
                ("14:00-15:00, 14 - 15 Uhr", "14:00-15:00, 14 - 15 Uhr"), ("im Jahr 5 - danach", "im Jahr 5 -- danach"),
                ("a -- b --- c", "a -- b --- c"), ("a <hyphen/> b", "a {-} b"), ("1 -- 2", "1 -- 2"),
                ("<em>a</em> - <em>b</em>", r"\textit{a} -- \textit{b}"), ("<em>a</em>- und b", r"\textit{a}- und b"),
                ("<code>a - b</code>", r"\texttt{a - b}"), ("<tex>a - b</tex>", "a - b"), ("a -<br/>", "a --\\\\")]:
            self.assertEqual(self.body(xml).strip(), tex)
        self.assertIn(r"\section{a – b}", self.tex("<textunit><title>a - b</title>c</textunit>"))

    def test_paragraphs(self):
        self.assertEqual(self.body("\n  a\n  b\n \n  c\n"), "a\nb\n\nc")

    def test_comment_makes_no_paragraph(self):
        self.assertEqual(self.body("a\n  <!-- x -->\n  b"), "a\nb")

    def test_footnotes(self):
        self.assertEqual(self.body("a<fn>b</fn>"), r"a\footnote{b}")
        self.assertIn(r"\pfootnote{b" + "\n\nc}", self.body("a<fn>b\n\nc</fn>"))

    def test_thin(self):
        self.assertEqual(self.body("z.<thin/>B. <em>d.<thin/>h.</em>"), r"z.\,B. \textit{d.\,h.}")
        self.assertIn(r"\idx{v. Chr.@v.\,Chr.}", self.body("a<index>v.<thin/>Chr.</index>"))

    def test_symbols(self):
        """<born/> usw. in PDF, Register und HTML; ⚭ ⚮ ⋆ gehen auch getippt."""
        self.assertEqual(self.body("<born/><thin/>1 <died/> <married/> <divorced/> * † ⚭ ⚮ ⋆"),
                         r"{*}\,1 † \mhsmarried{} \mhsdivorced{} * † \mhsmarried{} \mhsdivorced{} \textborn{}")
        root = self.root(doc("<born/> <died/> <married/> <divorced/> ⋆<index><died/></index>"))
        self.assertEqual(checker.check(root, "x.xml", self.config()), [])
        for target in ("html", "epub"):
            self.assertIn("<p>* † ⚭ ⚮ ⋆</p>", "".join(htmlwriter.write(root, self.config(), "de", target, "x.xml").chapters))

    def test_ellipsis(self):
        self.assertEqual(self.body("a<ellipsis/> b <em>c<ellipsis/></em>"), r"a\ldots{} b \textit{c\ldots{}}")
        # drei Punkte werden zum Zeichen …, außer wo der Text wörtlich bleibt
        self.assertEqual(self.body("a... <em>b...</em>"), "a… \\textit{b…}")
        self.assertIn("x...", self.body("<code>x...</code>"))
        self.assertIn("y...", self.body("<tex>y...</tex>"))
        self.assertIn(r"\idx{und ...@und \ldots{}}", self.body("a<index>und <ellipsis/></index>"))

    def test_tilde(self):
        self.assertEqual(self.body("~/a <code>~/b</code>"), r"\lowtilde{}/a \texttt{\lowtilde{}/b}")

    def test_verbatim_is_exact(self):
        raw = "  a\\b {x}\n\n    %  ~ß\"'"
        self.assertEqual(self.body(f"<verbatim>\n{raw}\n  </verbatim>"),
                         f"\\begin{{verbatim}}\n{raw}\n\\end{{verbatim}}")

    def test_verbatim_in_argument(self):
        self.assertNotIn("begin{verbatim}", self.body('<blockquote lang="de"><verbatim>x</verbatim></blockquote>'))

    def test_block_only_in_included_files(self):
        errors = checker.check(self.root(doc('<block lang="de">a</block>')), "x.xml")
        self.assertEqual(len(errors), 1)
        self.assertIn("nur noch als äußerstes Element einer Datei für <include>", errors[0])

    def test_numbered_blocks(self):
        """Die Kommentare von mhspublish-bilingual hinterlassen nichts."""
        xml = ('\n  <!-- BLOCK 1 -->\n  <p lang="de">\n    a\n  </p>\n\n  <!-- BLOCK 1 -->\n  <p lang="en">\n'
               '    <!-- TO BE TRANSLATED (BLOCK 1) -->\n    b\n  </p>\n')
        plain = "".join(line for line in xml.splitlines(True) if "<!--" not in line)
        self.assertEqual(self.body(xml), self.body(plain))

    def test_tex_is_exact(self):
        self.assertEqual(self.body(r"<tex>\foo{ß &amp; %}</tex>"), "\\foo{ß & %}")


class Variants(Base):
    def test_language_block(self):
        body = self.body('<p lang="de">a</p><p lang="en">b</p>')
        self.assertIn("\\ifbool{LANG_DE}{\n\na\n\n}%LANG_DE\n\n", body)
        self.assertIn("\\ifbool{LANG_EN}{\n\nb\n\n}%LANG_EN", body)

    def test_block_is_always_followed_by_blank_line(self):
        lines = writer.write(reader.read(SAMPLE)).text.split("\n")
        for i, line in enumerate(lines):
            if line in ("}%LANG_DE", "}%LANG_EN") and i > lines.index("\\begin{document}"):
                self.assertEqual(lines[i + 1], "", f"Zeile {i}")

    def test_target(self):
        self.assertEqual(self.body('a <em only="pdf">b</em>'), r"a \textit{b}")
        self.assertEqual(self.body('a <em only="epub">b</em>c'), "a c")

    def test_lang_and_only_combined(self):
        self.assertEqual(self.body('<em lang="de" only="pdf">b</em>'),
                         r"\ifbool{LANG_DE}{\textit{b}}{}")

    def test_tex_has_no_ebook_markers(self):
        for file in SAMPLE.parent.glob("**/beispiel_*.xml"):
            if not file.name.endswith(".run.xml"):
                tex = writer.write(reader.read(file), config.Config.load(file.parent)).text
                self.assertNotRegex(tex, r"L2E|ltoe|<(span|em|strong|a|ul|li|table)\b")
                self.assertIn("\\newbool{LANG_DE}", tex)

    def test_only_is_not_for_languages(self):
        self.assertIn("Attribut „lang“", self.errors('<p only="de">a</p>')[0])
        self.assertIn("Attribut „only“", self.errors('<p lang="pdf">a</p>')[0])

    def test_same_id_per_language(self):
        h = '<textunit id="a" lang="{}"><title>A</title></textunit>'
        self.assertEqual(self.errors(h.format("de") + h.format("en")), [])
        self.assertIn("gibt es schon", self.errors(h.format("de") * 2)[0])

    def test_reference_missing_in_one_language(self):
        xml = '<p><ref to="a"/></p><textunit id="a" lang="de"><title>A</title></textunit>'
        self.assertEqual(self.errors(xml), [])
        self.assertIn("(Fassung en", self.errors(xml + '<textunit lang="en"><title>B</title></textunit>')[0])


class Messages(Base):
    def test_suggestions(self):
        self.assertIn("Meinten Sie „textunit“", self.errors("<textuni/>")[0])
        self.assertIn("braucht das Attribut „src“", self.errors("<include/>")[0])

    def test_ampersand(self):
        with self.assertRaises(reader.XmlError) as cm:
            self.root(doc("a & b"))
        self.assertIn("&amp;", str(cm.exception))

    def test_every_element_has_a_handler(self):
        for name in spec.INLINE | spec.BLOCKS:
            self.assertTrue(hasattr(writer._Writer, "_el_" + name) or name in writer._SIMPLE, name)


class Stage2(Base):
    ROWS = '<row heading="yes"><cell>a</cell><cell>b</cell></row><row><cell>c</cell><cell>d</cell></row>'

    def setUp(self):
        super().setUp()
        (self.dir / "a.bib").write_text("@book{KEY,\n title={T}}\n@misc{K2, title={U}}\n")
        (self.dir / "b.png").write_bytes(b"")

    def conf(self, text="[literature]\nfile = a.bib\n"):
        (self.dir / "mhspublish.ini").write_text(text)
        return config.Config.load(self.dir)

    def test_config_ignores_case(self):
        """Abschnitte und Namen dürfen groß geschrieben sein, die Werte nicht."""
        conf = self.conf("[Document]\nFontSize = 11pt\n[BIBLE]\nNames = long\n[document]\ntwoside = no\n")
        self.assertEqual([conf("document", "fontsize"), conf("bible", "names"), conf("document", "twoside")],
                         ["11pt", "long", "no"])
        with self.assertRaises(config.ConfigError):
            self.conf("[bible]\nnames = Long\n")

    def test_old_name(self):
        """Als xml2latex angelegte Einstellungen und .tex-Dateien gelten weiter."""
        (self.dir / "xml2latex.ini").write_text("[text]\nsz = radical\n")
        self.assertEqual(config.Config.load(self.dir)("text", "sz"), "radical")
        self.assertEqual(self.conf("[text]\nsz = aggressive\n")("text", "sz"), "aggressive")
        body = "Text\n"
        old = f"%% Erzeugt von xml2latex aus x.xml\n%% Prüfsumme: {build._hash(body)}\n"
        self.assertTrue(build.is_untouched(old + body))
        self.assertFalse(build.is_untouched(old + body + "von Hand\n"))

    def check(self, body, **k):
        return checker.check(self.root(doc(body, **k)), "x.xml", self.conf())

    def full(self, body, conf=None, **k):
        root = self.root(doc(body, **k))
        conf = conf or self.conf()
        self.assertEqual(checker.check(root, "x.xml", conf), [])
        return writer.write(root, conf).text

    def test_table(self):
        tex = self.full(f'<table cols="l X">{self.ROWS}</table>')
        self.assertIn("\\begin{center}\n\\begin{tabularx}{\\linewidth}{lL}\n\\toprule\n"
                      "\\textbf{a} & \\textbf{b} \\\\\n\\midrule\nc & d \\\\\n\\bottomrule\n\\end{tabularx}\n\\end{center}", tex)

    def test_columns(self):
        """Jede Spalte hat ihre eigene Ausrichtung und Breite."""
        xml = ('<table><column justify="left" heading="A &amp; B"/><column justify="right" heading="r"/><column justify="full"/>'
               '<column justify="center" width="3cm"/><column width="30%" justify="full"/><column width="content" justify="right"/>'
               '<row><cell>a</cell><cell>b</cell><cell>c</cell><cell>d</cell><cell>e</cell><cell>f</cell></row></table>')
        tex = self.full(xml)
        self.assertIn("{LRX>{\\centering\\arraybackslash}p{3cm}p{0.3\\linewidth}r}\n\\toprule\n"
                      "\\textbf{A \\& B} & \\textbf{r} &  &  &  &  \\\\\n\\midrule\na & b", tex)
        self.assertIn("{LXXr}", self.full('<table cols="X J J r"><row><cell/><cell/><cell/><cell/></row></table>'))
        html = Web.html(self, xml)
        for part in ("<thead>\n<tr><th>A &amp; B</th><th style=\"text-align: right\">r</th>", "<td>a</td>",
                     '<td style="text-align: justify">c</td><td style="text-align: center">d</td>',
                     '<col style="width: 3cm"/><col style="width: 30%"/><col/>'):
            self.assertIn(part, html)

    def test_table_environment(self):
        """Die Umgebung ergibt sich aus den Anforderungen."""
        cap, note = "<caption>C</caption>", "<row><cell>x</cell><cell>y<fn>n</fn></cell></row>"
        for attrs, content, inside, env in [
                ('cols="l l"', self.ROWS, "center", "tabular"), ('cols="l X"', self.ROWS, "center", "tabularx"),
                ('cols="l 3cm"', cap + self.ROWS, "table", "tabular"), ("", cap + self.ROWS, "table", "tabularx"),
                ('cols="l l" float="yes"', self.ROWS, "table", "tabular"),
                ('cols="l l" float="no"', cap + self.ROWS, "", "longtable"), ('cols="l X" float="no"', cap + self.ROWS, "", "xltabular"),
                ('cols="l l" split="yes"', self.ROWS, "", "longtable"), ('cols="l X"', self.ROWS * 7, "", "xltabular"),
                ('cols="l X" split="no"', self.ROWS * 7, "center", "tabularx"),
                ('cols="l X" float="yes"', cap + self.ROWS * 7, "table", "tabularx"),
                ('cols="l l"', self.ROWS + note, "", "longtable"), ('cols="l X"', cap + note, "", "xltabular")]:
            tex = self.full(f"<table {attrs}>{content}</table>").split("\\begin{document}")[1]
            self.assertEqual(re.findall(r"\\begin\{(center|table)\}", tex), [inside] * bool(inside), attrs)
            self.assertEqual(re.findall(r"\\begin\{(\w*tabu\w*|longtable)\}", tex), [env], attrs)

    def test_table_options(self):
        def table(attrs, conf=None):
            return self.full(f"<table {attrs}>{self.ROWS}</table>", conf=conf).split("\\begin{document}")[1]
        self.assertIn("\\begin{tabularx}{0.8\\linewidth}{Xp{3cm}}", table('cols="X 3cm" width="80%" justify="full"'))
        self.assertIn("\\cellsmiddle\n\\begin{tabularx}{12cm}{L>{\\raggedright\\arraybackslash}m{3cm}}",
                      table('cols="X 3cm" width="12cm" valign="middle"'))
        self.assertIn("\\begin{center}\n\\renewcommand{\\arraystretch}{1.5}\n", table('cols="l l" spacing="1.5"'))
        self.assertRegex(table('cols="l l" spacing="2" split="yes"'), r"(?s)\\begingroup\n.*\\end\{longtable\}\n\\endgroup")

    def test_table_errors(self):
        for body, message in [
            ("<table><row><cell>a</cell><cell>b</cell></row><row><cell>c</cell></row></table>", "hat 1 Spalten, erwartet sind 2"),
            (f'<table cols="l y">{self.ROWS}</table>', "keine Spaltenart"),
            (f'<table id="t">{self.ROWS}</table>', "braucht eine <caption>"),
            (f'<table cols="l l" width="80%">{self.ROWS}</table>', "braucht eine Spalte mit Umbruch"),
            (f'<table cols="l l"><column/><column/>{self.ROWS}</table>', "nicht in beidem"),
            (f'<table><column/>{self.ROWS}</table>', "hat 2 Spalten, erwartet sind 1"),
            (f'<table><column width="content" justify="full"/><column/>{self.ROWS}</table>', "Spalte mit Umbruch"),
            (f'<table><column width="breit"/><column/>{self.ROWS}</table>', "möglich sind content"),
            (f'<table><column lang="de"/><column/>{self.ROWS}</table>', "in mehreren Sprachen"),
            (f'<table width="breit">{self.ROWS}</table>', "erlaubt sind Maße"),
            (f'<table spacing="0">{self.ROWS}</table>', "Faktor"),
            (f'<table float="yes" split="yes">{self.ROWS}</table>', "nicht zugleich"),
            ('<table float="yes"><row><cell>a<fn>b</fn></cell></row></table>', "kann nicht gleiten"),
            ('<table cols="l"><row><cell>a<br/>b</cell></row></table>', "nicht möglich"),
            ('<table><row><cell lang="de">a</cell></row></table>', "<span>"),
            ('<table><tr><td>a</td></tr></table>', "heißt jetzt <row>"),
            ("<q>a</q>", "heißen jetzt <quote>"),
            ('<table><row heading="yes"><cell>a<fn>b</fn></cell></row><row><cell>c</cell></row></table>', "Kopfzeile"),
            ('<figure src="fehlt.png"/>', "Bild nicht gefunden"),
            ('<figure src="b.png" width="breit"/>', "erlaubt sind Maße"),
            ('<cite key="KEX"/>', "Meinten Sie „KEY“"),
            ('<use name="x"/>', "nicht definiert"),
        ]:
            errors = self.check(body)
            self.assertTrue(errors, body)
            self.assertIn(message, errors[0])

    def test_figure(self):
        tex = self.full('<figure src="b.png" width="50%" id="f"><caption>C</caption></figure><p><ref to="f"/></p>')
        self.assertIn("\\includegraphics[width=0.5\\linewidth]{b.png}\n\\caption{C}\\label{f}", tex)
        self.assertIn("\\figurename~\\ref{f}", tex)

    def test_high_tables_may_break(self):
        row = "<row>" + f"<cell>{'Wort ' * 8}</cell>" * 3 + "</row>"
        self.assertNotIn("\\keeprow", self.full(f'<table cols="X X X" split="no">{row}</table>'))
        for spacing, keep in (("1", True), ("3", False)):
            tex = self.full(f'<table cols="X X X" spacing="{spacing}"><caption>C</caption>{row * 8}</table>')
            self.assertEqual(keep, "begin{table}" in tex or "\\keeprow" in tex, spacing)

    def test_indent_after_br(self):
        self.assertIn("\\\\\n\\null~~b", self.full("a<br/>\u00a0\u00a0b"))

    def test_version_in_index(self):
        self.assertIn("\\idx{ELB@\\biblename{ELB}}", self.full('a<index><version key="ELB"/></index>'))

    def test_paragraphs(self):
        tex = self.full('A\n\n<paragraphs style="indented">B\n\nC</paragraphs>\n\nD')
        self.assertIn("A\n\n\\begingroup\n\\noindent\\setparagraphsindented\nB\n\nC\n\\par\\endgroup\n\nD", tex)
        tex = self.full('<paragraphs style="indented"><list><item>B</item></list></paragraphs>')
        self.assertIn("\\begingroup\n\\setparagraphsindented\n\\begin{itemize}", tex)
        self.assertIn("\\setparagraphsseparated", self.full('<paragraphs style="spaced">B</paragraphs>'))
        # ohne style: die Einstellung [document] paragraphs
        root = self.root(doc('A\n\n<paragraphs lang="de">B\n\nC</paragraphs>'))
        self.assertEqual(checker.check(root, "x.xml"), [])
        for value, command in (("spaced", "separated"), ("indented", "indented")):
            self.assertIn(f"\\setparagraphs{command}\nB\n\nC", writer.write(root, self.config(document_paragraphs=value)).text)

    def test_italic_in_cite(self):
        (self.dir / "literatur.bib").write_text("@book{KEY, title={T}}")
        self.assertIn("\\cite[\\textit{ad loc.} 3]{KEY}", self.full('<cite key="KEY" at="ad loc. 3"/>'))

    def test_color(self):
        self.assertIn("a \\textcolor{blue}{b \\textit{c}}", self.full('a <color name="blue">b <em>c</em></color>'))
        self.assertIn("erlaubt ist red", self.check('<color name="pink">b</color>')[0])

    def test_pdfpages(self):
        (self.dir / "s.pdf").write_bytes(b"")
        tex = self.full('<pdfpages src="s.pdf" pages="1-3, 5" rotate="270"/><pdfpages src="s.pdf"/>')
        self.assertIn("\\includepdf[pages={1-3,5},angle=270]{s.pdf}\n\n\\includepdf[pages={-}]{s.pdf}", tex)
        self.assertIn("\\usepackage{pdfpages}", tex)
        self.assertNotIn("pdfpages", self.full("a"))
        for attrs, message in [('src="s.pdf" pages="1-"', "Bereiche wie"), ('src="t.pdf"', "nicht gefunden"),
                               ('src="b.png"', "nur PDF")]:
            self.assertIn(message, self.check(f"<pdfpages {attrs}/>")[0])

    def test_citations(self):
        tex = self.full('<cite key="KEY" at="S. 1"/><cite key="KEY" note="yes"/><cite key="KEY" show="title"/>'
                        '<back><bibliography/><bibliography keys="K2" title="S"/></back>')
        self.assertIn("\\cite[S. 1]{KEY}\\footcite{KEY}\\citetitle{KEY}", tex)
        self.assertIn("filter=uebrige", tex)
        self.assertIn("\\addtocategory{listeA}{K2}", tex)

    def test_no_bibliography_without_citation(self):
        self.assertNotIn("biblatex", self.full("a"))

    def test_index(self):
        tex = self.full("a<index>Bündnis!bedingtes</index><index>a|b@c</index>")
        self.assertIn("\\idx{Bundnis@Bündnis!bedingtes}", tex)
        self.assertIn("a{\\char124}b{\\char64}c}", tex)

    def test_define(self):
        meta = '<title>T</title><define name="heiden">Heiden</define>'
        tex = self.full('<use name="heiden"/>', meta=meta)
        self.assertIn("\\newcommand{\\heiden}{Heiden}", tex)
        self.assertIn("{\\heiden}", tex)

    def test_phrases_without_define(self):
        """Die zentralen Textbausteine sind in spec.py und mhsdefault.tex dieselben."""
        path = Path(__file__).parent.parent / "texmf" / "tex" / "latex" / "mhspublish" / "mhsdefault.tex"
        english, german = path.read_text().split("\\ifbool{LANG_EN}{%\n    \\provide")[1].split("\n  }{%\n")
        german = german.split("\n}\n")[0]
        for lang, tex in (("en", "\\provide" + english), ("de", german)):
            self.assertEqual(dict(re.findall(r"\\providecommand\{\\(\w+)\}\{([^}]*)\}", tex)), spec.PHRASES[lang])
        self.assertIn("{\\strongno}", self.full('<use name="strongno"/>'))
        errors = checker.check(self.root(doc('<use name="epistle"/>')), "x.xml")
        self.assertIn("nicht definiert (Fassung de)", errors[0])

    def test_phrase_elements(self):
        self.assertEqual(self.body("<strongno>H1330</strongno>, <strongno/>, <heiden/>"),
                         r"{\strongno}~H1330, {\strongno}, {\heiden}")
        self.assertIn(r"\idx{Strong-Nr. H1@{\strongno}~H1}", self.body("a<index><strongno>H1</strongno></index>"))
        self.assertIn(r"\idx{Heiden@{\heiden}}", self.body("a<index><heiden/></index>"))
        errors = checker.check(self.root(doc("<epistle/><index><heiden/></index>")), "x.xml")
        self.assertEqual(len(errors), 1)
        self.assertIn("„epistle“ ist nicht definiert (Fassung de)", errors[0])

    def test_config_global_and_local(self):
        """Das Beispiel aus der README: Die lokale Datei ergänzt die globale Wert für Wert."""
        (self.dir / ".config").mkdir()
        (self.dir / "text").mkdir()
        (self.dir / ".config" / "mhspublish.ini").write_text("[document]\npaper = a5\nfontsize = 11pt\n")
        (self.dir / "text" / "mhspublish.ini").write_text("[document]\nfontsize = 10pt\n")
        with mock.patch.object(Path, "home", return_value=self.dir):
            conf = config.Config.load(self.dir / "text")
        self.assertEqual([conf("document", k) for k in ("paper", "fontsize", "twoside")], ["a5", "10pt", "yes"])

    def test_config(self):
        tex = self.full("a", self.conf("[document]\nfontsize = 11pt # Kommentar\ntwoside = no\n"
                                       "paragraphs = indented\n[text]\nsz = radical\n"))
        for part in ("fontsize=11pt,", "oneside,", "{\\setparagraphsindented}", "\n\\booltrue{SZ_RADIKAL}",
                     "\n%\\booltrue{SZ_NORMAL}"):
            self.assertIn(part, tex)
        for text, message in [("[document]\nfontsise = 11pt", "Meinten Sie „fontsize“"),
                              ("[text]\nsz = x", "erlaubt ist"), ("[foo]\n", "Unbekannter Abschnitt"),
                              ("[html]\nnumbering = 0", "erlaubt ist"), ("[pdf]\nnumbering = nein", "erlaubt ist"),
                              ("[document]\nnumbering = nein", "erlaubt ist")]:
            with self.assertRaises(config.ConfigError) as cm:
                self.conf(text)
            self.assertIn(message, str(cm.exception))


@unittest.skipUnless(shutil.which("latexmk") and shutil.which("pdftotext"), "LaTeX fehlt")
class ProgressTest(unittest.TestCase):
    OUTPUT = (b"Run number 1 of rule 'pdflatex'\n(./buch.tex [1] [2] (./buch_eins.tex [1] Overfull [77] [2{x.map}\n] [3 <./b.png>]) "
              b"(./buch_zwei.tex [4]) )\nOutput written on buch_DE.pdf (6 pages, 1 bytes).\n"
              b"Run number 1 of rule 'makeindex greek.idx'\nRun number 1 of rule 'biber buch_DE'\n"
              b"Run number 2 of rule 'pdflatex'\n(./buch.tex [1] [2] ")

    def shown(self, mode, size):
        out = io.StringIO()
        with mock.patch.object(progress, "current", progress.Progress(out, mode)), \
                mock.patch.object(progress.time, "monotonic", side_effect=itertools.count(0, 1).__next__):
            watch = progress.Latexmk({"buch_eins": "eins", "buch_zwei": "zwei"})
            for i in range(0, len(self.OUTPUT), size):
                watch.feed(self.OUTPUT[i:i + size])
            progress.current.stop()
        return out.getvalue()

    def test_lines(self):
        for size in (1, 7, 10000):          # die Ausgabe kommt in beliebigen Stücken
            text = re.sub(r"nach [0-9:]+", "nach", self.shown("lines", size))
            self.assertEqual(text, "LaTeX, 1. Durchgang … eins … zwei … fertig nach\nLiteraturverzeichnis (biber) … fertig nach\n"
                                   "LaTeX, 2. Durchgang … fertig nach\n")

    def test_live(self):
        text = self.shown("live", 5)
        for part in ("1. Durchgang … eins … Seite 5 ", "zwei … Seite 6 ", "Register greek", "Seite 2 von 6"):
            self.assertIn(part, text)
        self.assertNotIn("Seite 7", text)       # [77] ist keine Seite
        self.assertTrue(text.endswith("\r\x1b[K"))

    def test_silent_when_redirected(self):
        self.assertEqual(progress.Progress(io.StringIO()).mode, "lines" if "compile" in os.environ.get("INSIDE_EMACS", "") else "")
        self.assertEqual(self.shown("", 100), "")


class Bible(Base):
    def test_references(self):
        def refs(s):
            return [(p.book, p.where, p.joined) for p in bible.parse_ref(s)]
        self.assertEqual(refs("Gn 3:17-19"), [("Gn", "(3:17-19)", "")])
        self.assertEqual(refs("1 Kön 3"), [("IKön", "(3:)", "")])
        for s in ("Gn 3:17-19", "1S 16:1", "IICo 3", "Dt 28:18.21; 30:1; 2Kön 4:1"):
            self.assertEqual(refs(s.replace(" ", "")), refs(s))     # Leerzeichen sind entbehrlich
        self.assertEqual(refs("Gn 3:"), [("Gn", "(3:)", "")])
        self.assertEqual(refs("Rm"), [("Rm", "", "")])
        self.assertEqual(refs("Gn 13–14"), [("Gn", "(13-14:)", "")])
        self.assertEqual(refs("Ex 7:26-8:11"), [("Ex", "(7:26)-(8:11)", "")])
        self.assertEqual(refs("IS 3:16b-18a; 4:1ff"), [("IS", "(3:16b-18a)", ""), ("IS", "(4:1ff)", "chapter")])
        self.assertEqual(refs("Dt 28:18.21,25-26; Mt 5:3"), [
            ("Dt", "(28:18)", ""), ("Dt", "(28:21)", "verse"), ("Dt", "(28:25-26)", "verse"), ("Mt", "(5:3)", "book")])
        for wrong in ("", "3:17", "Gn 3,17", "Gn 3:x", "Gn 1:1;", "Gn 3:1-"):
            with self.assertRaises(bible.RefError, msg=wrong):
                refs(wrong)

    def test_hebrew(self):
        # Paare aus vorhandenen Dokumenten, von Hand für cjhebrew eingegeben
        for text, cj in [("עַלְמָה", "`al:mAh"), ("בְּתוּלָה", "b*:tUlAh"), ("דְּבָרִים", "d*:bAriyM"), ("רוּחַ", "rU/a.h"),
                         ("שָׁמוֹעַ", "+sAmO/a`"), ("עָוֹן", "`AwoN"), ("קַוֹּה קִוִּיתִי", "qaw*oh qiw*iytiy"),
                         ("יִשְׂרָאֵל", "yi,s:rA'el"), ("כִּי־טוֹב׃", "k*iy--.tOb;"), ("הַשָּׁמַ֖יִם", "ha+s*AmayiM"),
                         ("בֶּאֱרֹת", "b*E'E:rot"), ("הַקֳּדָשִׁים", "haq*A:dA+siyM"), ("שׁמע", "+sm`")]:
            self.assertEqual(bible.to_cjhebrew(text), cj, text)
            self.assertEqual(bible.to_cjhebrew(bible.from_cjhebrew(cj)), cj)
        with self.assertRaises(ValueError):
            bible.to_cjhebrew("abc")

    def test_cjhebrew_option(self):
        for code, status, text in (("b*:tUlAh", 0, "בְּתוּלָה"), ("--.tOb;", 0, "־טוֹב׃"), ("@", 1, "nicht vorgesehen")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), self.assertRaises(SystemExit) as cm:
                cli.main([f"--cjhebrew={code}"])
            self.assertEqual(cm.exception.code or 0, status)
            self.assertIn(unicodedata.normalize("NFC", text), out.getvalue())

    def test_from_cjhebrew(self):
        for cj, text in [("mlk", "מלך"), ("hAlok: 'a:roN", "הָלֹךְ אֲרֹן"), ("k*Al--b*A,sAr", "כָּל־בָּשָׂר"), ("+sAlwoM", "שָׁלוֹם"),
                         ("m|", "מ"), ("m!l", "םל"), ("'ErE.s", "אֶרֶץ"), ("qaUoh", "קַוֹּה"), ("`am*iym;", "עַמִּים׃"),
                         ("rU/a.h", "רוּחַ"), ("b*at\n  ha", "בַּת הַ")]:
            self.assertEqual(bible.from_cjhebrew(cj), unicodedata.normalize("NFC", text), cj)
        for cj in ("b*:X", "äb", "b%", "b, b"):      # Kommas kann die Schrift nicht
            with self.assertRaises(ValueError):
                bible.from_cjhebrew(cj)

    def test_hebrew_only_cj(self):
        """Ohne hebräische Zeichen entsteht dasselbe wie mit ihnen."""
        text, cj = "דָּבָר", "d*AbAr"
        both, only = (f'<hebrew translit="x">{text}</hebrew>', f'<hebrew cj="{cj}" translit="x"/>')
        self.assertEqual(self.body(only), self.body(both).replace(text, unicodedata.normalize("NFC", text)))
        self.assertIn(unicodedata.normalize("NFC", text), self.body(only))
        self.assertEqual(self.body(f"<index>{only}</index>"), self.body(f"<index>{both}</index>").replace(
            text, unicodedata.normalize("NFC", text)))
        for xml, message in ((only, None), ("<hebrew/>", "ist leer"), ('<hebrew cj="Xb"/>', "nicht vorgesehen"),
                             ('<bible ref="Gn 3" show="vs"/>', "innerhalb eines Kapitels"),
                             ('<bible ref="Gn 2:15-3:19" show="vs"/>', "innerhalb eines Kapitels"),
                             ('<bible ref="Gn 3:16-18" show="vs"/>', None),
                             ('<bible ref="Gn 3:16" show="verse"/>', 'heißt es jetzt show="vs"')):
            found = self.errors(xml)
            self.assertTrue(message in found[0] if message else not found, (xml, found))

    def test_names_setting(self):
        """[bible] names = long: deutsch \\biblerefformat{lang}, englisch \\brfullname."""
        root = self.root(doc('<bible ref="Gn 3:17"/>'))
        tex = writer.write(root, self.config(bible_names="long")).text
        self.assertIn("\\biblerefformat{lang}", tex)
        self.assertIn("\\biblerefstyle{jerusalem}\n  \\brfullname", tex)
        self.assertNotIn("\\brfullname", writer.write(root, self.config()).text)

    def test_commands(self):
        for xml, tex in [
                ('<bible ref="Gn 3:17"/>', r"\ibibleverse{Gn}(3:17)"),
                ('<bible ref="Gn 3:17" index="no"/>', r"\bibleverse{Gn}(3:17)"),
                ('<bible ref="Gn 3:17.19; 4:1" show="vs"/>',
                 r"\ibiblevs{Gn}(3:17){\elemsep}\ibiblevs{Gn}(3:19); \ibiblechvs{Gn}(4:1)"),
                ('<bible ref="Gn 3:16-18" show="chvs"/>', r"\ibiblechvs{Gn}(3:16-18)"),
                ('<bible ref="Gn 3-4" show="ch"/>', r"\ibiblechvs{Gn}(3-4:)"),
                ('<bible ref="Gn 3:16.18; 4:1; Ex 2:15-3:19" show="ch"/>',
                 r"\biblechvs{Gn}(3:)\iibibleverse{Gn}(3:16)\iibibleverse{Gn}(3:18); \biblechvs{Gn}(4:)"
                 r"\iibibleverse{Gn}(4:1); \bibleverse{Ex}(2-3:)\iibibleverse{Ex}(2:15)-(3:19)"),
                ('<bible ref="Gn 3:16" show="ch" index="no"/>', r"\biblechvs{Gn}(3:)"),
                ('<bible ref="Gn 3:17" show="none"/>', r"\iibibleverse{Gn}(3:17)"),
                ('<bible ref="Gn 3:17" name="long"/>',
                 r"{\ifbool{LANG_DE}{\biblerefformat{lang}}{\brfullname}\bibleverse{Gn}(3:17)}\iibibleverse{Gn}(3:17)"),
                ('<bible ref="Gn 3:17" name="short" index="no"/>',
                 r"{\ifbool{LANG_DE}{\biblerefformat{kurz}}{\brabbrvname}\bibleverse{Gn}(3:17)}"),
                ('<yhwh case="dat" article="yes"/><yhwh cap="yes"/>', r"{\jhwhDLA}{\jhwhNU}"),
                ('<version key="ELB" long="yes"/>', r"\mhslongbiblename{ELB}"),
                ('<hebrew translit="x" index="no">דָּבָר</hebrew>', r"\quotehebrew{{\larger[1]\cjRL{d*AbAr}}}{דָּבָר}{x}"),
                ('<hebrew cj="dbr" index="no">דָּבָר</hebrew>', r"\hdhebrew{dbr}"),
                ('<hebrew translit="x" show="translit" index="no">דָּבָר</hebrew>', r"\transliteration{x}"),
                ('<greek translit="logos" index="no">λόγος</greek>', r"\quotegreek{λόγος} \transliteration{logos}"),
                ('<index><greek>λόγος</greek></index>', r"\idxin{greek}{kocor@\quotegreek{λόγος}}")]:
            self.assertTrue(self.tex(xml).rstrip().endswith(tex + "\n\n\\end{document}"), (xml, self.tex(xml)[-300:]))

    def test_verse(self):
        tex = self.tex('<verse ref="Dt 28:12" bible="ELB" showversion="yes"><vn>12</vn> <hl>daß</hl> <quote>a</quote></verse>')
        self.assertIn("\\begin{\\bibleverseformat}\n\\enquote{\\versenumber{12} \\verseemphasis{da{\\szquoted}} "
                      "\\enquote{a}} (\\biblename{ELB}) ---\n\\ibibleverse{Dt}(28:12)\n\\end{\\bibleverseformat}", tex)

    def test_verse_without_version_or_reference(self):
        """showversion="no", showref="no": nichts hinter dem Zitat; die Stelle bleibt im Register.
        Ohne Attribut gilt [bible] showversion = no und showref = yes."""
        for attrs, tex in (
                ('', " ---\n\\ibibleverse{Gn}(1:1)"),
                ('showversion="yes"', " (\\biblename{ELB}) ---\n\\ibibleverse{Gn}(1:1)"),
                ('showversion="no"', " ---\n\\ibibleverse{Gn}(1:1)"),
                ('showversion="yes" showref="no"', " (\\biblename{ELB})\\iibibleverse{Gn}(1:1)"),
                ('showref="no" index="no"', ""),
                ('showversion="no" showref="no"', "\\iibibleverse{Gn}(1:1)"),
                ('showversion="yes" showref="yes"', " (\\biblename{ELB}) ---\n\\ibibleverse{Gn}(1:1)")):
            xml = f'<verse ref="Gn 1:1" bible="ELB" {attrs}>a</verse>'
            self.assertEqual(self.errors(xml), [])
            self.assertIn("\\enquote{a}" + tex + "\n\\end{\\bibleverseformat}", self.tex(xml))

    def test_verse_settings(self):
        """[bible] showversion und showref, auch kurz als y und n; die Attribute weichen davon ab."""
        plain, both = '<verse ref="Gn 1:1" bible="ELB">a</verse>', '<verse ref="Gn 1:1" bible="ELB" showversion="no" showref="yes">a</verse>'
        for yes, no in (("y", "n"), ("yes", "no"), ("Y", "N")):
            (self.dir / config.FILENAME).write_text(f"[BIBLE]\nshowref = {no}\nshowversion = {yes}\n")
            conf = config.Config.load(self.dir)
            self.assertIn("\\enquote{a} (\\biblename{ELB})\\iibibleverse{Gn}(1:1)\n", writer.write(self.root(doc(plain)), conf).text)
            self.assertIn("\\enquote{a} ---\n\\ibibleverse{Gn}(1:1)\n", writer.write(self.root(doc(both)), conf).text)

    def test_no_index_entry_from_table_of_contents(self):
        tex = self.tex('<textunit><title>Zu <bible ref="Gn 1:1"/></title></textunit>')
        self.assertIn(r"\section[Zu \bibleverse{Gn}(1:1)]{Zu \ibibleverse{Gn}(1:1)}", tex)

    def test_words_in_index(self):
        """<hebrew> und <greek> kommen von selbst ins Register, wie mit <index> von Hand und ohne die Umschrift."""
        for tag, word in (("greek", "λόγος"), ("hebrew", "דָּבָר")):
            by_hand = self.body(f"<index><{tag}>{word}</{tag}></index>").strip()
            for attrs in ("", ' translit="x"', ' translit="y" show="translit"', ' index="yes"'):
                self.assertTrue(self.body(f"<{tag}{attrs}>{word}</{tag}>").strip().endswith(by_hand), (tag, attrs))
            self.assertNotIn("\\idxin{", self.body(f'<{tag} index="no">{word}</{tag}>'))
            self.assertIn("\\makeindex{" + tag + "}", self.tex(f"<{tag}>{word}</{tag}>"))
            self.assertNotIn("\\makeindex{" + tag + "}", self.tex(f'<{tag} index="no">{word}</{tag}>'))
            self.assertEqual(by_hand.count("\\idxin{"), 1)
        title = self.tex("<textunit><title>Zu <greek>λόγος</greek></title></textunit>")
        self.assertIn(r"\section[Zu \quotegreek{λόγος}]{Zu \quotegreek{λόγος}\idxin{greek}{kocor@\quotegreek{λόγος}}}", title)
        define = self.tex('<use name="wort"/>', meta='<title>T</title><define name="wort"><greek>λόγος</greek></define>')
        self.assertNotIn("\\idxin{greek}", define)
        for tag, text, word in (("greek", "νομικοί", "νομικός"), ("hebrew", "לְעוֹלָם", "עוֹלָם")):
            by_hand = f"<index><{tag}>{word}</{tag}></index>"
            self.assertEqual(self.body(f'<{tag} translit="x" index="{word}">{text}</{tag}>'),
                             self.body(f'<{tag} translit="x" index="no">{text}</{tag}>{by_hand}'))
            for wrong in ("", "nein", "x" + word, word + "!a"):
                self.assertIn("erlaubt ist no oder ein Wort", self.errors(f'<{tag} index="{wrong}">{text}</{tag}>')[0])
        self.assertIn(self.body("<index><hebrew>מלך</hebrew></index>"), self.body('<hebrew cj="x" index="מלך"/>'))
        self.assertNotIn("!", self.body('<hebrew cj="mlk!">מלך</hebrew>').split("\\idxin{")[1])

    def test_word_registers(self):
        """Eigene Register für Hebräisch und Griechisch, nach dem Alphabet der Sprache sortiert."""
        for words in ("אָב בֵּן מֶלֶךְ מִן רוּחַ שָׁלוֹם תּוֹרָה", "ἀγάπη Βίβλος ζωή ἡμέρα θεός ξένος πνεῦμα φῶς χάρις ψυχή ὥρα"):
            keys = [bible.alphabetical(w) for w in words.split()]
            self.assertEqual(keys, sorted(keys))
        self.assertEqual(bible.alphabetical("Ἄγγελος"), bible.alphabetical("ἄγγελος"))      # groß wie klein
        tex = self.body("a<index><greek>λόγος</greek>!Joh</index><index>Wort!<greek>λόγος</greek></index>"
                        '<index name="general"><greek>λόγος</greek></index>')
        self.assertIn(r"\idxin{greek}{kocor@\quotegreek{λόγος}!Joh}\idx{Wort!logos@\quotegreek{λόγος}}"
                      r"\idx{logos@\quotegreek{λόγος}}", tex)
        tex = self.tex('a<back><printindex name="hebrew"/><printindex name="greek" title="G"/></back>')
        self.assertIn("\\printindex{hebrew}{\\hebrewwordsname}", tex)
        self.assertIn("\\printindex{greek}{G}", tex)

    def test_module_only_when_needed(self):
        self.assertNotIn("bibleref", self.tex("a"))
        self.assertIn("\\input{bibleref}", self.tex("<yhwh/>"))

    def test_errors(self):
        for xml, message in [
                ('<bible ref="Gn 3,17"/>', "Doppelpunkt"),
                ("<p>דבר</p>", "in <hebrew> einschließen"),
                ("<p>λόγος</p>", "in <greek> einschließen"),
                ("<code>λ</code>", "Griechische"),
                ("<hebrew>abc</hebrew>", "kein hebräischer Buchstabe"),
                ("<greek>logos</greek>", "Lateinische"),
                ('<hebrew show="both">דבר</hebrew>', "translit"),
                ('<yhwh article="yes"/>', "case")]:
            errors = self.errors(xml)
            self.assertTrue(errors and message in errors[0], (xml, errors))
        if bible.known_books():
            self.assertIn("Unbekanntes Bibelbuch „Gnn“", self.errors('<bible ref="Gnn 1:1"/>')[0])
        if bible.known_versions():
            self.assertIn("Unbekannte Bibelübersetzung", self.errors('<version key="ELBB"/>')[0])


class Stelle(unittest.TestCase):
    """Getippte Stellen als <bible/>, wie mhspublish-bible in Emacs."""

    def test_normalize(self):
        for text, ref in {"Joh 3,16": "Jn 3:16", "1. Sam 3,16.18; 4,1; Ex 2": "1S 3:16.18; 4:1; Ex 2",
                          "IS 3,1": "1S 3:1", "Is 3,1": "Is 3:1", "Offb 1,1–3": "Rv 1:1-3", "Mt 5,3ff.": "Mt 5:3ff",
                          "Gen 1,1-2,4": "Gn 1:1-2:4", "1.Mose 3, 5": "Gn 3:5", "Lk": "Lk", "Jn 3-4": "Jn 3-4"}.items():
            self.assertEqual(stelle.normalize(text), ref)
        for text in ("", "2-3", "Foo 3", "Mt x", 'Mt 3"'):
            with self.assertRaises(bible.RefError, msg=text):
                stelle.normalize(text)

    def test_element(self):
        self.assertEqual(stelle.element("Mt 1,1"), '<bible ref="Mt 1:1"/>')
        self.assertEqual(stelle.element("Mt 1,1", "vs", False), '<bible ref="Mt 1:1" show="vs" index="no"/>')
        self.assertEqual(stelle.element("Mt 1,1", "none", False), '<bible ref="Mt 1:1" show="none"/>')
        self.assertEqual(stelle.element("Mt 1,1", bold=True), '<strong><bible ref="Mt 1:1"/></strong>')
        self.assertEqual(stelle.element("Mt 1,1", "none", bold=True), '<bible ref="Mt 1:1" show="none"/>')
        self.assertEqual(tuple(stelle.SHOW), spec.ELEMENTS["bible"].attrs["show"])


class Praxis(Base):
    """Was beim Übertragen eines echten Textes gefehlt hat."""

    ROW = "<row><cell>a</cell><cell>b</cell></row>"

    def test_short_tables_stay_together(self):
        for style, row, last in [("booktabs", "a & b \\\\\\keeprow", "a & b \\\\\n"), ("plain", "a & b \\\\\\keeprow", "a & b \\\\\n"),
                                 ("lines", "a & b \\\\\\keepline{2}", "a & b \\\\\\hline\n")]:
            tex = self.body(f'<table cols="l l" style="{style}" float="no"><caption>C</caption>{self.ROW * 3}</table>')
            self.assertEqual((tex.count(row), tex.count(last)), (2, 1), tex)
        self.assertNotIn("\\keeprow", self.body(f"<table>{self.ROW * 13}</table>"))
        self.assertNotIn("\\keeprow", self.body(f"<table>{self.ROW}<row><cell>{'lang ' * 250}</cell><cell/></row></table>"))

    def test_table_without_lines(self):
        tex = self.body(f'<table cols="l l" style="plain"><row heading="yes"><cell>A</cell><cell>B</cell></row>{self.ROW}</table>')
        self.assertNotRegex(tex, r"\\(top|mid|bottom)rule|\\hline")

    def test_plain_list(self):
        self.assertIn("\\begin{itemize}[label={},", self.body('<list type="plain"><item>a</item></list>'))
        self.assertIn("nur bei nummerierten", self.errors('<list type="plain" start="2"><item>a</item></list>')[0])

    def test_long_version_name_in_verse(self):
        root = self.root(doc('<verse ref="Gn 1:1" bible="ELB" showversion="yes">a</verse>'))
        conf = self.config()
        self.assertIn("(\\biblename{ELB})", writer.write(root, conf).text)
        conf._values["bible", "verse_version"] = "long"
        self.assertIn("(\\longbiblename{ELB})", writer.write(root, conf).text)

    def test_long_version_setting(self):
        """[bible] version gilt für jedes <version/>, long="yes"/"no" weicht davon ab."""
        xml = '<version key="ELB"/>|<version key="ELB" long="yes"/>|<version key="ELB" long="no"/>'
        root = self.root(doc(xml))
        conf = self.config()
        self.assertIn(r"\biblename{ELB}|\mhslongbiblename{ELB}|\biblename{ELB}", writer.write(root, conf).text)
        conf._values["bible", "version"] = "long"
        self.assertIn(r"\mhslongbiblename{ELB}|\mhslongbiblename{ELB}|\biblename{ELB}", writer.write(root, conf).text)
        if bible.version_names().get("ELB"):
            html = "\n".join(htmlwriter.write(root, conf, "de", "html", "x.xml").chapters)
            self.assertIn("Elberfelder|Elberfelder|ELB", html)

    def test_version_italic(self):
        """[bible] version_italic gilt für jedes <version/>, italic="yes"/"no" weicht davon ab."""
        xml = '<version key="ELB"/>|<version key="ELB" italic="yes" long="yes"/>|<version key="ELB" italic="no"/>'
        root = self.root(doc(xml))
        conf = self.config()
        self.assertIn(r"\biblename{ELB}|\textit{\mhslongbiblename{ELB}}|\biblename{ELB}", writer.write(root, conf).text)
        conf._values["bible", "version_italic"] = "yes"
        self.assertIn(r"\textit{\biblename{ELB}}|\textit{\mhslongbiblename{ELB}}|\biblename{ELB}",
                      writer.write(root, conf).text)
        html = "\n".join(htmlwriter.write(root, conf, "de", "html", "x.xml").chapters)
        self.assertIn("<em>ELB</em>|<em>", html)

    def test_versions(self):
        """<printversions/>: die verwendeten Übersetzungen, je Sprache nur die aus ihrer Fassung."""
        xml = ('<p><version key="ELB"/></p><p lang="en"><version key="KJV"/></p>'
               '<verse bible="L" lang="de">a</verse><printversions/><printversions align="left"/>')
        root = self.root(doc(xml))
        tex = writer.write(root, self.config()).text
        table = tex[tex.index("\\begin{longtable}"):tex.index("\\end{longtable}")]
        self.assertIn("\\ifbool{LANG_DE}{\n\\textbf{Kürzel} & \\textbf{Übersetzung}", table)
        self.assertIn("\\ifbool{LANG_EN}{\n\\textbf{Abbreviation}", table)
        self.assertLess(table.index("ELB &"), table.index("KJV &"))
        self.assertRegex(table, r"\\ifbool\{LANG_EN\}\{\nKJV & ")
        self.assertRegex(table, r"\\ifbool\{LANG_DE\}\{\nL & ")
        self.assertNotRegex(table, r"\\ifbool\{LANG_\w+\}\{\nELB")
        self.assertIn("\\setlength{\\LTleft}{0pt}", tex)
        for lang, rows in (("de", ["ELB", "L"]), ("en", ["ELB", "KJV"])):
            html = "\n".join(htmlwriter.write(root, self.config(), lang, "html", "x.xml").chapters)
            self.assertEqual(re.findall(r"<tr><td>(\w+)</td>", html), rows * 2, lang)
            self.assertIn('<table style="margin-left: 0"', html)
        self.assertNotIn("longtable", writer.write(self.root(doc("<printversions/>")), self.config()).text)

    def test_versions_title(self):
        """title setzt die Überschrift dazu, eine Ebene unter der umgebenden, ohne Nummer."""
        xml = ('<textunit><title>A</title><version key="ELB"/>'
               '<printversions align="left" title="Bibeln &amp; mehr"/></textunit>')
        root = self.root(doc(xml))
        self.assertEqual(checker.check(root, "x.xml", self.config()), [])
        tex = writer.write(root, self.config()).text
        self.assertIn("\\subsection*{Bibeln \\& mehr}", tex)
        self.assertIn("\\addcontentsline{toc}{subsection}{Bibeln \\& mehr}", tex)
        self.assertLess(tex.index("\\subsection*"), tex.index("\\begin{longtable}"))
        html = "\n".join(htmlwriter.write(root, self.config(), "de", "html", "x.xml").chapters)
        self.assertRegex(html, r'<h3 class="subsection" id="[^"]+">Bibeln &amp; mehr</h3>\s*<div class="wide"><table style="margin-left: 0"')

        # Nur auf Englisch kommt eine Übersetzung vor: auf Deutsch auch keine Überschrift
        root = self.root(doc('<p lang="en"><version key="KJV"/></p><printversions title="Bibeln"/>'))
        self.assertRegex(writer.write(root, self.config()).text, r"\\ifbool\{LANG_EN\}\{\s*\\section\*\{Bibeln\}")
        for lang, found in (("de", False), ("en", True)):
            html = "\n".join(htmlwriter.write(root, self.config(), lang, "html", "x.xml").chapters)
            self.assertEqual("Bibeln" in html, found, lang)
        self.assertNotIn("Bibeln", writer.write(self.root(doc('<printversions title="Bibeln"/>')), self.config()).text)

        for xml, message in [
                ('<list><item><printversions title="B"/></item></list>', "Hier darf keine Überschrift stehen"),
                ('<printversions title="B"/>Text', "„B“"),
                ("<versions/>", "Es heißt jetzt <printversions>")]:
            self.assertIn(message, "\n".join(map(str, checker.check(self.root(doc(xml)), "x.xml", self.config()))))


class Schema(Base):
    LISP = """(progn
      (dolist (f command-line-args-left)
        (with-current-buffer (find-file-noselect f)
          (nxml-mode) (rng-validate-mode 1)
          (while (rng-do-some-validation))
          (princ (format "%s:%s:%d\\n" (file-name-nondirectory f)
                         (and rng-current-schema-file-name (file-name-nondirectory rng-current-schema-file-name))
                         rng-error-count))))
      (setq command-line-args-left nil))"""

    def emacs(self, *files):
        """Fehlerzahl je Datei, wie Emacs sie beim Schreiben anzeigt."""
        if not shutil.which("emacs"):
            self.skipTest("Emacs nicht gefunden")
        init = self.dir / "init.el"
        init.write_text(schema.emacs())
        run = subprocess.run(["emacs", "-Q", "--batch", "-l", init, "--eval", self.LISP, *files],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        found = [line.split(":") for line in run.stdout.splitlines()]
        self.assertEqual({f[1] for f in found}, {schema.RNC.name})
        return {name: int(count) for name, _, count in found}

    def test_up_to_date(self):
        self.assertEqual(schema.RNC.read_text(encoding="utf-8"), schema.rnc(), "python -m mhspublish.schema")
        self.assertEqual(schema.DTD.read_text(encoding="utf-8"), schema.dtd(), "python -m mhspublish.schema")

    def test_dtd(self):
        dtd, home = etree.DTD(str(schema.DTD)), SAMPLE.parent.parent
        for file in [*home.glob("beispiele/**/*.xml"), home / "anleitung/anleitung.xml"]:
            if not file.name.endswith(".run.xml"):
                self.assertTrue(dtd.validate(etree.parse(str(file))), f"{file}: {dtd.error_log}")
        for body in ("<hedding/>", '<list type="x"><item/></list>', "<list>x</list>", "<ref/>", '<em color="red"/>'):
            self.assertFalse(dtd.validate(etree.fromstring(doc(body))), body)

    def test_doctype(self):
        """Ein Dokument mit DOCTYPE ergibt dasselbe wie ohne."""
        path = self.dir / "x.xml"
        text = doc("<textunit><title>A</title>b</textunit>")
        results = []
        for head in ("", f'<!DOCTYPE document SYSTEM "{schema.DTD}">\n'):
            path.write_text(head + text, encoding="utf-8")
            root = reader.read(path)
            self.assertEqual(checker.check(root, path.name), [])
            results.append(writer.write(root, self.config()).text)
        self.assertEqual(*results)

    def test_samples(self):
        home = SAMPLE.parent.parent
        files = [*home.glob("beispiele/**/*.xml"), *home.glob("anleitung/anleitung.xml")]
        counts = self.emacs(*[f for f in files if not f.name.endswith(".run.xml")])
        self.assertEqual(set(counts.values()), {0}, counts)

    FILL = {"index": "no", "id": "a1", "name": "abc", "span": "1", "start": "2", "top": "section", "type": "article",
            "width": "80%", "height": "3cm", "cols": "l X 3cm", "spacing": "1.5"}
    MINIMAL = {"meta": "<title>T</title>", "textunit": "<title>T</title>", "list": "<item/>", "table": "<row/>"}

    def instance(self, tag, inner="", **attrs):
        rule = spec.ELEMENTS[tag]
        attrs = {**{n: (rule.attrs[n] or [self.FILL.get(n, "x")])[0] for n in rule.required}, **attrs}
        if tag == "document":
            inner = inner if "<meta" in inner else "<meta><title>T</title></meta>" + inner
        elif tag == "textunit" and ("title" in attrs or "short" in attrs):      # Attribut statt <title>
            attrs.setdefault("title", "T")
        elif f"<{self.MINIMAL.get(tag, 'x')[1:].split('>')[0].strip('/')}" not in inner:
            inner = self.MINIMAL.get(tag, "") + inner
        return f"<{tag}" + "".join(f' {n}="{v}"' for n, v in attrs.items()) + f">{inner}</{tag}>"

    def test_schema_allows_what_checker_allows(self):
        """Jedes Element mit allen erlaubten Kindern und Attributwerten."""
        shutil.copy(SAMPLE.parent / "artikel" / "beispiel.bib", self.dir / "literatur.bib")
        way = {"document": []}          # kürzester Weg vom Dokument zu jedem Element
        queue = ["document"]
        for tag in queue:
            for child in sorted(spec.ELEMENTS[tag].children - {"include", "term"} - set(way)):
                way[child] = [*way[tag], tag]
                queue.append(child)
        files = []
        dtd = etree.DTD(str(schema.DTD))
        for tag in queue:
            rule = spec.ELEMENTS[tag]
            variants = [self.instance(tag, "".join(self.instance(c) for c in sorted(rule.children - {"include", "term"})))]
            for name, values in rule.attrs.items():
                for value in values or [self.FILL.get(name, "x")]:
                    if (tag, name) == ("item", "term") or (tag, value) == ("list", "terms"):
                        continue
                    extra = {"type": "number"} if tag == "list" and name in ("start", "continue") else {}
                    if name == "bold":
                        variants.append(f'<list type="terms" bold="{value}"><item term="a">b</item></list>')
                        continue
                    variants.append(self.instance(tag, **{name: value}, **extra))
            if tag == "list":
                variants.append('<list type="terms"><item term="a">b</item></list>')
                inner = "".join(self.instance(c) for c in sorted(spec.ELEMENTS["term"].children))
                variants.append(f'<list type="terms"><item>\n<term>{inner}</term> b<p>c</p></item></list>')
                variants.append('<list type="terms"><item><term lang="de">a</term> <term lang="en">b</term></item></list>')
            for i, xml in enumerate(variants):
                for parent in reversed(way[tag]):
                    xml = self.instance(parent, xml)
                path = self.dir / f"{tag}-{i}.xml"
                path.write_text(xml, encoding="utf-8")
                found = [m for m in checker.check(reader.read(path), path.name, config.Config(self.dir))
                         if "nicht erlaubt" in m or "kein Attribut" in m or "erlaubt ist" in m or "Text direkt" in m]
                self.assertEqual(found, [], xml)
                self.assertTrue(dtd.validate(etree.fromstring(xml)), f"{xml}: {dtd.error_log}")
                files.append(path)
        wrong = {name: count for name, count in self.emacs(*files).items() if count}
        self.assertEqual(wrong, {})

    def test_schema_rejects(self):
        files = []
        for i, body in enumerate(["<hedding/>", "<textunit>a</textunit>", '<p only="pfd">x</p>', '<list start="3"><item/></list>',
                                  '<list><item term="a"/></list>', '<list bold="no"><item/></list>', '<list><item><term>a</term></item></list>', '<list type="terms"><item/></list>',
                                  '<list type="terms"><item term="a"><term>b</term></item></list>',
                                  '<list type="terms"><item>x <term>b</term></item></list>', "<table><caption/></table>", "<ref/>", "<list>x</list>",
                                  '<fn>a<fn>b</fn></fn>', '<textunit id="ä"><title/></textunit>',
                                  '<textunit title="A"><title>B</title></textunit>', '<textunit short="A"><title>B</title></textunit>', '<em color="red"/>']):
            files.append(self.dir / f"{i}.xml")
            files[-1].write_text(doc(body), encoding="utf-8")
            self.assertTrue(checker.check(reader.read(files[-1]), "x.xml"), body)
        self.assertNotIn(0, self.emacs(*files).values())


class Manual(Base):
    HOME = SAMPLE.parent.parent / "anleitung"

    def test_readme_lists_settings(self):
        """Die Tabelle in beiden READMEs nennt jede Einstellung mit ihrer Vorgabe."""
        for readme, title in (("README.md", "## Settings"), ("README.de.md", "## Einstellungen")):
            section, found = "", {}
            for line in (self.HOME.parent / readme).read_text(encoding="utf-8").split(title)[1].splitlines():
                m = re.match(r"\| (?:`\[(\w+)\]`)? ?\| `(\w+)` \| (?:`([^`]+)`|–) \|", line)
                if m:
                    section = m[1] or section
                    found[section, m[2]] = m[3] or ""
            self.assertEqual(found, config.Config()._values, readme)

    def test_examples(self):
        """Alle XML-Beispiele der Anleitung sind gültig."""
        self.write_files()
        count = 0
        for el in reader.read(self.HOME / "anleitung.xml").iter("verbatim"):
            xml = el.text.strip()
            if "<" not in xml:
                continue
            count += 1
            xml = xml.removeprefix('<?xml version="1.0" encoding="UTF-8"?>\n')
            if not xml.startswith("<document"):
                xml = doc(xml, 'type="book" top="chapter"')
            self.assertEqual(checker.check(self.root(xml), "x.xml", config.Config.load(self.dir)), [], xml)
        self.assertGreater(count, 20)

    def write_files(self):
        sample = SAMPLE.parent / "artikel"
        shutil.copy(sample / "bild.png", self.dir)
        (self.dir / "scan.pdf").write_bytes(b"")
        shutil.copy(sample / "beispiel.bib", self.dir / "literatur.bib")
        (self.dir / "kapitel").mkdir()
        (self.dir / "kapitel" / "anfang.xml").write_text("<textunit><title>A</title>b</textunit>")

    def test_complete(self):
        """Jedes Element und jede Einstellung kommt in der Anleitung vor."""
        root = reader.read(self.HOME / "anleitung.xml")
        text = "".join(root.itertext())
        self.assertEqual([t for t in spec.ELEMENTS if not re.search(rf"<{t}[\s/>]", text)], [])
        codes = {"".join(c.itertext()) for c in root.iter("code")}
        self.assertEqual([k for keys in config.OPTIONS.values() for k in keys if k not in codes], [])


    def test_help(self):
        """Hilfe (--explain, F1): jedes Element und Attribut erklärt, der Abschnitt der Anleitung stimmt."""
        root = reader.read(self.HOME / "anleitung.xml")
        sections = {"".join(h.find("title").itertext()).strip(): h for h in root.iter("textunit")}

        def own_text(h):        # ohne die Unterabschnitte
            return "".join("".join(c.itertext()) for c in h.iter("code", "verbatim")
                           if not any(a is not h and a.tag == "textunit" for a in c.iterancestors()
                                      if h in a.iterancestors() or a is h))
        for name, el in spec.ELEMENTS.items():
            self.assertIn(name, hilfe.ELEMENTS)
            for attr in el.attrs:
                self.assertTrue(f"{name}.{attr}" in hilfe.ATTRIBUTES or attr in hilfe.ATTRIBUTES, f"{name}@{attr}")
            self.assertIn(hilfe.SECTIONS[name], sections, name)
            self.assertRegex(own_text(sections[hilfe.SECTIONS[name]]), rf"<{name}[\s/>]", name)
            text = hilfe.explain(name)          # auch: alle Einstellungen gibt es
            self.assertIn(hilfe.ELEMENTS[name], text)
        self.assertEqual(set(hilfe.ELEMENTS), set(spec.ELEMENTS))
        text = hilfe.explain("<bible@name")
        self.assertIn(" → name (short, long): long:", text)
        self.assertIn("[bible] names = short (short, long)", text)
        self.assertNotIn("only", hilfe.explain("document"))
        with self.assertRaises(ValueError):
            hilfe.explain("foo")

    def test_cheat_sheet(self):
        """Spickzettel: Jedes Element kommt vor, die Beispiele rechts sind gültig und ergeben das LaTeX links."""
        sheet = reader.read(self.HOME.parent / "spickzettel" / "spickzettel.xml")
        text = "".join(sheet.itertext())
        self.assertEqual([t for t in spec.ELEMENTS if not re.search(rf"<{t}[\s/>]", text)], [])

        def lines(cell):
            return "".join("\n" if x.tag == "br" else (x.text or "") + "".join(lines(c) + (c.tail or "") for c in x)
                           for x in [cell]).strip() if cell.tag != "br" else "\n"

        parts, expected = {"meta": [], "front": [], "body": [], "headings": [], "back": []}, []
        rows = [r for t in sheet.iter("table") if lines(t.find("row/cell")) == "LaTeX" for r in t.iter("row")]
        for row in rows:
            if row.get("heading") == "yes":
                continue
            latex, xml = (lines(c) for c in row.findall("cell")[:2])
            expected += [line for line in latex.split("\n") if "\\" in line]
            if xml and "…" not in xml and not xml.startswith("<document"):
                tag = (re.match(r"<(\w+)", xml) or [None, None])[1]
                part = {"meta": "meta", "preamble": "front", "front": "front", "back": "back",
                        "textunit": "headings", "include": "headings"}.get(tag, "body")      # Text nur vor Unterkapiteln
                parts[part].append(xml.removeprefix("<meta>").removesuffix("</meta>") if part == "meta" else xml)
        # Die Beispiele mit lang="en" machen das Dokument zweisprachig; diese Bausteine gibt es nur deutsch
        parts["meta"] += [f'<define name="{name}" lang="en">x</define>' for name, text in spec.PHRASES["de"].items()
                          if name not in spec.PHRASES["en"]]
        self.write_files()
        root = self.root(f'<document type="book" lang="de"><meta>{"".join(parts["meta"])}</meta>{"".join(parts["front"])}'
                         f'<textunit><title>Teil</title>{"".join(parts["body"] + parts["headings"])}</textunit>{"".join(parts["back"])}</document>')
        conf = config.Config.load(self.dir)
        self.assertEqual(checker.check(root, "x.xml", conf), [])
        tex = " ".join(writer.write(root, conf).text.split())
        wanted = [w for line in expected
                  for w in (re.findall(r"\\[A-Za-z]+", line) if "…" in line else [" ".join(line.split())])]
        self.assertGreater(len(wanted), 80)
        self.assertEqual([w for w in wanted if w not in tex], [])


class Web(Base):
    """Der direkte Weg vom XML zu HTML und EPUB."""

    def html(self, body, target="html", lang="de", conf=None, **k):
        root = self.root(doc(body, **k))
        conf = conf or self.config()
        self.assertEqual(checker.check(root, "x.xml", conf), [])
        self.out = htmlwriter.write(root, conf, lang, target, "x.xml")
        html = "\n".join(self.out.chapters)
        etree.fromstring(f'<body xmlns:epub="e">{html}</body>')      # wohlgeformt
        return html.split("</header>")[1].strip()

    def test_every_element_has_a_handler(self):
        for name in spec.INLINE | spec.BLOCKS | {"textunit", "include", "bibliography", "printindex"}:
            self.assertTrue(hasattr(htmlwriter._Writer, "_el_" + name) or name in htmlwriter._SIMPLE
                            or name in htmlwriter._SPANS, name)

    def test_text(self):
        for xml, html in [
                ("a\n  b\n\n c", "<p>a b</p>\n<p>c</p>"),
                ("a - b -- c --- d 14:00-15:00 E-Mail", "<p>a – b – c — d 14:00-15:00 E-Mail</p>"),
                ("a <hyphen/> b", "<p>a - b</p>"), ("z.<thin/>B.", "<p>z.\u202fB.</p>"), ("a<ellipsis/>", "<p>a…</p>"), ("a... <code>b...</code>", "<p>a… <code>b...</code></p>"),
                ("a--b '&lt;&amp;'", "<p>a–b ’&lt;&amp;’</p>"),
                ("<code>--x '</code>", "<p><code>--x '</code></p>"),
                ("<quote>a <quote>b</quote></quote>", "<p>„a ‚b‘“</p>"),
                ("<p>a<list><item>b</item></list>c</p>", "<p>a</p>\n<ul>\n<li>b</li>\n</ul>\n<p>c</p>"),
                ("<num>1234567,5</num>", "<p>1\u202f234\u202f567.5</p>"),
                ('<p only="pdf">a</p><p only="epub">b</p>', "<p>b</p>"),
                ('<p lang="en">a</p><p lang="de">b</p>', "<p>b</p>"),
                ("<verbatim>\n  a &lt; b\n\n c\n </verbatim>", "<pre>  a &lt; b\n\n c</pre>"),
                (r"<tex>\vspace{1cm}</tex>a", "<p>a</p>"),
                ('<list type="terms"><item term="a">b</item></list>', "<dl>\n<dt>a</dt>\n<dd>b</dd>\n</dl>"),
                ('<list type="terms"><item>\n <term><quote>a</quote> <em>x</em></term>\n b</item></list>',
                 "<dl>\n<dt>„a“ <em>x</em></dt>\n<dd>b</dd>\n</dl>"),
                ('<list type="terms" bold="no"><item term="a">b</item></list>',
                 '<dl class="light">\n<dt>a</dt>\n<dd>b</dd>\n</dl>')]:
            self.assertEqual(self.html(xml), html)
        self.assertEqual(self.html("<quote>a</quote>", lang="en", attrs='type="article" lang="en"'), "<p>“a”</p>")

    def test_quotes_in_foreign(self):
        xml = '<quote>a <foreign language="%s">b <quote>c</quote></foreign></quote> <foreign language="%s"><quote>d</quote></foreign>'
        for lang, inner, outer in (("en", "‘c’", "“d”"), ("fr", "“c”", "«\u00a0d\u00a0»"), ("de", "‚c‘", "„d“"), ("la", "‚c‘", "„d“")):
            html = re.sub("</?(span|p)[^>]*>", "", self.html(xml % (lang, lang)))
            self.assertEqual(html, f"„a b {inner}“ {outer}")
        english = self.html(xml % ("de", "de"), lang="en", attrs='type="article" lang="en"')
        self.assertEqual(re.sub("</?(span|p)[^>]*>", "", english), "“a b ‚c‘” „d“")

    def test_phrases(self):
        self.assertEqual(self.html('<use name="strongno"/>'), "<p>Strong-Nr.</p>")
        self.assertEqual(self.html('<use name="strongno"/>', lang="en", attrs='type="article" lang="en"'), "<p>Strong’s no.</p>")
        self.assertEqual(self.html('<use name="heiden"/>', meta='<title>T</title><define name="heiden">Nationen</define>'),
                         "<p>Nationen</p>")
        self.assertEqual(self.html("<strongno>H1330</strongno> <adloc/>"), "<p>Strong-Nr.\u00a0H1330 zur Stelle</p>")
        self.assertEqual(self.html("<strongno>H1330</strongno> <Epistle/>", lang="en", attrs='type="article" lang="en"'),
                         "<p>Strong’s no.\u00a0H1330 Epistle</p>")
        self.assertEqual(self.html("<heiden/>", meta='<title>T</title><define name="heiden">Nationen</define>'),
                         "<p>Nationen</p>")

    def test_sz(self):
        for mode, html in (("normal", "Maß „Maß“"), ("aggressive", "Mass „Maß“"), ("radical", "Mass „Mass“")):
            self.assertEqual(self.html("Maß <quote>Maß</quote>", conf=self.config(text_sz=mode)), f"<p>{html}</p>")

    def test_numbering_off(self):
        """numbering = no in [pdf], [epub], [html]: dort ohne Nummern, Verweise zeigen den Titel."""
        xml = ('<textunit id="a"><title>A</title><ref to="b"/> <ref to="b" show="number"/></textunit>'
               '<textunit id="b"><title>B</title></textunit>')
        for section, target, numbered in (("html", "html", False), ("epub", "epub", False), ("html", "epub", True),
                                          ("pdf", "html", True), ("epub", "html", True)):
            html = self.html(xml, target=target, conf=self.config(**{f"{section}_numbering": "no"}))
            headings = [htmlwriter.plain(h) for h in re.findall(r"<h2[^>]*>(.*?)</h2>", html)]
            self.assertEqual(headings, ["1 A", "2 B"] if numbered else ["A", "B"], (section, target))
            self.assertIn('#b">2 <em>B</em>' if numbered else '#b"><em>B</em>', html)
        root = self.root(doc(xml))
        for section, numbered in (("pdf", False), ("epub", True), ("html", True)):
            tex = writer.write(root, self.config(**{f"{section}_numbering": "no"})).text
            self.assertEqual("\\section*{A}" in tex, not numbered)
            self.assertIn("\\fullref{b}" if numbered else "\\titleref{b} \\titleref{b}", tex)
            self.assertEqual("\\addcontentsline{toc}{section}{B}" in tex, not numbered)

    def test_numbering_document(self):
        """[document] numbering = no gilt für alle Formate; der Abschnitt des Formats hat Vorrang."""
        conf = self.config(document_numbering="no")
        self.assertEqual([conf.numbered(t) for t in ("pdf", "epub", "html")], [False] * 3)
        conf = self.config(document_numbering="no", epub_numbering="yes")
        self.assertEqual([conf.numbered(t) for t in ("pdf", "epub", "html")], [False, True, False])
        conf = self.config(html_numbering="no")
        self.assertEqual([conf.numbered(t) for t in ("pdf", "epub", "html")], [True, True, False])
        self.assertIn("\\section*{A}", writer.write(self.root(doc('<textunit><title>A</title></textunit>')),
                                                     self.config(document_numbering="no")).text)

    def test_numbers_as_in_the_pdf(self):
        h = "<textunit{}><title>{}</title>{}</textunit>".format
        html = self.html("<front>" + h("", "V", h("", "VS", "")) + "</front>" + h("", "A", h("", "B", "x"))
                         + h(' numbered="no"', "C", "") + h("", "D", h("", "E", h("", "F", h("", "G", ""))))
                         + "<back>" + h("", "N", h("", "NS", "")) + "</back>", attrs='type="book" top="chapter"')
        found = [htmlwriter.plain(m) for m in re.findall(r"<h\d.*?</h\d>", html)]
        self.assertEqual(found, ["V", "1 VS", "1 A", "1.1 B", "C", "2 D", "2.1 E", "2.1.1 F", "G", "N", "1 NS"])

    def test_references(self):
        xml = ('<textunit id="a"><title>T<fn>n</fn></title><ref to="b"/>, <ref to="b" show="number"/>, <ref to="t"/>, '
               '<ref to="x"/>, <ref to="b">c</ref><table id="t"><caption>C</caption><row><cell>z</cell></row></table></textunit>'
               '<textunit id="b"><title>U</title><anchor id="x"/></textunit>')
        html = self.html(xml)
        for part in ('<a class="ref" href="#b">2 <em>U</em></a>, <a class="ref" href="#b">2</a>',
                     'href="#t">Tabelle\u00a01</a>, <a class="ref" href="#x">2 <em>U</em></a>', 'href="#b">c</a>',
                     '<table class="booktabs" id="t">\n<caption>Tabelle 1: C</caption>'):
            self.assertIn(part, html)
        self.assertEqual([text for _, text, _ in self.out.toc], ["1 T", "2 U"])

    def test_footnotes(self):
        xml = "<em>a<fn>n</fn>.</em> b"
        self.assertIn('data-note="n">1</a>.</em> b</p>', self.html(xml))
        self.assertIn('<div class="footnote" id="fn-1"><p><a class="back" href="#fnref-1">1</a> n</p></div>', self.html(xml))
        # im EPUB gleich nach dem Wort; offene Auszeichnungen werden geschlossen
        self.assertEqual(self.html("<em>a<fn>n</fn>. b</em>", "epub"),
                         '<p><em>a.</em></p>\n<div class="note" id="fn-1"><p>n</p></div>\n<p><em> b</em></p>')
        html = self.html(xml, "epub", conf=self.config(ebook_footnotes="end"))
        self.assertIn('<aside class="footnote" id="fn-1" epub:type="footnote">', html)
        html = self.html("<textunit><title>T<fn>n</fn></title>x</textunit>", "epub")
        self.assertIn('T</h2>\n<div class="note"', html)

    def test_lists(self):
        item = "<item>a</item>"
        html = self.html(f'<list type="number" start="3">{item * 2}</list>b<list type="number" continue="yes">{item}</list>'
                         f'<list type="alpha">{item}</list>')
        for part in ('<ol start="3">', '<ol start="5">', '<ol type="a">'):
            self.assertIn(part, html)

    def test_table(self):
        html = self.html('<table cols="l R 3cm"><row heading="yes"><cell>a</cell><cell span="2">b</cell></row>'
                         '<row><cell>c</cell><cell>d</cell><cell>e\n\nf</cell></row></table>')
        for part in ('<col/><col/><col style="width: 3cm"/>', '<thead>\n<tr><th>a</th><th colspan="2">b</th></tr>\n</thead>',
                     '<td style="text-align: right">d</td><td><p>e</p>\n<p>f</p></td>'):
            self.assertIn(part, html)

    def test_table_options(self):
        html = self.html('<table cols="r X" width="80%" justify="full" valign="middle" spacing="1.5"><row><cell>25 cm</cell><cell>b</cell></row></table>')
        self.assertIn('<table class="booktabs middle" style="width: 80%">', html)
        self.assertIn('<td style="text-align: right; padding-top: 0.6em; padding-bottom: 0.6em; white-space: nowrap">25 cm', html)
        self.assertIn('<td style="text-align: justify; padding', html)

    def test_bible_names(self):
        """name an <bible> geht vor [bible] names, auch im Englischen."""
        en = dict(lang="en", attrs='type="article" lang="en"')
        self.assertEqual(self.html('<bible ref="Mt 5:3; 3Jn 2" name="long"/>', **en), "<p>Matthew\u00a05:3; 3\u00a0John\u00a02</p>")
        self.assertEqual(self.html('<bible ref="Mt 5:3"/>', conf=self.config(bible_names="long"), **en), "<p>Matthew\u00a05:3</p>")
        self.assertEqual(self.html('<bible ref="Mt 5:3" name="short"/>', conf=self.config(bible_names="long")),
                         "<p>Mt\u00a05,3</p>")

    def test_bible(self):
        for xml, html in [
                ('<bible ref="1S 3:17.19; 4:1; Ex 7:26-8:11; Gn 3"/>',
                 "1 Sam 3,17.<wbr/>19; 4,1; Ex 7,26–8,11; Gen 3"),
                ('<bible ref="Gn 3:17" show="vs"/>', "17"),
                ('<bible ref="Gn 3:16-18" show="chvs"/>', "3,16–18"), ('<bible ref="Gn 3-4" show="ch"/>', "3–4"),
                ('<bible ref="Gn 3:16.18; 4:1; Ex 2:15-3:19" show="ch"/>', "3; 4; Ex 2–3"),
                ('<bible ref="Gn 3:16.18"/>', "Gen 3,16.<wbr/>18"), ('<bible ref="Gn 3:17" show="none"/>', ""),
                ('<bible ref="Mt 5:3; 1Cor 13:1" name="long"/>', "Matthäus 5,3; 1. Korinther 13,1"),
                ('<yhwh case="gen"/>', "Jahwes"),
                ('<hebrew translit="x">דבר</hebrew>',
                 '<span class="hebrew" lang="he" dir="rtl">דבר</span> <span class="transliteration">x</span>')]:
            self.assertEqual(self.html(xml).replace("\u00a0", " "), f"<p>{html}</p>" if html else "")
        if bible.known_books():
            self.assertEqual(self.html('<bible ref="Gn 3:1"/>', conf=self.config(bible_names="long")),
                             "<p>Genesis\u00a03,1</p>")
        html = self.html('<verse ref="Dt 28:12" bible="ELB" showversion="yes"><vn>12</vn> <quote>a</quote></verse>')
        self.assertEqual(html.replace("\u00a0", " "), '<blockquote class="verse"><p>„<span class="versenumber">12</span> ‚a‘“'
                         " (ELB) — Dtn 28,12</p></blockquote>")
        for attrs, rest in (("", " — Gen 1,1"), ('showversion="yes" showref="no"', " (ELB)"),
                            ('showversion="no" showref="no"', ""), ('showversion="yes" showref="yes"', " (ELB) — Gen 1,1")):
            html = self.html(f'<verse ref="Gn 1:1" bible="ELB" {attrs}>a</verse>')
            self.assertEqual(html.replace("\u00a0", " "), f'<blockquote class="verse"><p>„a“{rest}</p></blockquote>')

    def test_paragraphs(self):
        html = self.html('A\n\n<paragraphs style="indented">B\n\nC\n\n<textunit><title>T</title>E\n\nF</textunit>'
                         '</paragraphs><textunit><title>U</title>G\n\nH</textunit>')
        for part in ("<p>A</p>\n<p class=\"tight\">B</p>\n<p class=\"indented\">C</p>",
                     "<p class=\"tight\">E</p>\n<p class=\"indented\">F</p>", "<p>G</p>\n<p>H</p>"):
            self.assertIn(part, html)
        self.assertNotIn("\ue005", html)
        # ohne style: die Einstellung [document] paragraphs
        html = self.html('A\n\n<paragraphs>B\n\nC</paragraphs>', conf=self.config(document_paragraphs="indented"))
        self.assertIn('<p class="tight">B</p>\n<p class="indented">C</p>', html)
        self.assertIn("<p>B</p>\n<p>C</p>", self.html('A\n\n<paragraphs>B\n\nC</paragraphs>'))

    def test_italic_in_cite(self):
        (self.dir / "literatur.bib").write_text("@book{KEY, title={T}}")
        self.assertIn(", <em>ad loc.</em> 3", self.html('<cite key="KEY" at="ad loc. 3"/>'))

    def test_literature(self):
        (self.dir / "a.bib").write_text("@book{K-1,\n author={Alt, A. and Neu, B.}, title={T \\& U}, shorttitle={S},\n"
                                        " location={Bern}, year={1999}}\n@misc{K2, title={W}}\n@book{K3, editor={Zeh, Z.}, title={X}}\n")
        conf = self.config(literature_file="a.bib")
        html = self.html('<cite key="K-1" at="5"/>, <cite key="K-1" at="5-7"/>, <cite key="K2" show="title"/>'
                         '<back><bibliography also="K3"/><bibliography keys="K2" title="Netz"/></back>', conf=conf)
        for part in ('<span class="smallcaps">Alt/Neu</span>: S</a>, S.\u00a05, ', "S.\u00a05–7",
                     'id="lit-K-1"><strong>Alt, A./Neu, B.</strong>: T &amp; U. Bern, 1999.</p>',
                     "<strong>Zeh, Z. (Hrsg.)</strong>: X.", 'Netz</h2>\n<p class="literature" id="lit-K2">W.</p>'):
            self.assertIn(part, html)
        self.assertEqual(html.count('id="lit-'), 3)
        html = self.html('<cite key="K-1" at="5-7"/><back><bibliography also="K3"/></back>', conf=conf, lang="en",
                         attrs='type="article" lang="en"')
        self.assertIn("pp.\u00a05–7", html)
        self.assertIn("(ed.)", html)
        self.assertIn("Bibliography</h2>", html)

    def test_math(self):
        self.assertEqual(formula.html(r"\frac{1}{2}\cdot a_{12} \%"), "1/2·<i>a</i><sub>12</sub>%")
        self.assertIsNone(formula.html(r"\begin{matrix}a\end{matrix}"))
        self.html(r"<math>\begin{matrix}a\end{matrix}</math>")
        self.assertIn("zu schwierig", self.out.notes[0])
        self.html(r"<tex>\fbox{a}</tex>")
        self.assertIn("<tex> fehlt", self.out.notes[0])

    def test_simple_tex(self):
        for tex, html in [
                (r"z.\,B.", "z.\u202fB."), (r"\textbf{a\,b} \emph{c}", "<strong>a\u202fb</strong> <em>c</em>"),
                (r"5~\% -- \ldots{} \&amp; &lt;", "5\u00a0% – … &amp; &lt;"), ("$a^2$", "<i>a</i><sup>2</sup>"),
                (r"{\LaTeX}", None), (r"\LaTeX{} x", "LaTeX x"), (r"\strongno{} 5", "Strong-Nr. 5"), (r"\foo{a}", None),
                (r"a\\b", None), (r"\vspace{1cm}", None), ("a &amp; b", None)]:
            self.assertEqual(self.html(f"x<tex>{tex}</tex>y"), f"<p>x{html or ''}y</p>", tex)

    def test_index_heading_disappears(self):
        self.assertNotIn("Register", self.html('a<index>b</index><back><textunit><title>Register</title><printindex/></textunit></back>'))

    def epub(self, path):
        """Prüft Aufbau, Verzeichnis und alle Verweise; gibt die Seiten zurück."""
        z = zipfile.ZipFile(path)
        first = z.infolist()[0]
        self.assertEqual((first.filename, first.compress_type), ("mimetype", zipfile.ZIP_STORED))
        files = {n.removeprefix("EPUB/"): z.read(n) for n in z.namelist() if n.startswith("EPUB/")}
        opf = etree.fromstring(files.pop("buch.opf"))
        items = {i.get("href"): i.get("id") for i in opf.iter("{*}item")}
        self.assertEqual(set(items), set(files))
        self.assertLessEqual({i.get("idref") for i in opf.iter("{*}itemref")}, set(items.values()))
        pages = {n: etree.fromstring(data) for n, data in files.items() if n.endswith((".xhtml", ".ncx"))}
        ids = {n: [e.get("id") for e in page.iter() if e.get("id")] for n, page in pages.items()}
        for name, page in pages.items():
            self.assertEqual(len(ids[name]), len(set(ids[name])))
            for el in page.iter("{*}a", "{*}img", "{*}content"):
                target, _, ident = (el.get("href") or el.get("src")).partition("#")
                if ":" not in target:
                    self.assertIn(target or name, files)
                    if ident:
                        self.assertIn(ident, ids[target or name])
        return files

    def test_epub(self):
        (self.dir / "cover.png").write_bytes(b"x")
        (self.dir / "eigen.css").write_text("p { color: red; }")
        (self.dir / "b.png").write_bytes(b"bild")
        conf = self.config(ebook_cover="cover.png", ebook_css="eigen.css")
        self.html('<textunit id="a"><title>A &amp; B</title><ref to="c"/><textunit><title>S</title>x</textunit></textunit>'
                  '<textunit id="c"><title>C</title><ref to="a"/><figure src="b.png"/><figure src="b.png"/></textunit>',
                  "epub", conf=conf, attrs='type="book" top="chapter"',
                  meta="<title>T &amp; U</title><author>N</author><keywords>eins, zwei</keywords>")
        self.assertEqual(len(self.out.chapters), 3)
        path = self.dir / "x.epub"
        htmlwriter.write_epub(self.out, conf, "de", path)
        files = self.epub(path)
        self.assertEqual(files["bild1.png"], b"bild")
        self.assertIn(b"color: red", files["buch.css"])
        self.assertIn(b'href="text003.xhtml#c"', files["text002.xhtml"])
        nav = etree.fromstring(files["nav.xhtml"])
        self.assertEqual([a.text for a in nav.iterfind(".//{*}nav/{*}ol/{*}li/{*}ol/{*}li/{*}a")], ["1.1 S"])
        with self.assertRaises(config.ConfigError):
            htmlwriter.write_epub(self.out, self.config(ebook_cover="fehlt.png"), "de", path)

    def test_samples(self):
        home = SAMPLE.parent.parent
        for file in [*home.glob("beispiele/**/beispiel_*.xml"), home / "anleitung/anleitung.xml", *home.glob("praxistest/Z*.xml")]:
            if file.name.endswith(".run.xml"):
                continue
            root, conf = reader.read(file), config.Config.load(file.parent)
            if any(el.get("key") for el in root.iter("cite")) and not all(conf.find(f) for f in conf.bib_files()):
                continue
            for lang in spec.doc_langs(root):
                out = htmlwriter.write(root, conf, lang, "epub", file.name)
                htmlwriter.write_epub(out, conf, lang, self.dir / "x.epub")
                self.epub(self.dir / "x.epub")
                page = htmlwriter.page(htmlwriter.write(root, conf, lang, "html", file.name), conf, lang)
                self.assertNotRegex(page, "[\ue000-\ue0ff]")

    def test_old_latex(self):
        """Der Weg von LaTeX2Ebook: Das Ergebnis ist seit der Übernahme unverändert."""
        data = Path(__file__).parent / "daten"
        (self.dir / "übersetzungen.tex").write_text("\\DeclareBibleName{ELB}{Elberfelder}\n")
        shutil.copy(data / "alt.tex", self.dir)
        (self.dir / "alt.ini").write_text(f"[PATHS]\nInputDirectory = {self.dir}\nInputFile = alt.tex\n"
                                          f"Translations = {self.dir}/übersetzungen.tex\n[GENERAL]\nTarget = html\n")
        run = Pdf.run_cli
        self.assertEqual(run(self, self.dir / "alt.ini"), (0, "alt_DE.html geschrieben.\n"))
        html = (self.dir / "L2E" / "alt_DE.html").read_text()
        self.assertEqual(html[html.index("  <body"):], (data / "alt_DE.html").read_text())
        self.assertEqual(run(self, self.dir / "alt.ini", "--epub", "--lang", "en")[0], 0)
        self.epub(self.dir / "L2E" / "alt_EN.epub")
        code, out = run(self, self.dir / "alt.tex", "--epub", "--html")
        self.assertEqual((code, out), (0, "alt_DE.html geschrieben.\nalt_DE.epub geschrieben.\n"))
        self.assertIn("bitte --epub oder --html", run(self, self.dir / "alt.tex")[1])


class Include(Base):
    def write(self, name, text):
        path = self.dir / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read_errors(self, xml):
        with self.assertRaises(reader.XmlError) as cm:
            self.root(xml)
        return cm.exception.messages

    def test_parts(self):
        self.write("k/eins.xml", '<textunit><title>E</title><include src="innen.xml"/></textunit>')
        self.write("k/innen.xml", "<textunit><title>I</title>x</textunit>")
        xml = doc('<include src="k/eins.xml"/>', 'type="book" top="chapter"')
        out = writer.write(self.root(xml), self.config(), "buch", "buch.xml")
        self.assertEqual([(f.name, f.source) for f in out.files], [("buch", "buch.xml"), ("buch_eins", "k/eins.xml")])
        self.assertIn("%%%TEIL buch_eins\n\\include{buch_eins}", out.text)
        self.assertIn("\\chapter{E}\n\n\\section{I}\n\nx", out.files[1].text)
        self.assertIn(("k/innen.xml", 1), out.files[1].mapping.values())

    def test_part_below_chapter(self):
        self.write("a.xml", "<block><textunit><title>E</title>x</textunit></block>")
        body = '<textunit><title>K</title><include src="a.xml" {}/></textunit>'
        book = 'type="book" top="chapter"'
        out = writer.write(self.root(doc(body.format('part="yes"'), book)), self.config(), "buch")
        self.assertIn("\\include{buch_a}", out.text)
        self.assertIn("\\section{E}", out.files[1].text)
        self.assertEqual(self.errors(body.format('part="yes"'), book), [])
        self.assertEqual(len(writer.write(self.root(doc('<include src="a.xml" part="no"/>', book)), self.config()).files), 1)
        self.assertIn('part="yes" ist hier nicht', self.errors(body.format('part="yes" lang="de"'), book)[0])

    def test_inline(self):
        self.write("a.xml", "<textunit><title>E</title>x</textunit>")
        for body, attrs in [('<include src="a.xml"/>', 'type="article"'),
                            ('<include src="a.xml" lang="de"/>', 'type="book" top="chapter"'),
                            ('<textunit><title>K</title><include src="a.xml"/></textunit>', 'type="book" top="chapter"')]:
            out = writer.write(self.root(doc(body, attrs)), self.config())
            self.assertEqual(len(out.files), 1)
            self.assertIn("{E}", out.text)

    def test_errors(self):
        self.write("a.xml", '<textunit><title>A</title>\n<include src="a.xml"/></textunit>')
        self.write("b.xml", "<document/>")
        self.write("c.xml", "<textunit>\n&</textunit>")
        self.write("d.xml", "<textunit><title>A</title>\n<emm/></textunit>")
        self.assertIn("a.xml:2: a.xml bindet sich selbst ein", self.read_errors(doc('<include src="a.xml"/>'))[0])
        self.assertIn("b.xml:1: Eine eingebundene Datei", self.read_errors(doc('<include src="b.xml"/>'))[0])
        self.assertIn("c.xml:2: ", self.read_errors(doc('<include src="c.xml"/>'))[0])
        self.assertIn("Datei nicht gefunden: e.xml", self.read_errors(doc('<include src="e.xml"/>'))[0])
        self.assertIn("d.xml:2: Unbekanntes Element <emm>", self.errors('<include src="d.xml"/>')[0])

    def test_same_name_twice(self):
        for name in ("k/a.xml", "l/a.xml"):
            self.write(name, "<textunit><title>E</title>x</textunit>")
        errors = self.errors('<include src="k/a.xml"/><include src="l/a.xml"/>', 'type="book"')
        self.assertIn("dieselbe .tex-Datei", errors[0])

    def test_part_named_after_document(self):
        self.assertEqual("buch_eins", build.part_name("buch", Path("eins.xml")))
        self.assertEqual("buch_eins", build.part_name("buch", Path("k/buch_eins.xml")))
        self.assertEqual("buch_buchung", build.part_name("buch", Path("buchung.xml")))
        for name in ("a.xml", "x_a.xml"):       # das Dokument heißt x.xml
            self.write(name, "<textunit><title>E</title>x</textunit>")
        self.assertIn("dieselbe .tex-Datei", self.errors('<include src="a.xml"/><include src="x_a.xml"/>', 'type="book"')[0])

    def test_space_before_declaration(self):
        self.assertIn("darf nichts stehen", self.read_errors(' <?xml version="1.0"?><document/>')[0])


class Pdf(Base):
    def test_old_documents_keep_their_own_definitions(self):
        own = "".join(f"\\newcommand{{\\{n}}}{{}}" for n in ("personenname", "fullref", "versenumber", "idx", "elemsep"))
        bools = "".join(f"\\newbool{{{b}}}" for b in ("SZ_NORMAL", "SZ_AGGRESSIV", "SZ_RADIKAL"))
        texmf = Path(__file__).parent.parent / "texmf" / "tex" / "latex" / "mhspublish"
        for before, after in ((own, ""), ("", own)):
            (self.dir / "old.tex").write_text(
                "\\documentclass{article}\\usepackage{etoolbox}" + bools + before
                + "\\input{mhsdefault}" + after + "\\begin{document}x\\end{document}")
            run = subprocess.run(["pdflatex", "-halt-on-error", "old.tex"], cwd=self.dir, capture_output=True,
                                 env={**os.environ, "TEXINPUTS": f"{texmf}:"})
            self.assertEqual(run.returncode, 0, run.stdout.decode("utf-8", "replace")[-800:])

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main([str(a) for a in args])
        return code, out.getvalue()

    def pdf_text(self, name, lang="de"):
        return subprocess.run(["pdftotext", "-layout", self.dir / f"{name}_{lang.upper()}.pdf", "-"],
                              capture_output=True, text=True, check=True).stdout

    def test_empty_metadata(self):
        """Leere Angaben: Warnung mit Zeile, kein Abbruch; --nowarnings unterdrückt sie."""
        xml = self.dir / "leer.xml"
        xml.write_text('<document type="report"><meta>\n<title lang="de">T</title>\n<title lang="en"></title>\n'
                       '<author/><year> </year><dedication><!-- fehlt --></dedication>\n'
                       '<legal><tex>x</tex></legal></meta>a</document>')
        code, out = self.run_cli(xml, "--tex")
        self.assertEqual(code, 0, out)
        self.assertEqual([line for line in out.splitlines() if "Warnung" in line], [
            'leer.xml:3: Warnung: <title lang="en"> ist leer.', "leer.xml:4: Warnung: <author> ist leer.",
            "leer.xml:4: Warnung: <year> ist leer.", "leer.xml:4: Warnung: <dedication> ist leer."])
        tex = (self.dir / "leer.tex").read_text()
        self.assertIn("\\newcommand{\\fmyear}{\\the\\year}", tex)
        self.assertNotIn("%% Widmung", tex)         # sonst entstünde eine leere Seite
        code, out = self.run_cli(xml, "--check", "--nowarnings")
        self.assertEqual((code, out.strip()), (0, "Keine Fehler gefunden."))
        article = writer.write(self.root('<document type="article"><meta><title>T</title><author/></meta>a</document>'),
                               self.config()).text
        self.assertNotIn("{Von}", article)

    def test_tilde_stays_a_tilde(self):
        (self.dir / "t.xml").write_text(doc(
            "<textunit><title>K ~/k</title>A ~/a <code>~/b</code> <link href=\"http://x.de/~c\"/><index>~/i</index>\n\n"
            "<verbatim>~/d ~ --</verbatim>\n\n<blockquote><verbatim>~/e</verbatim></blockquote></textunit><printindex/>"))
        self.assertEqual(self.run_cli(self.dir / "t.xml")[0], 0)
        text = self.pdf_text("t")
        for expected in ("K ~/k", "A ~/a ~/b http://x.de/~c", "~/d ~ --", "~/e", "~/i"):
            self.assertIn(expected, text)

    def test_pdfpages_and_color(self):
        (self.dir / "s.tex").write_text("\\documentclass{article}\\begin{document}Eins\\newpage Zwei\\newpage Drei\\end{document}")
        subprocess.run(["pdflatex", "-interaction=batchmode", "s"], cwd=self.dir, capture_output=True, check=True)
        xml = self.dir / "farbe.xml"
        xml.write_text(doc('<textunit><title>Titel <color name="red">rot</color></title>a <pdfpages src="s.pdf" '
                           'pages="2-3" rotate="90"/></textunit>'))
        code, out = self.run_cli(xml)
        self.assertEqual(code, 0, out)
        text = self.pdf_text("farbe")
        self.assertIn("Titel rot", text)
        self.assertNotIn("Token not allowed", (self.dir / "farbe_DE.log").read_text(errors="replace"))
        self.assertNotIn("Eins", text)
        self.assertIn("Drei", text)
        self.assertEqual(self.run_cli(xml, "--html", "--epub")[0], 0)
        html = (self.dir / "farbe_DE.html").read_text()
        self.assertIn('<span style="color: #ff0000">rot</span>', html)
        self.assertEqual(html.count("data:image/png"), 2)
        xml.write_text(xml.read_text().replace(' pages="2-3"', ""))
        self.run_cli(xml, "--html")
        self.assertEqual((self.dir / "farbe_DE.html").read_text().count("data:image/png"), 3)

    def test_sample_with_go(self):
        shutil.copy(SAMPLE, self.dir)
        xml = self.dir / SAMPLE.name
        self.assertEqual(self.run_cli(xml)[0], 0)
        self.assertIn('return x < 3 & 5   # 100 % "wörtlich" \\textbf{nicht fett}', self.pdf_text("beispiel_buch"))

        viewer = self.dir / "okular"
        viewer.write_text("#!/bin/sh\n")
        viewer.chmod(0o755)
        env = {**os.environ, "PATH": f"{self.dir}:{os.environ['PATH']}"}
        for lang, expected, missing in (("en", "English only", "Nur deutsch"), ("de", "Nur deutsch", "English only")):
            run = subprocess.run(["bash", "go", lang], cwd=self.dir, env=env, capture_output=True)
            self.assertEqual(run.returncode, 0)
            text = self.pdf_text("beispiel_buch", lang)
            self.assertIn(expected, text)
            self.assertNotIn(missing, text)
        self.assertIn("English only", self.pdf_text("beispiel_buch", "en"))     # bleibt beim Wechsel erhalten
        self.assertFalse((self.dir / "beispiel_buch.pdf").exists())

        go = self.dir / "go"
        self.assertNotIn("Hinweis", self.run_cli("--tex", xml)[1])
        go.write_text(go.read_text().replace('latexmk -jobname="${OUT}" ', "latexmk "))
        self.assertIn("go ist älter", self.run_cli("--tex", xml)[1])

        tex = self.dir / "beispiel_buch.tex"
        edited = tex.read_text().replace("Nur deutsch", "Feinschliff")
        tex.write_text(edited)
        self.assertEqual(self.run_cli("--tex", xml)[0], 1)
        self.assertEqual(tex.read_text(), edited)
        self.assertEqual(self.run_cli("--tex", "--force", xml)[0], 0)
        saved = list((self.dir / "Backup").glob("*vor_mhspublish*"))
        self.assertEqual([p.read_text() for p in saved], [edited])

    def test_article_sample(self):
        shutil.copytree(SAMPLE.parent / "artikel", self.dir, dirs_exist_ok=True,
                        ignore=lambda d, names: [n for n in names if n.endswith(".run.xml")
                                                 or not n.endswith((".xml", ".ini", ".bib", ".png"))])
        xml = self.dir / "beispiel_artikel.xml"
        code, out = self.run_cli(xml)
        self.assertEqual(code, 0, out)
        text = self.pdf_text("beispiel_artikel")
        for part in ("Siehe Tabelle 1 und Abbildung 1", "Beispiele, S. 188", "Größen & Preise", "Musterverlag"[:6]):
            self.assertIn(part, text)
        order = [text.rindex(w + " .") for w in ("Ägypten", "Apfel", "Straße", "Zebra")]
        self.assertEqual(order, sorted(order))
        code, out = self.run_cli(xml, "--lang", "en")
        self.assertEqual(code, 0, out)
        self.assertIn("beispiel_artikel_EN.pdf gesetzt", out)
        self.assertIn("Subject Index", self.pdf_text("beispiel_artikel", "en"))
        self.assertIn("Siehe Tabelle 1", self.pdf_text("beispiel_artikel"))

    def test_parts_with_go(self):
        shutil.copytree(SAMPLE.parent / "teile", self.dir, dirs_exist_ok=True,
                        ignore=lambda d, names: [n for n in names if not n.endswith(".xml") and n != "kapitel"])
        xml = self.dir / "beispiel_teile.xml"
        code, out = self.run_cli(xml)
        self.assertEqual(code, 0, out)
        self.assertIn("Das erste Kapitel ist 1 Der Anfang", " ".join(self.pdf_text("beispiel_teile").split()))

        viewer = self.dir / "okular"
        viewer.write_text("#!/bin/sh\n")
        viewer.chmod(0o755)
        env = {**os.environ, "PATH": f"{self.dir}:{os.environ['PATH']}"}
        run = subprocess.run(["bash", "go", "schluss"], cwd=self.dir, env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout)
        text = self.pdf_text("beispiel_teile")
        self.assertIn("nur im PDF", text)
        self.assertNotIn("Wasser", text)

        # Änderungen von Hand: auch Teile sind geschützt
        part = self.dir / "beispiel_teile_anfang.tex"
        part.write_text(part.read_text().replace("Wasser", "Feinschliff"))
        self.assertEqual(self.run_cli("--tex", xml)[0], 1)

        code, out = self.run_cli(xml, "--html", "--epub")
        self.assertEqual((code, out), (0, "beispiel_teile_DE.html geschrieben.\nbeispiel_teile_DE.epub geschrieben.\n"))
        html = (self.dir / "beispiel_teile_DE.html").read_text()
        self.assertIn("nur im E-Book", html)
        self.assertNotIn("nur im PDF", html)
        self.assertIn("aus XML entstanden", self.run_cli(self.dir / "beispiel_teile.tex", "--epub")[1])

    def test_bible_sample(self):
        xml = shutil.copy(SAMPLE.parent / "bibel" / "beispiel_bibel.xml", self.dir)
        for lang, parts in (("en", ("Old Testament", "Gn 3:17.19; 4:1", "1 S 16:1")),
                            ("de", ("Altes Testament", "Neues Testament", "Dtn 28,12", "Psalm 23", "gehört dem Jahwe"))):
            code, out = self.run_cli(xml, "--lang", lang)
            self.assertEqual(code, 0, out)
            self.assertIn("beispiel_bibel.tex geschrieben (de und en)", out)
            text = " ".join(self.pdf_text("beispiel_bibel", lang).split())
            for part in parts:
                self.assertIn(part, text)

    def test_book_with_long_table_and_index(self):
        rows = "".join(f"<row><cell>Zeile {i}</cell><cell>x</cell></row>" for i in range(90))
        xml = self.dir / "buch.xml"
        xml.write_text(doc(
            '<textunit><title>K</title>Wort<index>Wort</index><index name="orte">Bern</index>'
            f'<table><caption>Lang</caption><row heading="yes"><cell>A</cell><cell>B</cell></row>{rows}</table></textunit>'
            '<back><textunit><title>Register</title><printindex title="Sachen"/>'
            '<printindex name="orte" title="Orte"/></textunit></back>', 'type="book" top="chapter"'))
        code, out = self.run_cli(xml)
        self.assertEqual(code, 0, out)
        text = self.pdf_text("buch")
        self.assertIn("Lang (Fortsetzung)", text)
        self.assertIn("Bern", text)
        self.assertIn("{section}{Orte}", (self.dir / "buch_DE.toc").read_text())

    def test_english_only_and_error_line(self):
        xml = self.dir / "Über uns.xml"
        xml.write_text(doc("\na\n\nb <tex>\\gibtsnicht</tex>\n", 'type="article" lang="en"'))
        code, out = self.run_cli(xml)
        self.assertEqual(code, 1)
        self.assertIn("bei Zeile 4: Undefined control sequence. \\gibtsnicht", out)
        self.assertIn("Ueber_uns.tex geschrieben, ", out)
        self.assertIn('DOCLANG="en"', (self.dir / "go").read_text())


if __name__ == "__main__":
    unittest.main()
