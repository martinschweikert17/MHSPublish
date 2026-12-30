"""Stellenangaben, wie man sie tippt („1. Sam 3,16.18; 4,1“), als <bible/> schreiben; dasselbe wie mhspublish-bible in Emacs."""

import re

from mhspublish import bible

SHOW = {
    "full": ("Buch, Kapitel und Vers", "Johannes 3,16"),
    "chvs": ("Kapitel und Vers", "3,16"),
    "ch": ("nur Kapitel", "3"),
    "vs": ("nur Vers", "16"),
    "none": ("keine Ausgabe, nur Registereintrag", ""),
}

# Kürzel für ref, dahinter die anderen Schreibweisen
_BOOKS = """
Gn 1mo 1mose ge gen genesis
Ex 2mo 2mose exod exodus
Lv 3mo 3mose lev levitikus leviticus
Nb 4mo 4mose num numeri numbers
Dt 5mo 5mose deut dtn deuteronomium deuteronomy
Jos josh josua joshua
Jg judg ri richter judges
Rt rut ruth
1S 1sa 1sam 1samuel
2S 2sa 2sam 2samuel
1K 1kö 1kön 1könige 1kings 1kgs
2K 2kö 2kön 2könige 2kings 2kgs
1Ch 1chr 1chronika 1chronik 1chronicles
2Ch 2chr 2chronika 2chronik 2chronicles
Ezr esr ezra esra
Ne neh nehemia nehemiah
Est esther ester
Jb hi job hiob ijob
Ps psalm psalmen psalms
Pr prov spr sprüche sprichwörter proverbs
Qo prd pred prv prediger kohelet koh ecclesiastes
Sg hld hoh hohelied hoheslied
Is jes jesaja isaiah
Jr jer jeremia jeremiah
Lm kla klag klgl lam klagelieder lamentations
Ezk ez ezek hes hesekiel ezechiel ezekiel
Dn dan daniel
Ho hos hosea
Jl jo joe joel
Am amos
Ob obad obadja obadiah
Jon jonah jona
Mi mic micha micah
Na nah nahum
Hab habakuk habakkuk
Zp zef zep zeph zefanja zephanja zephaniah
Hg hag haggai
Zc sach zech sacharja zechariah
Ml mal maleachi malachi
Mt mat matt matthäus matthew
Mk mark markus
Lk luk luke lukas
Jn john joh johannes
Acts act apg ac apostelgeschichte
Rm rom röm römer romans
1Co 1cor 1kor 1korinther 1corinthians
2Co 2cor 2kor 2korinther 2corinthians
Ga gal galater galatians
Ep eph epheser ephesians
Ph phil philipper philippians
Col kol kolosser colossians
1Th 1thes 1thess 1thessalonicher 1thessalonians
2Th 2thes 2thess 2thessalonicher 2thessalonians
1Tm 1tim 1timotheus 1timothy
2Tm 2tim 2timotheus 2timothy
Tt tit titus
Phm philem phim phlm philemon
Heb hebr hebräer hebrews
Jm jak jas jakobus james
1P 1pet 1petr 1petrus 1peter
2P 2pet 2petr 2petrus 2peter
1Jn 1jo 1joh 1john 1johannes
2Jn 2jo 2joh 2john 2johannes
3Jn 3jo 3joh 3john 3johannes
Jude jud judas
Rv apk apok off offb rev offenbarung revelation
1Esd
2Esd
Tb tobit tob
Jdt judith
1M 1mak 1makk 1makkabäer
2M 2mak 2makk 2makkabäer
Ws weish wisd weisheit wisdom
Si ecclus sir sirach
Ba bar baruch
"""
_CODES = {name.lower(): code for code, *names in map(str.split, _BOOKS.strip().splitlines()) for name in (code, *names)}

_PART = re.compile(r"((?:[1-5]\s*\.?\s*)?[^\W\d_]+\.?)\s*(.*)\Z", re.S)
_VERSE = r"\d+(?:ff|[a-z])?"
_NUMBERS = re.compile(rf"(?:\d+(?:-\d+)?|\d+:{_VERSE}(?:[-.:]{_VERSE})*)?\Z")


def book(name: str) -> str:
    """Kürzel des Buchs: „1. Samuel“ -> „1S“."""
    bare = re.sub(r"[\s.]", "", name)
    bare = re.sub(r"\AI{1,3}(?=[A-Z])", lambda m: str(len(m[0])), bare)       # ISam; Is ist Jesaja
    if bare.lower() in _CODES:
        return _CODES[bare.lower()]
    if bible._book_code(bare) in bible.known_books():       # auch eigene Bücher aus bibleref.tex
        return bare
    raise bible.RefError(f"Unbekanntes Bibelbuch: {name.strip()}")


def numbers(text: str) -> str:
    """Kapitel und Verse: „3,16.18“ -> „3:16.18“."""
    s = re.sub(r"[–—]", "-", re.sub(r"\s+", "", text)).rstrip(".")
    m = re.match(r"\d+([.,:])", s)          # das erste Trennzeichen steht zwischen Kapitel und Vers
    if m:
        sep = ":" if ":" in s else m[1]
        s = re.sub(rf"(\A\d+|-\d+){re.escape(sep)}", r"\1:", s).replace(",", ".")
    if not _NUMBERS.match(s):
        raise bible.RefError(f"„{text.strip()}“ ist keine verständliche Stellenangabe")
    return s


def normalize(text: str) -> str:
    """„1. Sam 3,16.18; 4,1; Ex 2“ -> „1S 3:16.18; 4:1; Ex 2“."""
    parts = [p.strip() for p in text.split(";") if p.strip()]
    if not parts:
        raise bible.RefError("Keine Bibelstelle angegeben")
    found = []
    for part in parts:
        if m := _PART.match(part):
            found.append(f"{book(m[1])} {numbers(m[2])}".strip())
        elif found:
            found.append(numbers(part))
        else:
            raise bible.RefError(f"Am Anfang fehlt das Buch: {part}")
    ref = "; ".join(found)
    bible.parse_ref(ref)                    # versteht es auch das Programm?
    return ref


def element(text: str, show: str = "full", index: bool = True, bold: bool = False) -> str:
    """Das fertige <bible/>, mit bold in <strong>.

    Mit show="none" bleibt nur der Registereintrag; index und bold spielen dann keine Rolle."""
    out = f'<bible ref="{normalize(text)}"'
    if show != "full":
        out += f' show="{show}"'
    if not index and show != "none":
        out += ' index="no"'
    out += "/>"
    return f"<strong>{out}</strong>" if bold and show != "none" else out
