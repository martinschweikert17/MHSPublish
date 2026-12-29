"""Was die Oberfläche (gui.py) ohne Fenster braucht: Einstellungen, Projekte, Aufrufe."""

import configparser
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

from mhspublish import build, spec

FORMATS = ("pdf", "html", "epub")
TYPES = {"Artikel": "article", "Buch": "book", "Report": "report"}
VIEWERS = {"pdf": "okular", "html": "xdg-open", "epub": "ebook-viewer"}
EDITOR = "emacsclient -n -a emacs"

# Wie ein Editor zu einer Zeile springt
_JUMP = {**dict.fromkeys("emacsclient emacs vi vim gvim nvim nano gedit xed pluma geany".split(), ["+{line}", "{file}"]),
         "kate": ["-l", "{line}", "{file}"], "code": ["-g", "{file}:{line}"], "codium": ["-g", "{file}:{line}"],
         "pycharm": ["--line", "{line}", "{file}"]}

# Stellen in der Ausgabe: „a.xml:18: …“, „a.xml, bei Zeile 18: …“ und dahinter „(a.tex:182)“
_PLACE = re.compile(r"^\s*(?:Hinweis: )?(?P<all>(?P<file>[^:\n]+\.xml)(?::|, bei Zeile )(?P<line>\d+))"
                    r"|\((?P<all2>(?P<file2>[^():\n]+\.tex):(?P<line2>\d+))\)")


def config_file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mhspublish" / "gui.ini"


@dataclass
class Project:
    """Ein Dokument und die zuletzt dafür gewählten Kästchen."""
    file: Path
    known: bool = False                 # steht in der Liste der bekannten Projekte
    formats: list[str] = field(default_factory=lambda: ["pdf"])
    langs: list[str] = field(default_factory=list)      # leer: die Hauptsprache
    show: bool = True
    nowarnings: bool = False
    title: str = ""                     # nur für die Oberfläche, nicht der Titel im Dokument

    @property
    def name(self) -> str:
        """So heißt das Projekt in der Oberfläche."""
        return self.title or self.file.stem

    def output(self, fmt: str, lang: str) -> Path:
        return self.file.parent / f"{build.base_name(self.file)}_{lang.upper()}.{fmt}"

    def outputs(self) -> list[Path]:
        """Die schon vorhandenen Ergebnisse."""
        return [p for fmt in FORMATS for lang in spec.LANGS if (p := self.output(fmt, lang)).is_file()]


class Settings:
    """Die INI-Datei der Oberfläche."""

    def __init__(self, path: Path | None = None):
        self.path = path or config_file()
        self.directory = Path.home()
        self.editor, self.viewers = EDITOR, dict(VIEWERS)
        self.last: Path | None = None
        self.geometry = ""
        self.projects: dict[Path, Project] = {}
        self._load()

    def _load(self) -> None:
        ini = configparser.ConfigParser(interpolation=None)
        ini.read(self.path, encoding="utf-8")
        main = ini["Allgemein"] if "Allgemein" in ini else {}
        self.directory = Path(main.get("verzeichnis") or self.directory)
        self.editor = main.get("editor") or self.editor
        self.geometry = main.get("fenster", "")
        self.last = Path(main["letztes"]) if main.get("letztes") else None
        if "Viewer" in ini:
            self.viewers |= {f: ini["Viewer"][f] for f in FORMATS if ini["Viewer"].get(f)}
        for section in ini.sections():
            if section.startswith("Projekt ") and ini[section].get("datei"):
                s = ini[section]
                file = Path(s["datei"])
                self.projects[file] = Project(
                    file, s.get("bekannt") == "ja",
                    [f for f in FORMATS if f in s.get("formate", "pdf").split()],
                    [x for x in spec.LANGS if x in s.get("sprachen", "").split()],
                    s.get("anzeigen", "ja") == "ja", s.get("ohne_warnungen") == "ja", s.get("titel", ""))

    def save(self) -> None:
        yes = {True: "ja", False: "nein"}
        ini = configparser.ConfigParser(interpolation=None)
        ini["Allgemein"] = {"verzeichnis": self.directory, "editor": self.editor, "letztes": self.last or "",
                            "fenster": self.geometry}
        ini["Viewer"] = self.viewers
        for number, p in enumerate(self.projects.values(), 1):
            ini[f"Projekt {number}"] = {
                "datei": p.file, "titel": " ".join(p.title.split()), "bekannt": yes[p.known], "formate": " ".join(p.formats),
                "sprachen": " ".join(p.langs), "anzeigen": yes[p.show], "ohne_warnungen": yes[p.nowarnings]}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".neu")
        with new.open("w", encoding="utf-8") as f:
            ini.write(f)
        new.replace(self.path)          # erst wenn alles geschrieben ist

    def project(self, file: Path) -> Project:
        file = Path(os.path.abspath(file))
        return self.projects.setdefault(file, Project(file))

    def known(self) -> list[Project]:
        return sorted((p for p in self.projects.values() if p.known), key=lambda p: (p.name.lower(), str(p.file)))

    def forget(self, file: Path) -> None:
        """Aus der Liste nehmen; Dateien bleiben. Das zuletzt benutzte Projekt behält seine Kästchen."""
        if file == self.last:
            self.projects[file].known = False
        else:
            self.projects.pop(file, None)


def file_name(name: str) -> str:
    """Vorschlag für den Dateinamen aus dem Namen des Verzeichnisses."""
    return re.sub(r"\s+", "_", name.strip()) + ".xml" if name.strip() else ""


def document_title(file: Path) -> str:
    """Vorschlag für den Projekttitel: der Titel im Dokument, sonst der Dateiname."""
    try:
        root = etree.parse(str(file), etree.XMLParser(recover=True, no_network=True, resolve_entities=False)).getroot()
        found = root.find("meta/title")
    except (OSError, etree.XMLSyntaxError, AttributeError):
        found = None
    text = "" if found is None else " ".join(found.xpath("string()").split())
    return text or file.stem


def create(directory: Path, folder: str, name: str, kind: str, lang: str, title: str) -> Path:
    """Verzeichnis (falls nötig) und XML-Datei mit dem Gerüst anlegen; ValueError, wenn etwas nicht geht."""
    folder, name = folder.strip(), name.strip()
    if not directory.is_dir():
        raise ValueError(f"Das Verzeichnis gibt es nicht: {directory}")
    if not folder or folder in (".", "..") or "/" in folder:
        raise ValueError("Bitte einen Namen für das Unterverzeichnis angeben, ohne „/“.")
    if not name or "/" in name or name.startswith("."):
        raise ValueError("Bitte einen Dateinamen angeben, ohne „/“.")
    if not title.strip():
        raise ValueError("Bitte einen Titel angeben.")
    file = directory / folder / (name if name.lower().endswith(".xml") else name + ".xml")
    if file.exists():
        raise ValueError(f"{file.name} gibt es dort schon. Bitte mit Projekte → Öffnen wählen.")
    file.parent.mkdir(exist_ok=True)
    with file.open("x", encoding="utf-8") as f:
        f.write(skeleton(kind, lang, title.strip()))
    return file


def skeleton(kind: str, lang: str, title: str) -> str:
    text = title.replace("&", "&amp;").replace("<", "&lt;")
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<document type="{kind}" lang="{lang}">\n  <meta>\n'
            f"    <title>{text}</title>\n  </meta>\n\n"
            '  <textunit title="">\n\n    \n  </textunit>\n</document>\n')


def program() -> list[str]:
    """mhspublish selbst, als Binary oder aus den Quellen."""
    return [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "mhspublish"]


def runs(project: Project, langs: list[str], force: bool = False, check: bool = False) -> list[tuple[list, list]]:
    """Die nötigen Aufrufe als (Argumente, Ergebnisse). E-Book und Webseite zuerst, sie gehen schnell."""
    quiet = ["--nowarnings"] if project.nowarnings else []
    if check:
        return [([str(project.file), "--check", *quiet], [])]
    result = []
    for lang in langs:
        for formats in ([f for f in ("html", "epub") if f in project.formats], ["pdf"] if "pdf" in project.formats else []):
            if formats:
                options = [f"--{f}" for f in formats if f != "pdf"] + (["--force"] if force and "pdf" in formats else [])
                # Warnungen gelten für das ganze Dokument, einmal genügt
                result.append(([str(project.file), "--lang", lang, *options, *(["--nowarnings"] if result else quiet)],
                               [project.output(f, lang) for f in formats]))
    return result


def environment(**extra) -> dict[str, str]:
    """Umgebung für andere Programme, ohne das, was PyInstaller für dieses hier gesetzt hat."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("_PYI_", "_MEI")) and k not in ("TCL_LIBRARY", "TK_LIBRARY", "TIX_LIBRARY")}
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"      # das Binary startet sich selbst: neu auspacken
    return env | extra


def problem(command: str) -> str:
    """Warum sich COMMAND nicht starten lässt; leer, wenn es geht."""
    try:
        words = shlex.split(command)
    except ValueError:
        return "Ein Anführungszeichen ist nicht geschlossen."
    if not words:
        return "Bitte ein Programm angeben."
    return "" if shutil.which(os.path.expanduser(words[0])) else f"„{words[0]}“ gibt es hier nicht."


def places(text: str, directory: Path) -> list[tuple[int, int, Path, int]]:
    """Die Stellen in einer Zeile der Ausgabe als (Anfang, Ende, Datei, Zeile); nur vorhandene Dateien."""
    found = []
    for m in _PLACE.finditer(text):
        n = "" if m["all"] else "2"
        file = directory / m["file" + n]
        if file.is_file():
            found.append((*m.span("all" + n), file, int(m["line" + n])))
    return found


def can_jump(command: str) -> bool:
    return not problem(command) and Path(shlex.split(command)[0]).name in _JUMP


def launch(command: str, file: Path, line: int | None = None) -> subprocess.Popen:
    """COMMAND mit der Datei starten, unabhängig von diesem Programm; Editoren, die es können, bei LINE."""
    if text := problem(command):
        raise ValueError(f"{text} (Konfiguration → Einstellungen)")
    words = shlex.split(command)
    words[0] = os.path.expanduser(words[0])
    jump = _JUMP[Path(words[0]).name] if line and can_jump(command) else ["{file}"]
    try:
        return subprocess.Popen([*words, *(a.format(file=file, line=line) for a in jump)], env=environment(), start_new_session=True, cwd=file.parent,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as err:
        raise ValueError(f"{words[0]} lässt sich nicht starten: {err.strerror}") from None
