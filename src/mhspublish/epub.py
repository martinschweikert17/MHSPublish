"""EPUB 3 schreiben (mit toc.ncx für ältere Lesegeräte)."""

import re
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import escape as esc
from pathlib import Path

MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml",
         ".gif": "image/gif", ".xhtml": "application/xhtml+xml", ".css": "text/css"}


@dataclass
class Book:
    title: str
    lang: str
    css: str
    chapters: list[str]                     # Inhalt von <body> je Datei
    toc: list[tuple[int, str, str]]         # (Ebene, Text, id) der Überschriften, reiner Text
    author: str = ""
    publisher: str = ""
    description: str = ""
    keywords: str = ""
    date: str = ""
    cover: Path | None = None
    images: dict = field(default_factory=dict)      # Name im EPUB -> Bytes


def write(book: Book, path: Path) -> None:
    names = [f"text{i:03}.xhtml" if len(book.chapters) > 1 else "text.xhtml" for i in range(1, len(book.chapters) + 1)]
    where = {}                              # id -> Datei
    for name, body in zip(names, book.chapters):
        for m in re.finditer(r'<[a-z0-9]+\b[^>]*? id="([^"]+)"', body):
            where.setdefault(m[1], name)
    files = {}
    if book.cover:
        files["cover" + book.cover.suffix.lower()] = book.cover.read_bytes()
        files["cover.xhtml"] = _page(book, '<div style="text-align: center;"><img style="max-height: 100%;" '
                                     f'src="cover{book.cover.suffix.lower()}" alt="{esc(book.title)}"/></div>')
    for name, body in zip(names, book.chapters):
        def link(m):
            target = where.get(m[1], name)
            return f'href="{"" if target == name else target}#{m[1]}"'
        files[name] = _page(book, re.sub(r'href="#([^"]+)"', link, body))
    files |= book.images
    files["buch.css"] = book.css

    toc = [(level, text, f"{where[i]}#{i}") for level, text, i in book.toc if i in where]
    toc = toc or [(0, book.title, names[0])]
    ident = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, '|'.join((book.author, book.title, book.lang)))}"
    files["nav.xhtml"] = _page(book, f'<nav epub:type="toc" id="toc"><h1>{_contents(book.lang)}</h1>\n{_nav(toc)}</nav>')
    files["toc.ncx"] = _ncx(book, ident, toc)
    opf = _opf(book, ident, files, (["cover.xhtml"] if book.cover else []) + names)

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)     # muss zuerst kommen, unkomprimiert
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0" encoding="UTF-8"?>\n'
                   '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
                   '<rootfiles><rootfile full-path="EPUB/buch.opf" media-type="application/oebps-package+xml"/>'
                   "</rootfiles>\n</container>\n")
        z.writestr("EPUB/buch.opf", opf)
        for name, data in files.items():
            z.writestr(f"EPUB/{name}", data)


def _contents(lang) -> str:
    return "Contents" if lang == "en" else "Inhaltsverzeichnis"


def _page(book, body) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
            f'lang="{book.lang}" xml:lang="{book.lang}">\n<head>\n<title>{esc(book.title)}</title>\n'
            f'<link rel="stylesheet" type="text/css" href="buch.css"/>\n</head>\n<body>\n{body}\n</body>\n</html>\n')


def _tree(toc, opening, closing, start, end) -> str:
    """Flache Liste mit Ebenen als verschachtelte Elemente."""
    out, levels = [], []
    for number, (level, text, href) in enumerate(toc, 1):
        while levels and levels[-1] >= level:
            levels.pop()
            out.append(closing + (end if levels else ""))
        if levels:
            out.append(start)
        levels.append(level)
        out.append(opening(number, text, href))
    while levels:
        levels.pop()
        out.append(closing + (end if levels else ""))
    return "".join(out)


def _nav(toc) -> str:
    tree = _tree(toc, lambda n, text, href: f'<li><a href="{href}">{esc(text)}</a>', "</li>\n", "\n<ol>\n", "</ol>\n")
    # Geschwister stehen in derselben Liste
    return "<ol>\n" + tree.replace("</ol>\n\n<ol>\n", "") + "</ol>\n"


def _ncx(book, ident, toc) -> str:
    points = _tree(toc, lambda n, text, href: f'<navPoint id="n{n}" playOrder="{n}"><navLabel><text>{esc(text)}</text>'
                   f'</navLabel><content src="{href}"/>', "</navPoint>\n", "\n", "")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
            f'<head><meta name="dtb:uid" content="{ident}"/></head>\n'
            f"<docTitle><text>{esc(book.title)}</text></docTitle>\n<navMap>\n{points}</navMap>\n</ncx>\n")


def _opf(book, ident, files, spine) -> str:
    meta = [f'<dc:identifier id="uid">{ident}</dc:identifier>', f"<dc:title>{esc(book.title)}</dc:title>",
            f"<dc:language>{book.lang}</dc:language>"]
    for tag, value in [("creator", book.author), ("publisher", book.publisher), ("description", book.description),
                       ("date", book.date), *(("subject", k.strip()) for k in book.keywords.split(","))]:
        if value:
            meta.append(f"<dc:{tag}>{esc(value)}</dc:{tag}>")
    meta.append(f'<meta property="dcterms:modified">{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}</meta>')
    if book.cover:
        meta.append('<meta name="cover" content="cover-image"/>')       # für ältere Lesegeräte
    items, ids = [], {}
    for number, name in enumerate(files):
        if name == "toc.ncx":
            items.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
            continue
        image = name.startswith("cover.") and not name.endswith(".xhtml")
        ids[name] = "cover-image" if image else f"f{number}"
        extra = ' properties="nav"' if name == "nav.xhtml" else ' properties="cover-image"' if image else ""
        items.append(f'<item id="{ids[name]}" href="{name}" media-type="{MEDIA[Path(name).suffix]}"{extra}/>')
    refs = "".join(f'<itemref idref="{ids[name]}"/>\n' for name in spine)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">\n'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n' + "\n".join(meta) + "\n</metadata>\n"
            "<manifest>\n" + "\n".join(items) + f'\n</manifest>\n<spine toc="ncx">\n{refs}</spine>\n</package>\n')
