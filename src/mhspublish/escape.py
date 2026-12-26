"""Text so maskieren, dass LaTeX ihn genau so druckt, wie er im XML steht."""

import re

_TEXT = {
    "\\": r"\textbackslash{}",
    "{": r"\textbraceleft{}", "}": r"\textbraceright{}", "$": r"\$", "&": r"\&", "#": r"\#", "%": r"\%", "_": r"\_",
    "^": r"\textasciicircum{}",
    "~": r"\lowtilde{}",        # auf halber Höhe, siehe mhsdefault.tex
    '"': r"\textquotedbl{}",        # mit ngerman sonst Kurzbefehl ("a -> ä)
    "`": r"\textasciigrave{}",
    " ": "~",                  # geschütztes Leerzeichen
    " ": r"\,", " ": r"\,",
    "­": r"\-",                # weiches Trennzeichen
    "​": r"\hspace{0pt}",
    "‎": "", "‏": "", "﻿": "",   # unsichtbare Steuerzeichen
    "−": r"\ensuremath{-}",
    "→": r"\ensuremath{\rightarrow}", "←": r"\ensuremath{\leftarrow}",
    "↔": r"\ensuremath{\leftrightarrow}",
    "⇒": r"\ensuremath{\Rightarrow}", "⇐": r"\ensuremath{\Leftarrow}",
    "⇔": r"\ensuremath{\Leftrightarrow}",
    "≤": r"\ensuremath{\leq}", "≥": r"\ensuremath{\geq}", "≠": r"\ensuremath{\neq}",
    "≈": r"\ensuremath{\approx}", "∞": r"\ensuremath{\infty}",
    # genealogische Zeichen, aus textcomp († kennt LaTeX selbst)
    "⚭": r"\mhsmarried{}", "⚮": r"\mhsdivorced{}", "⋆": r"\textborn{}",
    # intern verwendete Marken
    "": "", "": "", "": "", "": "",
}
_TT = {**_TEXT, "'": r"\textquotesingle{}"}


_TABLES = {tt: str.maketrans(table) for tt, table in ((False, _TEXT), (True, _TT))}


def text(s: str, quoted: bool = False) -> str:
    """Fließtext. ß wird wie in den bisherigen Dokumenten zu {\\sz} bzw. {\\szquoted}."""
    s = s.translate(_TABLES[False])
    # << >> ,, sind in der T1-Kodierung Ligaturen für Anführungszeichen
    s = re.sub(r"([<>,])(?=\1)", r"\1{}", s)
    return s.replace("ß", r"{\szquoted}" if quoted else r"{\sz}")


def typewriter(s: str) -> str:
    """Text für \\texttt, ohne Ligaturen."""
    s = s.translate(_TABLES[True])
    return re.sub(r"([<>,-])(?=\1)", r"\1{}", s)


def verbatim_lines(s: str) -> str:
    """Ersatz für verbatim, der auch in Makroargumenten funktioniert."""
    lines = []
    for line in s.split("\n"):
        out = typewriter(line).replace(" ", "~")
        if not out:
            out = r"\mbox{}"
        elif out[0] in "[*":
            out = "{" + out[0] + "}" + out[1:]
        lines.append(out)
    return "\\begin{flushleft}\\ttfamily\n" + "\\\\\n".join(lines) + "\n\\end{flushleft}"


def url(s: str) -> str:
    s = s.strip().replace("\\", "%5C").replace("{", "%7B").replace("}", "%7D").replace(" ", "%20")
    return re.sub(r"([%#])", r"\\\1", s)
