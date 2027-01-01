"""Umwandlung von Markdown (Tools → Importiere MD)."""

import tempfile
import unittest
from pathlib import Path

from lxml import etree

from mhspublish import bible, checker, config, markdown, reader

TEXT = """Das Wort: ῥηθέν ist «sagen». Im NT (NA28) nur bei Matthäus.

## Form
- **Verb:** λέγω (Aorist ἐρρέθην/ἐρρήθην). Der Stamm ῥη- steckt auch in ῥῆμα.
- **Akzent:** ῥηθὲν

### In Mt 1,22
> ἵνα πληρωθῇ **τὸ ῥηθὲν** ὑπὸ κυρίου

- **ὑπό** nennt den Urheber
- nur in 1,22 und 2,15. Sonst nicht

| Kontext | Stellen |
|---|---:|
| Zitate | 1,22; 2,15 |

Röm 9,12.26, Gal 3,16 sowie Offb 6,11 und 9,4: «Habt ihr nicht **gelesen**, was „dort“ steht?»
```
a < b

  c
```
"""


class MarkdownTest(unittest.TestCase):
    def convert(self, text, **options):
        return markdown.convert(text, markdown.Options(**options))

    def inline(self, text, **options):
        return " ".join(self.convert(text, **options).split())

    def test_valid_document(self):
        for book in ("", "Mt"):
            with tempfile.TemporaryDirectory() as tmp:
                file = Path(tmp) / "a.xml"
                file.write_text('<document type="article" lang="de"><meta><title>T</title></meta><textunit title="A">'
                                + self.convert(TEXT, book=book) + "</textunit></document>", encoding="utf-8")
                root = reader.read(file)
                self.assertEqual(len(root.findall(".//textunit")), 3)
                self.assertEqual([x.get("type") for x in root.iter("list")], ["terms", None])
                self.assertEqual(root.find(".//table").get("cols"), "l r")
                self.assertEqual(root.find(".//verbatim").text.strip("\n"), "a < b\n\n  c")
                self.assertEqual(len(root.findall(".//bible")), 9 if book else 5)
                self.assertEqual(checker.check(root, file.name, config.Config.load(file.parent)), [])

    def test_inline(self):
        for text, xml in (
                ("**a** *b* ***c*** `d<` e_f_g 5 < 6 & \\*x\\*",
                 "<strong>a</strong> <em>b</em> <strong><em>c</em></strong> <code>d&lt;</code> e_f_g 5 &lt; 6 &amp; *x*"),
                ("«a ‹b› c» „d“ \"e\" »f« 5\" l’eau", "<quote>a <quote>b</quote> c</quote> <quote>d</quote> <quote>e</quote> "
                 "<quote>f</quote> 5\" l’eau"),
                ("«offen, **a «b** c»", "«offen, <strong>a «b</strong> c»"),
                ("[x](https://a.b/c?d=1&e=2)", '<link href="https://a.b/c?d=1&amp;e=2">x</link>'),
                ("a[^1]\n\n[^1]: Note", "a<fn>Note</fn>"),
                ("a<br>b", "a<br/> b"),
                ("`λόγος` שָׁלוֹם", '<greek index="no">λόγος</greek> <hebrew index="no">שָׁלוֹם</hebrew>')):
            self.assertEqual(self.inline(text), xml)
        self.assertEqual(self.inline("λόγος", words_index=True), "<greek>λόγος</greek>")

    def test_places(self):
        for text, xml in (
                ("Mt 5,21–43", '<bible ref="Mt 5:21-43"/>'), ("1. Kor 13,4.", '<bible ref="1Co 13:4"/>.'),
                ("Offb 6,11 und 9,4", '<bible ref="Rv 6:11"/> und <bible ref="Rv 9:4" show="chvs"/>'),
                ("1. Mose 3,15 sagt", '<bible ref="Gn 3:15"/> sagt'), ("Ps 23", '<bible ref="Ps 23"/>'),
                *((x, x) for x in ("NA 28,5", "Am 3. Mai", "3,5 Prozent", "Bild 3,5", "Jahr 1,22"))):
            self.assertEqual(self.inline(text), xml)
        self.assertEqual(self.inline("1,22; 3,5 Prozent", book="Mt"), '<bible ref="Mt 1:22" show="chvs"/>; 3,5 Prozent')
        self.assertEqual(self.inline("Mt 1,2", bible_index=False), '<bible ref="Mt 1:2" index="no"/>')
        self.assertEqual(self.inline("Mt 1,2", bible=False), "Mt 1,2")
        self.assertRaises(bible.RefError, self.convert, "x", book="Xyz")

    def test_blocks(self):
        root = etree.fromstring(f"<a>{self.convert('3. a' + chr(10) + '   - b' + chr(10) + '4. c' + chr(10) * 2 + '---')}</a>")
        self.assertEqual([(x.get("type"), x.get("start")) for x in root.iter("list")], [("number", "3"), (None, None)])
        self.assertIsNone(root.find("rule"))
        self.assertEqual(self.convert(" \n"), "")

    def test_numbered(self):
        text = "# A\n## *B*"
        self.assertEqual([x.get("numbered") for x in etree.fromstring(self.convert(text)).iter("textunit")], ["no", "no"])
        self.assertNotIn("numbered", self.convert(text, numbered=True))

    def test_chunks(self):
        xml = "a\n\n  b\n<verbatim><![CDATA[\nc\nd\n]]></verbatim>\ne\n"
        self.assertEqual(markdown.chunks(xml), ["a\n\n", "  b\n", "<verbatim><![CDATA[\nc\nd\n]]></verbatim>\n", "e\n"])


if __name__ == "__main__":
    unittest.main()
