# Third-party licenses

MHSPublish itself is under the MIT license, see [LICENSE](LICENSE). A few small
parts are derived from LaTeX packages; the original packages are not included.

## Derived parts in this repository

| File | Derived from | License of the original |
|---|---|---|
| `texmf/tex/latex/mhspublish/mhsdefault.tex`: `\biblechvs`, `\biblevs` | `\ibiblechvs`, `\ibiblevs` from [bibleref](https://ctan.org/pkg/bibleref), © 2011 Nicola Talbot, © 2016–2025 Maïeul Rouquette; changed: no index entry | LPPL 1.3 or later |
| `src/mhspublish/latex2ebook/data/bibleref.csv`: names of the biblical books | naming styles of [bibleref](https://ctan.org/pkg/bibleref) and [bibleref-german](https://ctan.org/pkg/bibleref-german), © 2011 Dominik Waßenhoven | LPPL 1.3 or later |
| `texmf/makeindex/mhspublish/mhs.ist` | `gind.ist` from the LaTeX package [doc](https://ctan.org/pkg/doc); changed and renamed | LPPL 1.3c or later |
| `texmf/tex/latex/mhspublish/mhsdefault.tex`: `\printindex` | replaces the command of the same name from [multind](https://ctan.org/pkg/multind) by F. W. Long and follows its structure | none stated |

The text of the LaTeX Project Public License is at
<https://www.latex-project.org/lppl.txt>. Please do not report problems with the
derived parts to the authors of the original packages.

## Required, but not included

These are installed separately and keep their own licenses.

| Component | License |
|---|---|
| [lxml](https://lxml.de/) | BSD-3-Clause |
| [multind](https://ctan.org/pkg/multind) | none stated on CTAN, therefore not included here |
| [bibleref](https://ctan.org/pkg/bibleref), [bibleref-german](https://ctan.org/pkg/bibleref-german), [cjhebrew](https://ctan.org/pkg/cjhebrew) | LPPL |
| TeX Live, latexmk, biber, the other LaTeX packages | see the respective package |

## Your documents

The generated `.tex` files contain the templates of MHSPublish, including the parts
listed above. The license of MHSPublish makes no claim on the text you write or on the
PDF, EPUB and HTML files made from it.
