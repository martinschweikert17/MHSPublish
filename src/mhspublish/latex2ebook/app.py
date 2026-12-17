"""Ein altes LaTeX-Dokument in HTML oder EPUB umwandeln."""

import argparse
import logging
import re
import sys
from pathlib import Path

from mhspublish import bible
from mhspublish.latex2ebook import bib, builder, expressions, literature
from mhspublish.latex2ebook.config import PROGRAM_NAME, Config
from mhspublish.latex2ebook.converter import HtmlConverter
from mhspublish.latex2ebook.reader import LatexReader


def convert_ini(path: Path, target: str | None, lang: str | None) -> Path:
    """Mit einer Konfigurationsdatei von LaTeX2Ebook; Ausgabe wie bisher nach L2E/."""
    return _convert(path, _translations(), target, lang)


def convert_tex(path: Path, target: str, lang: str, conf) -> Path:
    """Ohne Konfigurationsdatei; die Ausgabe kommt neben das Dokument."""
    text = path.read_text(encoding="utf-8")
    files = re.findall(r"^[^%\n]*\\(?:addbibresource|bibliography)\{([^}]+)\}", text, re.M)
    found = [f for name in files + conf.bib_files() if (f := conf.find(name if name.endswith(".bib") else name + ".bib"))]
    return _convert(None, _translations() | {
        "input_directory": str(path.parent), "input_file": path.name, "output_directory": str(path.parent),
        "bib_file": str(found[0]) if found else "", "szmode": conf("text", "sz"), "jhwh": conf("bible", "yhwh"),
        "author": "", "verseemphasis": "font-weight: bold;" if conf("bible", "emphasis") == "bold" else
        "font-style: italic;"}, target, lang)


def _translations() -> dict:
    path = bible.kpse("übersetzungen.tex")
    return {"translations": str(path)} if path else {}


def _convert(ini, values, target, lang) -> Path:
    Config._reset()
    bib._BIB = expressions._BIBLE_NAMES = None
    literature.use_language("de")
    cfg = Config.initialize(argparse.Namespace(target=target, language=lang and lang.upper()), ini, values)
    logger = logging.getLogger(PROGRAM_NAME)
    logger.handlers = [logging.StreamHandler(sys.stderr)]
    logger.handlers[0].setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    if cfg.log_file:
        logger.handlers.append(logging.FileHandler(cfg.log_file, encoding="utf-8"))
    logger.setLevel(logging.DEBUG if cfg.debug else cfg.log_level)

    cfg.output_directory.mkdir(parents=True, exist_ok=True)
    html = HtmlConverter().convert(LatexReader().read())
    path = cfg.output_directory / f"{cfg.tex_input.stem}_{cfg.language}.{'html' if cfg.htmlonly else 'epub'}"
    if cfg.htmlonly:
        path.write_text(html, encoding="utf-8")
    else:
        builder.build(html, path)
    return path
