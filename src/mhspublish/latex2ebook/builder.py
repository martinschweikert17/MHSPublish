"""EPUB aus dem fertigen HTML eines alten LaTeX-Dokuments."""

import re
from html import unescape
from pathlib import Path

from lxml import etree, html as lxml_html

from mhspublish import epub
from mhspublish.latex2ebook.config import Config
from mhspublish.latex2ebook.expressions import expand_fm_text
from mhspublish.latex2ebook.newcommands import get_fm_value, get_meta_value

_CSS_TEMPLATE = Path(__file__).parent / "data" / "epub.css"
_BODY_RE = re.compile(r"<body[^>]*>(.*?)</body>", re.DOTALL)
_HEADING_RE = re.compile(r"<h([1-6])\b[^>]*\bid=[\"']([^\"']+)[\"'][^>]*>(.*?)</h\1>", re.DOTALL)


def _epub_css(cfg: Config) -> str:
    fmtitlecss         = get_fm_value('fmtitlecss')         or "font-family: sans-serif; font-size: 1.8em; font-weight: bold; margin-top: 1em; margin-bottom: 0.3em;"
    fmsubtitlecss      = get_fm_value('fmsubtitlecss')      or "font-family: sans-serif; font-size: 1.3em; font-style: italic; margin-top: 0; margin-bottom: 0.8em;"
    fmauthorcss        = get_fm_value('fmauthorcss')        or "font-family: sans-serif; font-size: 1.1em; margin-bottom: 0.3em;"
    fmyearcss          = get_fm_value('fmyearcss')          or "font-family: sans-serif; font-size: 1.0em; color: #555; margin-bottom: 2em;"
    fmcopyrightrulecss  = get_fm_value('fmcopyrightrulecss')  or "border: none; border-top: 1px solid #aaa; margin-top: 2em; margin-bottom: 0.5em;"
    fmcopyrightcss      = get_fm_value('fmcopyrightcss')      or "font-size: 0.85em; color: #555; margin-top: 0;"
    fmtableofcontentcss = get_fm_value('fmtableofcontentcss') or "font-family: sans-serif; font-size: 1.4em; font-weight: bold; line-height: 1.2; margin-top: 1.5em; margin-bottom: 0.5em;"
    return (
        _CSS_TEMPLATE.read_text(encoding="utf-8")
        .replace("{fmtitlecss}",          fmtitlecss)
        .replace("{fmsubtitlecss}",       fmsubtitlecss)
        .replace("{fmauthorcss}",         fmauthorcss)
        .replace("{fmyearcss}",           fmyearcss)
        .replace("{fmcopyrightrulecss}",  fmcopyrightrulecss)
        .replace("{fmcopyrightcss}",        fmcopyrightcss)
        .replace("{fmtableofcontentcss}",  fmtableofcontentcss)
        .replace("{fullreftitle_css}",     cfg.fullref_title)
        .replace("{longversionname_css}", cfg.longversionname)
        .replace("{transliteration_css}", cfg.transliteration)
        .replace("{verseemphasis_css}",   cfg.verse_emphasis)
        .replace("{personname_css}",      cfg.person_name_format)
        .replace("{smallcaps_css}",       cfg.small_caps_format)
        .replace("{greekfontsize}",       cfg.greek_font_size)
        .replace("{hebrewfontsize}",      cfg.hebrew_font_size)
    )


def _xhtml(body: str) -> str:
    """Offene Elemente schließen und Entitäten auflösen; EPUB verlangt gültiges XML."""
    root = lxml_html.fragment_fromstring(body, create_parent="div")
    text = etree.tostring(root, encoding="unicode", method="xml")
    return text[len("<div>"):-len("</div>")]


def build(html: str, path: Path) -> None:
    cfg = Config.get()
    body = _xhtml(_BODY_RE.search(html)[1].strip())
    toc = [(int(m[1]), unescape(" ".join(re.sub(r"<[^>]+>", "", m[3]).split())), m[2])
           for m in _HEADING_RE.finditer(body)]
    # Die Titel in den Metadaten sind reiner Text
    title = " ".join(expand_fm_text(get_fm_value("fmtitle") or cfg.title).replace("<br/>", " ").split())
    epub.write(epub.Book(
        title=title, lang=cfg.language.lower(), css=_epub_css(cfg), chapters=[body], toc=toc,
        author=get_fm_value("fmauthor") or cfg.author,
        publisher=get_fm_value("fmpublisher") or get_fm_value("fmeditor") or "Selbstverlag",
        description=cfg.description, date=cfg.copyright_year or cfg.year,
        keywords=get_fm_value("fmkeywords") or get_meta_value("metakeywords") or cfg.keywords), path)
