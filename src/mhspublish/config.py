"""Einstellungen aus mhspublish.ini. Alles ist optional.

Reihenfolge: Voreinstellung, ~/.config/mhspublish.ini, mhspublish.ini neben dem Dokument.
"""

import configparser
import difflib
import re
import shutil
import subprocess
from pathlib import Path

FILENAME = "mhspublish.ini"
_OLD_FILENAME = "xml2latex.ini"     # früherer Name, gilt nur, wenn die neue Datei fehlt
_LENGTH = re.compile(r"\d+(\.\d+)?pt\Z")

# Abschnitt -> Schlüssel -> (Voreinstellung, erlaubte Werte | Muster | None für beliebig)
OPTIONS = {
    "document": {
        "paper": ("a4", re.compile(r"[a-z]+\d*\Z")),
        "fontsize": ("12pt", _LENGTH),
        "twoside": ("yes", ("yes", "no")),
        "paragraphs": ("spaced", ("spaced", "indented")),
        "footnotes": ("continuous", ("continuous", "chapter")),
        "tocdepth": ("4", re.compile(r"-?\d\Z")),
        "numbering": ("yes", ("yes", "no")),
    },
    "text": {"sz": ("normal", ("normal", "aggressive", "radical"))},
    "tables": {
        "style": ("booktabs", ("booktabs", "lines", "plain")),
        "justify": ("left", ("left", "full")),
        "spacing": ("1", re.compile(r"[1-9](\.\d+)?\Z")),
    },
    "literature": {"file": ("literatur.bib", None), "style": ("authortitle", None),
                   "italic": ("ad loc.", None)},
    "bible": {
        "yhwh": ("Jahwe", ("Jahwe", "JHWH", "HERR", "hebrew")),
        "names": ("short", ("short", "long")),
        "version": ("short", ("short", "long")),
        "verse_version": ("short", ("short", "long")),
        "version_italic": ("no", ("yes", "no")),
        "showversion": ("no", ("yes", "no")),
        "showref": ("yes", ("yes", "no")),
        "style_de": ("LThK", re.compile(r"\w+\Z")),
        "style_en": ("jerusalem", re.compile(r"\w+\Z")),
        "emphasis": ("bold", ("bold", "italic")),
        "load": ("auto", ("auto", "yes")),
    },
    "ebook": {"footnotes": ("inline", ("inline", "end")), "cover": ("", None), "css": ("", None)},
    "latex": {"preamble": ("", None)},
    # je Format; leer: wie in [document]
    "pdf": {"numbering": ("", ("yes", "no"))},
    "epub": {"numbering": ("", ("yes", "no"))},
    "html": {"numbering": ("", ("yes", "no"))},
}


class ConfigError(Exception):
    pass


class Config:
    def __init__(self, directory: Path | None = None):
        self.directory = directory or Path(".")
        self._values = {(s, k): default for s, keys in OPTIONS.items() for k, (default, _) in keys.items()}
        self._dirs = {}         # Datei gilt ab dem Verzeichnis der ini, in der sie steht

    def __call__(self, section: str, key: str) -> str:
        return self._values[section, key]

    @classmethod
    def load(cls, directory: Path) -> "Config":
        config = cls(directory)
        for place in (Path.home() / ".config", directory):
            path = next((p for p in (place / FILENAME, place / _OLD_FILENAME) if p.is_file()), None)
            if path:
                config._read(path)
        return config

    def _read(self, path: Path) -> None:
        parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#",))
        try:
            parser.read_string(path.read_text(encoding="utf-8"))
        except configparser.Error as err:
            raise ConfigError(f"{path}: {err}") from None
        # Groß- und Kleinschreibung zählt bei Abschnitten und Namen nicht ([Bible] Names = …);
        # die Namen schreibt configparser schon klein
        for raw in parser.sections():
            section = raw.lower()
            if section not in OPTIONS:
                raise ConfigError(f"{path}: Unbekannter Abschnitt [{raw}].{_hint(section, OPTIONS)}")
            for key, value in parser[raw].items():
                if (section, key) == ("document", "ebook"):
                    raise ConfigError(f"{path}: Die Einstellung „ebook“ gibt es nicht mehr, bitte löschen. "
                                      "E-Books entstehen mit mhspublish --epub direkt aus dem XML.")
                if key not in OPTIONS[section]:
                    raise ConfigError(f"{path}: [{section}] kennt „{key}“ nicht.{_hint(key, OPTIONS[section])}")
                allowed = OPTIONS[section][key][1]
                if allowed == ("yes", "no"):
                    value = {"y": "yes", "n": "no"}.get(value.lower(), value)
                if isinstance(allowed, tuple) and value not in allowed:
                    raise ConfigError(f"{path}: {key} = {value}: erlaubt ist {', '.join(allowed)}.")
                if isinstance(allowed, re.Pattern) and not allowed.match(value):
                    raise ConfigError(f"{path}: {key} = {value}: ungültiger Wert.")
                self._values[section, key] = value
                self._dirs[section, key] = path.parent

    def numbered(self, target: str) -> bool:
        """Werden die Überschriften in diesem Format (pdf, epub, html) nummeriert? Einstellung numbering
        im Abschnitt des Formats, sonst in [document]."""
        return (self(target, "numbering") or self("document", "numbering")) == "yes"

    def shown(self, el, name: str) -> bool:
        """showversion, showref: das Attribut an <verse>, sonst die Einstellung in [bible]."""
        return (el.get(name) or self("bible", name)) == "yes"

    def preamble(self) -> str:
        path = self.file("latex", "preamble")
        return path.read_text(encoding="utf-8") if path else ""

    def file(self, section: str, key: str) -> Path | None:
        """Datei, die in den Einstellungen genannt ist."""
        name = self(section, key)
        if not name:
            return None
        path = self._dirs.get((section, key), self.directory) / Path(name).expanduser()
        if not path.is_file():
            raise ConfigError(f"Datei nicht gefunden: {path} (Einstellung {key} in [{section}])")
        return path

    def split_italic(self, at: str) -> list[str]:
        """Stellenangabe eines Zitats zerlegen; jedes zweite Stück steht kursiv."""
        words = [re.escape(" ".join(w.split())) for w in self("literature", "italic").split(",") if w.strip()]
        words.sort(key=len, reverse=True)
        return re.split(rf"(?<!\w)({'|'.join(words)})(?!\w)", at) if words else [at]

    def bib_files(self) -> list[str]:
        return [f.strip() for f in self("literature", "file").split(",") if f.strip()]

    def bib_paths(self) -> list[Path]:
        paths = []
        for name in self.bib_files():
            path = self.find(name)
            if path is None:
                raise ConfigError(f"Literaturdatei nicht gefunden: {name} (Abschnitt [literature] in {FILENAME})")
            paths.append(path)
        return paths

    def bib_keys(self) -> set[str]:
        keys = set()
        for path in self.bib_paths():
            text = path.read_text(encoding="utf-8", errors="replace")
            keys |= {m[1] for m in re.finditer(r"^\s*@\w+\s*\{\s*([^\s,{}]+)\s*,", text, re.M)}
        return keys

    def find(self, name: str) -> Path | None:
        path = self.directory / name
        if path.is_file():
            return path
        if shutil.which("kpsewhich"):
            found = subprocess.run(["kpsewhich", name], capture_output=True, text=True).stdout.strip()
            if found:
                return Path(found)
        return None


def _hint(word, known) -> str:
    match = difflib.get_close_matches(word, list(known), n=1)
    return f" Meinten Sie „{match[0]}“?" if match else ""
