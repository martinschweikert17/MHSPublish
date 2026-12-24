"""Bibel-Modul: Stellenangaben, Hebräisch für cjhebrew, Griechisch, Kürzel."""

import csv
import re
import subprocess
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path

ELEMENTS = frozenset("bible verse vn hl version printversions hebrew greek translit yhwh".split())


def used(root, config) -> bool:
    return config("bible", "load") == "yes" or next(root.iter(*ELEMENTS), None) is not None


# ------------------------------------------------------------------ Bibelstellen

class RefError(ValueError):
    pass


@dataclass(frozen=True)
class Place:
    book: str
    where: str      # Argument für bibleref: "(3:17)", "(2:15)-(3:19)", "(3:)" oder ""
    joined: str     # wie es an die vorige Stelle anschließt: "" | "book" | "chapter" | "verse"


_BOOK = re.compile(r"((?:[1-4]\s*)?[^\W\d_]+)\.?(?=\s|\d|$)\s*(.*)\Z", re.S)
_VERSE = r"\d+(?:ff|[a-z])?"
_CHAPTERS = re.compile(r"(\d+):?(?:-(\d+):?)?\Z")
_VERSES = re.compile(rf"(\d+):({_VERSE}(?:-(?:\d+:)?{_VERSE})?(?:[.,]{_VERSE}(?:-(?:\d+:)?{_VERSE})?)*)\Z")


def parse_ref(ref: str) -> list[Place]:
    """„Dt 28:18.21-22; 30:1; Ex 7:26-8:11“ in einzelne Stellen zerlegen."""
    places, book = [], None
    for group in ref.replace("–", "-").split(";"):
        rest = " ".join(group.split())
        if not rest:
            raise RefError("leere Angabe")
        joined = "chapter" if places else ""
        m = _BOOK.match(rest)
        if m:
            book, rest = _book_code(m[1]), m[2]
            joined = "book" if places else ""
        if book is None:
            raise RefError("am Anfang fehlt das Buch, z. B. „Gn 3:17“")
        rest = rest.replace(" ", "")
        if not rest:
            places.append(Place(book, "", joined))
            continue
        m = _CHAPTERS.match(rest)
        if m:
            places.append(Place(book, f"({m[1]}-{m[2]}:)" if m[2] else f"({m[1]}:)", joined))
            continue
        m = _VERSES.match(rest)
        if not m:
            if re.match(r"\d+,\d", rest):
                raise RefError(f"„{rest}“: Kapitel und Vers bitte mit Doppelpunkt trennen, z. B. „3:17“")
            raise RefError(f"„{rest}“ ist nicht verständlich; möglich sind z. B. 3, 3-4, 3:17, 3:17-19, "
                           "3:17.19, 2:15-3:19")
        chapter = m[1]
        for verses in re.split(r"[.,]", m[2]):
            start, _, end = verses.partition("-")
            if ":" in end:
                where = f"({chapter}:{start})-({end})"
            else:
                where = f"({chapter}:{verses})"
            places.append(Place(book, where, joined))
            joined = "verse"
            if ":" in end:
                chapter = end.split(":")[0]
    return places


def chapters(where: str) -> str:
    """Nur die Kapitel einer Stelle, für show="ch": "(3:16)" -> "(3:)", "(2:15)-(3:19)" -> "(2-3:)"."""
    found = re.findall(r"\((\d+)", where)
    if len(found) == 2 and found[0] != found[1]:
        return f"({found[0]}-{found[1]}:)"
    if "-" in where and where.endswith(":)"):
        return where
    return f"({found[0]}:)" if found else where


def has_verses(where: str) -> bool:
    return bool(where) and not where.endswith(":)")


def _book_code(name: str) -> str:
    """1S -> IS, 2 Kön -> IIKön"""
    m = re.match(r"([1-4])\s*(.*)", name)
    return ("", "I", "II", "III", "IV")[int(m[1])] + m[2] if m else name


@lru_cache
def kpse(name: str) -> Path | None:
    try:
        found = subprocess.run(["kpsewhich", name], capture_output=True, text=True).stdout.strip()
    except OSError:
        return None
    return Path(found) if found else None


def _read(name: str) -> str:
    path = kpse(name)
    return path.read_text(encoding="utf-8", errors="replace") if path else ""


@lru_cache
def known_books() -> frozenset:
    """Alle Buchkürzel aus bibleref, bibleref-german und der eigenen bibleref.tex."""
    text = "".join(re.sub(r"(?m)^\s*%.*$", "", _read(f))
                   for f in ("bibleref.sty", "bibleref-german.sty", "bibleref.tex"))
    return frozenset(re.findall(r"\\br@([^\W\d_]+)", text)) | frozenset(
        re.findall(r"\\addbiblebook\{([^}#]+)\}", text))


@lru_cache
def version_names() -> dict[str, str]:
    """Kürzel der Bibelübersetzungen mit ausgeschriebenem Namen."""
    return dict(re.findall(r"(?m)^\s*\\DeclareBibleName\{([^}#]+)\}\{([^}]*)\}", _read("übersetzungen.tex")))


DEFAULT_STYLE = {"de": "LThK", "en": "jerusalem"}


@lru_cache
def _styles() -> dict[tuple[str, str], tuple[str, str]]:
    """(Kürzel, Stil) -> (kurzer Name, langer Name), für das E-Book."""
    text = resources.files("mhspublish").joinpath("latex2ebook", "data", "bibleref.csv").read_text(encoding="utf-8")
    rows = [[c.strip() for c in row] for row in csv.reader(text.splitlines()) if len(row) >= 4]
    return {(_canonical(code), style.lower()): (short, long) for code, style, short, long, *_ in rows}


@lru_cache
def _aliases() -> dict[str, str]:
    text = _read("bibleref-german.sty") + _read("bibleref.sty")
    return dict(re.findall(r"(?m)^\s*\\(?:newcommand\*?|def|brg@providecs)\s*\{?\\?br@([^\W_]+)\}?\{\\br@([^\W\d_]+)\}", text))


def _canonical(code: str) -> str:
    """Gn, Gen und 1Mo stehen alle für Genesis."""
    seen = set()
    while code in _aliases() and code not in seen:
        seen.add(code)
        code = _aliases()[code]
    return code


@lru_cache
def _own_books() -> dict[str, list[str]]:
    """Eigene Bücher aus bibleref.tex: zuerst der deutsche, dann der englische Name."""
    names = {}
    for code, name in re.findall(r"(?m)^\s*\\addbiblebook\{([^}#]+)\}\{([^}#]+)\}", _read("bibleref.tex")):
        names.setdefault(code, []).append(name)
    return names


@lru_cache
def _english_full() -> dict[str, str]:
    """Volle englische Buchnamen aus \\brfullname in bibleref.sty: Kürzel -> Name."""
    block = re.search(r"\\newcommand\*\{\\brfullname\}\{%(.*?)\}\s*\n\\brfullname", _read("bibleref.sty"), re.S)
    names = {}
    for code, text in re.findall(r"\\def\\br@(\w+)\{(.*?)\}%?$", block[1] if block else "", re.M):
        text = re.sub(r"\\BR(?:book|epistle)numberstyle\{(\d)\}", r"\1 ", text)
        names[code] = " ".join(re.sub(r"\\BR\w+", "", text).split())
    return names


def has_style(style: str) -> bool:
    return any(known == style.lower() for _, known in _styles())


def book_name(code: str, style: str, lang: str, long: bool) -> str:
    if code in _own_books():
        names = _own_books()[code]
        return names[0 if lang == "de" else -1]
    if long and lang == "en" and _canonical(code) in _english_full():
        return _english_full()[_canonical(code)]
    names = _styles()
    found = names.get((_canonical(code), style.lower())) or names.get((_canonical(code), DEFAULT_STYLE[lang].lower()))
    return re.sub(r"\A(\d)(?=[^\W\d])", r"\1 ", found[long]) if found else code


def known_versions() -> frozenset:
    return frozenset(version_names())


# --------------------------------------------------------------------- Hebräisch

_CONSONANTS = {
    "א": "'", "ב": "b", "ג": "g", "ד": "d", "ה": "h", "ו": "w", "ז": "z", "ח": ".h", "ט": ".t", "י": "y",
    "כ": "k", "ך": "K", "ל": "l", "מ": "m", "ם": "M", "נ": "n", "ן": "N", "ס": "s", "ע": "`", "פ": "p",
    "ף": "P", "צ": ".s", "ץ": ".S", "ק": "q", "ר": "r", "ש": "/s", "ת": "t",
}
_DAGESH, _HOLAM, _PATAH, _SHIN, _SIN = "\u05bc", "\u05b9", "\u05b7", "\u05c1", "\u05c2"
_VOWELS = {
    "\u05b0": ":", "\u05b1": "E:", "\u05b2": "a:", "\u05b3": "A:", "\u05b4": "i", "\u05b5": "e", "\u05b6": "E",
    _PATAH: "a", "\u05b8": "A", "\u05c7": "A", _HOLAM: "o", "\u05ba": "o", "\u05bb": "u",
}
_SIGNS = {"\u05be": "--", "\u05c3": ";", " ": " ", "\n": "\n"}
# Meteg, Rafe, Akzente, Geresch und unsichtbare Steuerzeichen kennt cjhebrew nicht
_DROP = re.compile("[\u0591-\u05af\u05bd\u05bf\u05c0\u05c4\u05c5\u05f3\u05f4\u034f\u200b-\u200f\u2060\ufeff]")


def to_cjhebrew(text: str) -> str:
    """Unicode-Hebräisch in die Eingabeform von cjhebrew umsetzen."""
    text = _DROP.sub("", unicodedata.normalize("NFKD", text.strip()))
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    letters = re.findall("([^\u05b0-\u05bc\u05c1\u05c2\u05c7])([\u05b0-\u05bc\u05c1\u05c2\u05c7]*)", text)
    if "".join(a + b for a, b in letters) != text:
        raise ValueError("Vokalzeichen ohne Konsonant")
    out, previous = [], ""
    for i, (letter, marks) in enumerate(letters):
        if letter in _SIGNS and not marks:
            out.append(_SIGNS[letter])
            previous = ""
            continue
        if letter not in _CONSONANTS:
            raise ValueError(f"„{letter}“ ist kein hebräischer Buchstabe")
        code = _CONSONANTS[letter]
        if letter == "ש":
            code = "+s" if _SHIN in marks else ",s" if _SIN in marks else "/s"
        vowels = [v for v in marks if v in _VOWELS]
        last = i + 1 == len(letters) or letters[i + 1][0] in _SIGNS
        if letter == "ו" and _DAGESH in marks and not vowels and not previous:
            code = "U"
        elif letter == "ו" and vowels == [_HOLAM] and _DAGESH not in marks and not previous:
            code = "O"
        else:
            if _DAGESH in marks:
                code += "*"
            if last and i and vowels == [_PATAH] and (letter in "חע" or letter == "ה" and _DAGESH in marks):
                code = "/a" + code          # Patach furtivum steht vor dem Konsonanten
            else:
                code += "".join(_VOWELS[v] for v in vowels)
        out.append(code)
        previous = "".join(vowels)          # nach einem Vokal ist Waw ein Konsonant
    return "".join(out)


# Umkehrung, nach den Ligaturen der Schrift cjhbltx; S, W, x, T, v und Z sind Kurzformen
_LETTERS = {code: letter for letter, code in _CONSONANTS.items()} | {
    "+s": "ש" + _SHIN, "S": "ש" + _SHIN, ",s": "ש" + _SIN, "W": "ש" + _SIN, "x": "ח", "T": "ט", "v": "צ", "Z": "ץ"}
_FINAL = {"כ": "ך", "מ": "ם", "נ": "ן", "פ": "ף", "צ": "ץ"}
_POINTS = {code: sign for sign, code in reversed(_VOWELS.items())}
_CODE = re.compile(
    r"(?P<furtive>/a)?(?P<letter>[.][htsS]|[+,/]s|['`bgdhwzyklmnpqrtsKMNPSWxTvZ])(?P<dagesh>[*])?"
    r"(?P<vowel>[EaA]:|[:ieEaAou])?(?P<join>[|!])?"
    r"|(?P<waw>[OU])(?P<after>[:ieEaAou])?|(?P<sign>--|;| )")


def from_cjhebrew(code: str) -> str:
    """Eingabeform von cjhebrew in Unicode umsetzen; am Wortende entstehen Endbuchstaben wie im PDF."""
    code, out, i = " ".join(code.split()), [], 0
    while i < len(code):
        m = _CODE.match(code, i)
        if not m:
            raise ValueError(f"„{code[i:i + 5]}“ ist in cjhebrew nicht vorgesehen")
        i = m.end()
        if m["sign"]:
            out.append({"--": "\u05be", ";": "\u05c3"}.get(m["sign"], " "))
        elif m["waw"]:
            out.append("ו" + (_HOLAM if m["waw"] == "O" else _DAGESH) + _POINTS.get(m["after"], ""))
        else:
            letter = _LETTERS[m["letter"]]
            at_end = i == len(code) or code[i] in " -;"
            if m["join"] == "!" or (at_end and not m["join"] and not m["dagesh"]
                                    and m["vowel"] in (None, *((":", "A") if letter == "כ" else ()))):
                letter = _FINAL.get(letter, letter)
            out.append(letter + (_DAGESH if m["dagesh"] else "") + (_PATAH if m["furtive"] else "")
                       + _POINTS.get(m["vowel"], ""))
    return unicodedata.normalize("NFC", "".join(out))


# Eigene Wortregister: <printindex name="hebrew"/>, <printindex name="greek"/>
WORD_REGISTERS = ("hebrew", "greek")
_ALPHABETS = "אבגדהוזחטיכלמנסעפצקרשת", "αβγδεζηθικλμνξοπρστυφχψω"
_ORDER = {ord(letter): chr(ord("a") + i) for alphabet in _ALPHABETS for i, letter in enumerate(alphabet)}
_ORDER |= {ord(final): _ORDER[ord(letter)] for letter, final in (*_FINAL.items(), ("σ", "ς"))} | {0x5be: " "}


def alphabetical(text: str) -> str:
    """Sortierschlüssel nach dem hebräischen bzw. griechischen Alphabet: א und α werden zu a, ב und β zu b usw."""
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c)).translate(_ORDER)


def complete_hebrew(root) -> None:
    """Fehlen in <hebrew> die Zeichen, entstehen sie aus dem Attribut cj. Fehler darin meldet der Prüfer."""
    for el in root.iter("hebrew"):
        if not (el.text or "").strip() and not len(el) and el.get("cj"):
            try:
                el.text = from_cjhebrew(el.get("cj"))
            except ValueError:
                pass


# -------------------------------------------------------------------- Griechisch

_GREEK_LATIN = dict(zip("αβγδεζηικλμνξοπρστυφω", "abgdezeiklmnxoprstyfo")) | {
    "θ": "th", "χ": "ch", "ψ": "ps", "ς": "s"}


def greek(text: str) -> str:
    # ; und ? sind in der griechischen Kodierung vertauscht belegt
    return (unicodedata.normalize("NFC", text).replace(";", "\u037e")
            .replace("\u0387", "·").replace("\u02bc", "’").replace("\u1fbd", "’"))


def romanize(text: str) -> str:
    """Grobe Umschrift, nur zum Sortieren im Register."""
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(_GREEK_LATIN.get(c, c) for c in text if not unicodedata.combining(c))
