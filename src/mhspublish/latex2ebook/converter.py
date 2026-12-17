"""Seite aus dem umgewandelten Text eines alten LaTeX-Dokuments."""

import re
from pathlib import Path

from mhspublish.latex2ebook.config import Config
from mhspublish.latex2ebook.expressions import expand_fm_for_html, expand_fm_text
from mhspublish.latex2ebook.newcommands import get_fm_value, get_meta_value

# Tags whose opening tag alone (without closing tag on same line) widens the indent.
_PRETTY_OPEN  = re.compile(
    r'^<(?:html|head|body|style|nav|div|table|thead|tbody|tfoot|tr|ul|ol|dl)\b[^>]*/?>$',
    re.IGNORECASE,
)
_PRETTY_CLOSE = re.compile(
    r'^</(?:html|head|body|style|nav|div|table|thead|tbody|tfoot|tr|ul|ol|dl)>$',
    re.IGNORECASE,
)


def _pretty_print(html: str) -> str:
    """Indent HTML for readability.

    Works on already-structured HTML where each element is on its own line,
    which is what our pipeline produces.  Does not attempt to re-wrap content.
    """
    lines = html.replace('\r\n', '\n').split('\n')
    out   = []
    depth = 0
    pad   = '  '
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if _PRETTY_CLOSE.match(s):
            depth = max(0, depth - 1)
            out.append(pad * depth + s)
        elif _PRETTY_OPEN.match(s):
            out.append(pad * depth + s)
            depth += 1
        else:
            if s.startswith('<p') and out:
                out.append('')
            out.append(pad * depth + s)
    return '\n'.join(out) + '\n'

_TEMPLATE = Path(__file__).parent / "data" / "html.template"


class HtmlConverter:
    """Baut aus dem umgewandelten Text die HTML-Seite."""

    def convert(self, raw: str) -> str:
        return _pretty_print(self._build_page(raw, Config.get().language.lower()))

    def _build_page(self, raw: str, lang: str) -> str:
        cfg  = Config.get()
        viewport_meta    = '<meta name="viewport" content="width=device-width, initial-scale=1.0" />' if cfg.htmlonly else ""
        _desc            = get_meta_value('metadescription') or cfg.description
        _kw              = get_meta_value('metakeywords')    or get_fm_value('fmkeywords') or cfg.keywords
        meta_description = f'<meta name="description" content="{_desc}" />' if _desc else ""
        meta_keywords    = f'<meta name="keywords" content="{_kw}" />'      if _kw   else ""
        reset_css           = "* { box-sizing: border-box; margin: 0; padding: 0; }" if cfg.htmlonly else ""
        body_layout_css     = "max-width: 50em;\n      margin: 2em auto;"            if cfg.htmlonly else ""
        body_background_css = "background-color: #fafafa;"                           if cfg.htmlonly else ""
        th_background_css   = "background-color: #eee;"                              if cfg.htmlonly else ""
        a_hover_css         = "a:hover { color: #005faf; }"                          if cfg.htmlonly else ""
        img_boxshadow_css   = "box-shadow: 0 2px 6px rgba(0,0,0,.3);"               if cfg.htmlonly else ""
        dropcap_css         = ".drop-cap::first-letter { text-shadow: 1px 1px 2px #888; }" if cfg.htmlonly else ""
        tooltip_css         = (
            "a.footnote-ref { position: relative; }\n"
            "    a.footnote-ref::after {\n"
            "      content: attr(data-fn);\n"
            "      position: absolute;\n"
            "      bottom: 1.4rem;\n"
            "      left: 0;\n"
            "      background: #333;\n"
            "      color: #fff;\n"
            "      padding: 0.5rem 0.7rem;\n"
            "      border-radius: 4px;\n"
            "      white-space: normal;\n"
            "      width: 320px;\n"
            "      display: none;\n"
            "      font-size: 0.85rem;\n"
            "      font-weight: normal;\n"
            "      line-height: 1.4;\n"
            "      vertical-align: baseline;\n"
            "      z-index: 100;\n"
            "    }\n"
            "    a.footnote-ref:hover::after { display: block; }"
        ) if cfg.htmlonly else ""
        fmtitlecss         = get_fm_value('fmtitlecss')         or "font-family: sans-serif; font-size: 1.8em; font-weight: bold; margin-top: 1em; margin-bottom: 0.3em;"
        fmsubtitlecss      = get_fm_value('fmsubtitlecss')      or "font-family: sans-serif; font-size: 1.3em; font-style: italic; margin-top: 0; margin-bottom: 0.8em;"
        fmauthorcss        = get_fm_value('fmauthorcss')        or "font-family: sans-serif; font-size: 1.1em; margin-bottom: 0.3em;"
        fmyearcss          = get_fm_value('fmyearcss')          or "font-family: sans-serif; font-size: 1.0em; color: #555; margin-bottom: 2em;"
        fmcopyrightrulecss    = get_fm_value('fmcopyrightrulecss')    or "border: none; border-top: 1px solid #aaa; margin-top: 2em; margin-bottom: 0.5em;"
        fmcopyrightcss        = get_fm_value('fmcopyrightcss')        or "font-size: 0.85em; color: #555; margin-top: 0;"
        fmtableofcontentcss   = get_fm_value('fmtableofcontentcss')   or "font-family: sans-serif; font-size: 1.4em; font-weight: bold; line-height: 1.2; margin-top: 1.5em; margin-bottom: 0.5em;"
        fullreftitle_css    = cfg.fullref_title
        longversionname_css = cfg.longversionname
        transliteration_css = cfg.transliteration
        verseemphasis_css   = cfg.verse_emphasis
        personname_css      = cfg.person_name_format
        smallcaps_css       = cfg.small_caps_format

        fmfooter_raw = get_fm_value('fmfooter') if cfg.htmlonly else ''
        if fmfooter_raw:
            footer_parts = ['<footer>', '<hr class="footer-rule"/>']
            for item in fmfooter_raw.split('\\\\'):
                item = item.strip()
                if not item:
                    continue
                m = re.fullmatch(r'\\(fm\w+)', item)
                val = expand_fm_for_html(m.group(1)) if m else expand_fm_text(item)
                if val:
                    footer_parts.append(f'<p class="footer-text">{val}</p>')
            footer_parts.append('</footer>')
            footer = '\n'.join(footer_parts)
        else:
            footer = ''

        # <title> is plain text: expand {\sz} etc. and turn the \\ line break into a space
        title_text = re.sub(r'\s+', ' ', expand_fm_text(get_fm_value('fmtitle') or cfg.title).replace('<br/>', ' ')).strip()

        template = _TEMPLATE.read_text(encoding="utf-8")
        return (template
                .replace("{viewport_meta}",       viewport_meta)
                .replace("{meta_description}",    meta_description)
                .replace("{meta_keywords}",       meta_keywords)
                .replace("{reset_css}",           reset_css)
                .replace("{body_layout_css}",     body_layout_css)
                .replace("{body_background_css}", body_background_css)
                .replace("{th_background_css}",   th_background_css)
                .replace("{a_hover_css}",         a_hover_css)
                .replace("{img_boxshadow_css}",   img_boxshadow_css)
                .replace("{dropcap_css}",         dropcap_css)
                .replace("{programname}",         cfg.programname)
                .replace("{lang}",                lang)
                .replace("{title}",               title_text)
                .replace("{author}",              get_fm_value('fmauthor') or cfg.author)
                .replace("{fmtitlecss}",          fmtitlecss)
                .replace("{fmsubtitlecss}",       fmsubtitlecss)
                .replace("{fmauthorcss}",         fmauthorcss)
                .replace("{fmyearcss}",           fmyearcss)
                .replace("{fmcopyrightrulecss}",  fmcopyrightrulecss)
                .replace("{fmcopyrightcss}",        fmcopyrightcss)
                .replace("{fmtableofcontentcss}",  fmtableofcontentcss)
                .replace("{fullreftitle_css}",     fullreftitle_css)
                .replace("{longversionname_css}", longversionname_css)
                .replace("{transliteration_css}", transliteration_css)
                .replace("{verseemphasis_css}",   verseemphasis_css)
                .replace("{personname_css}",      personname_css)
                .replace("{smallcaps_css}",       smallcaps_css)
                .replace("{greekfontsize}",       cfg.greek_font_size)
                .replace("{hebrewfontsize}",      cfg.hebrew_font_size)
                .replace("{tooltip_css}",         tooltip_css)
                .replace("{body}",                raw)
                .replace("{footer}",             footer))

