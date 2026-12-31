"""Was die Oberfläche (gui.py) ohne Fenster braucht: Einstellungen, Projekte, Aufrufe."""

import configparser
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

from lxml import etree

from mhspublish import build, markdown, spec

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
    """Ein Dokument und die zuletzt dafür getroffene Auswahl."""
    file: Path
    known: bool = False                 # steht in der Liste der bekannten Projekte
    format: str = "pdf"
    lang: str = ""                      # leer: die Hauptsprache
    show: bool = True
    nowarnings: bool = False
    title: str = ""                     # nur für die Oberfläche, nicht der Titel im Dokument
    edit: str = ""                      # Teildokument für „Im Editor öffnen“, wie in parts(); leer: das Hauptdokument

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
        self.open: list[Path] = []      # die Tabs, von links nach rechts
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
        self.open = [Path(f) for f in ini["Offen"].values()] if "Offen" in ini else [self.last] if self.last else []
        if "Viewer" in ini:
            self.viewers |= {f: ini["Viewer"][f] for f in FORMATS if ini["Viewer"].get(f)}
        for section in ini.sections():
            if section.startswith("Projekt ") and ini[section].get("datei"):
                s = ini[section]
                file = Path(s["datei"])
                self.projects[file] = Project(
                    file, s.get("bekannt") == "ja",
                    # „formate“ und „sprachen“: früher waren mehrere möglich
                    _first(FORMATS, s.get("format") or s.get("formate", "")) or "pdf",
                    _first(spec.LANGS, s.get("sprache") or s.get("sprachen", "")),
                    s.get("anzeigen", "ja") == "ja", s.get("ohne_warnungen") == "ja", s.get("titel", ""),
                    s.get("bearbeiten", ""))

    def save(self) -> None:
        yes = {True: "ja", False: "nein"}
        ini = configparser.ConfigParser(interpolation=None)
        ini["Allgemein"] = {"verzeichnis": self.directory, "editor": self.editor, "letztes": self.last or "",
                            "fenster": self.geometry}
        ini["Viewer"] = self.viewers
        ini["Offen"] = {str(number): file for number, file in enumerate(self.open, 1)}
        for number, p in enumerate(self.projects.values(), 1):
            ini[f"Projekt {number}"] = {
                "datei": p.file, "titel": " ".join(p.title.split()), "bekannt": yes[p.known], "format": p.format,
                "sprache": p.lang, "anzeigen": yes[p.show], "ohne_warnungen": yes[p.nowarnings],
                "bearbeiten": p.edit}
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
        """Aus der Liste nehmen; Dateien bleiben. Ein offenes Projekt behält seine Auswahl."""
        if file in self.open:
            self.projects[file].known = False
        else:
            self.projects.pop(file, None)


def parts(main: Path) -> list[str]:
    """Die mit <include> eingebundenen Dateien, relativ zum Hauptdokument, in der Reihenfolge des Dokuments.

    Anders als reader.read auch dann, wenn eine davon fehlerhaft ist: Gerade die will man öffnen."""
    found, seen = [], {main.resolve()}

    def scan(file: Path) -> None:
        try:
            root = etree.parse(str(file), etree.XMLParser(recover=True, no_network=True, resolve_entities=False)).getroot()
        except (OSError, etree.XMLSyntaxError):
            return
        for el in root.iter("include") if root is not None else ():
            path = file.parent / (el.get("src") or "").strip()
            if path.is_file() and path.resolve() not in seen:
                seen.add(path.resolve())
                found.append(Path(os.path.relpath(path, main.parent)).as_posix())
                scan(path)
    scan(main)
    return found


def part_label(main: Path, part: str) -> str:
    """Kurzer Name: „Marginalien_AT1.xml“ in „Marginalien.xml“ ist „AT1“."""
    name = part.removesuffix(".xml")
    return name.removeprefix(main.stem + "_") or name


def _first(known, text: str) -> str:
    return next((x for x in known if x in text.split()), "")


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


def arguments(project: Project, lang: str, force: bool = False, check: bool = False) -> list[str]:
    """Der Aufruf für das gewählte Format in dieser Sprache."""
    quiet = ["--nowarnings"] if project.nowarnings else []
    if check:
        return [str(project.file), "--check", *quiet]
    pdf = project.format == "pdf"
    return [str(project.file), "--lang", lang, *([] if pdf else [f"--{project.format}"]),
            *(["--force"] if force and pdf else []), *quiet]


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


# Für das laufende Emacs. Gemeint ist immer die XML-Datei, die dort zuletzt benutzt wurde.
_IN_BUFFER = """
(let ((buffers (cons (window-buffer (selected-window)) (buffer-list))) buffer)
  (while (and buffers (not buffer))
    (with-current-buffer (car buffers)
      (when (and buffer-file-name (derived-mode-p 'nxml-mode)) (setq buffer (car buffers))))
    (setq buffers (cdr buffers)))
  (unless buffer (error "In Emacs ist keine XML-Datei offen."))
  (with-selected-window (or (get-buffer-window buffer t) (display-buffer buffer))
    (with-current-buffer buffer
      (when buffer-read-only (error "%s ist schreibgeschützt." (buffer-name)))
      BODY)))
"""
_IN_TEXT = """
(when (save-excursion (and (re-search-backward "[<>]" nil t) (eq (char-after) ?<)))
  (error "Der Cursor steht in %s, Zeile %d, mitten in einem Tag." (buffer-name) (line-number-at-pos nil t)))
(unless (and (save-excursion (re-search-backward "<[[:alpha:]]" nil t))
             (save-excursion (re-search-forward "</" nil t)))
  (error "Der Cursor steht in %s, Zeile %d, außerhalb des Dokuments." (buffer-name) (line-number-at-pos nil t)))
"""
_BLOCKS = """
(let* ((before (buffer-substring-no-properties (line-beginning-position) (point)))
       (after (buffer-substring-no-properties (point) (line-end-position)))
       (indent (progn (string-match "\\\\`[ \\t]*" before) (match-string 0 before))))
  (undo-boundary)
  (when (and ALONE (not (string= before indent))) (insert "\\n\\n" indent))
  (insert (mapconcat 'identity '(PARTS) indent))
  (when (and ALONE (string-match-p "[^ \\t]" after)) (insert "\\n\\n" indent))
  (undo-boundary))
"""
# Das Fenster, das die Datei schon zeigt, nach vorn holen; nil, wenn es keines gibt
_RAISE = """
(let* ((buffer (find-buffer-visiting FILE))
       (window (and buffer (get-buffer-window buffer t))))
  (when (and window (display-graphic-p (window-frame window)))
    (select-frame-set-input-focus (window-frame window))
    (select-window window)
    t))
"""
_PLACE_NAME = '(format "%s, Zeile %d" (file-name-nondirectory buffer-file-name) (line-number-at-pos nil t))'

# Den Befehl führt die Befehlsschleife von Emacs aus, als hätte man ihn dort gewählt: Er kann nachfragen,
# und C-g und Undo wirken wie gewohnt. Solange wartet hier niemand auf ihn.
_COMMAND = """
(unless (bound-and-true-p mhspublish-mode)
  (error "In %s ist der MHSPublish-Modus nicht an." (buffer-name)))
(when (active-minibuffer-window) (error "Emacs wartet noch auf eine Eingabe."))
CHECK
(let ((window (selected-window)))
  (define-key global-map [mhspublish-remote]
    `(lambda () (interactive)
       (select-window ,window)
       CALL))
  (run-at-time 0 nil `(lambda ()
                        (select-frame-set-input-focus (window-frame ,window))
                        (select-window ,window)
                        (setq unread-command-events (append unread-command-events '(mhspublish-remote))))))
"""


def _environment(template: str) -> str:
    return f"(mhspublish-environment {_lisp(template)})"


def _lisp(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


# Dasselbe wie im Menü MHSPublish von mhspublish-mode.el: (Beschriftung, Aufruf oder Untermenü), None: Trennstrich
EMACS_MENU = (
    ("Environment einfügen", (
        ("Aufzählung", (
            ("Punkte", '(mhspublish-list-of-type "")'),
            ("Nummeriert: 1. 2. 3.", '(mhspublish-list-of-type "number")'),
            ("Buchstaben: a) b) c)", '(mhspublish-list-of-type "alpha")'),
            ("Römisch: i) ii) iii)", '(mhspublish-list-of-type "roman")'),
            ("Ohne Zeichen", '(mhspublish-list-of-type "plain")'),
            ("Begriffe mit Erklärung", '(mhspublish-list-of-type "terms")'),
            None,
            ("Getippte Aufzählung umwandeln", "(call-interactively 'mhspublish-convert-list)"))),
        ("Tabelle …", "(call-interactively 'mhspublish-table)"),
        ("Bild", _environment('<figure src="!">\n  <caption></caption>\n</figure>')),
        None,
        ("Bibeltext …", "(call-interactively 'mhspublish-verse)"),
        ("Längeres Zitat", _environment("<blockquote>\n  !\n</blockquote>")),
        None,
        ("Zentriert", _environment("<center>\n  !\n</center>")),
        ("Rechtsbündig", _environment("<right>\n  !\n</right>")),
        ("Absätze mit Einzug", _environment('<paragraphs style="indented">\n  !\n</paragraphs>')),
        ("Absätze mit Abstand", _environment('<paragraphs style="spaced">\n  !\n</paragraphs>')),
        None,
        ("Wörtlicher Text", _environment("<verbatim><![CDATA[\n!\n]]></verbatim>")),
        ("Abgesetzte Formel", _environment('<math display="yes">!</math>')))),
    ("Block einfügen", (
        ("Komplett", "(call-interactively 'mhspublish-bilingual)"),
        ("Nur Nummer", "(call-interactively 'mhspublish-bilingual-numbers)"))),
)


def uses_emacs(command: str) -> bool:
    """Ist der Editor ein Emacs, das sich fernsteuern lässt?"""
    return any(Path(word).name == "emacsclient" for word in _words(command))


def insert(command: str, text: str) -> str:
    """TEXT an der Cursorposition im laufenden Emacs einfügen; liefert Datei und Zeile. ValueError, wenn es nicht geht."""
    return _emacs(command, f"{_IN_TEXT}(undo-boundary) (insert {_lisp(text)}) (undo-boundary) {_PLACE_NAME}")


def insert_blocks(command: str, xml: str) -> str:
    """Wie insert, aber für ganze Absätze: so eingerückt wie die Zeile am Cursor und mit Leerzeilen abgesetzt."""
    parts = " ".join(map(_lisp, markdown.chunks(xml.strip("\n"))))
    alone = "t" if re.search(r"\n\n|\A<(textunit|list|table|blockquote|verbatim|rule|minihead)\b", xml) else "nil"
    return _emacs(command, f"{_IN_TEXT}{_BLOCKS}{_PLACE_NAME}".replace("PARTS", parts).replace("ALONE", alone))


def perform(command: str, call: str) -> str:
    """Einen Aufruf aus EMACS_MENU im laufenden Emacs auslösen und es nach vorn holen; sonst wie insert."""
    # die zweisprachigen Blöcke gehen vom Element am Cursor aus, der dabei auch im Tag stehen darf
    check = "" if "bilingual" in call else _IN_TEXT
    return _emacs(command, _COMMAND.replace("CHECK", check).replace("CALL", call) + _PLACE_NAME)


def open_window(command: str, file: Path) -> subprocess.Popen | None:
    """Datei im Editor öffnen, in Emacs in einem eigenen Fenster. Hat sie dort schon eines, kommt es nach vorn (None)."""
    if uses_emacs(command):
        try:
            if _eval(command, _RAISE.replace("FILE", _lisp(str(file)))) == "t":
                return None
        except ValueError:
            pass                            # Emacs läuft noch nicht; das regelt der Aufruf des Editors
        words = _words(command)
        if not {"-t", "-nw", "--tty"} & set(words):
            words.insert(_client(words) + 1, "-c")
            command = shlex.join(words)
    return launch(command, file)


def _emacs(command: str, body: str) -> str:
    return _eval(command, _IN_BUFFER.replace("BODY", body))


def _client(words: list[str]) -> int:
    return next(i for i, word in enumerate(words) if Path(word).name == "emacsclient")


def _eval(command: str, code: str) -> str:
    words = _words(command)
    client = _client(words)
    # von den Optionen zählt hier nur, welcher Server gemeint ist
    server = [x for i, word in enumerate(words) if re.match(r"-s|-f|--socket-name|--server-file", word)
              for x in (words[i:i + 2] if word in ("-s", "-f", "--socket-name", "--server-file") else [word])]
    try:
        # „-a false“: keinen neuen Emacs starten
        done = subprocess.run([words[client], *server, "-a", "false", "--eval", code], env=environment(),
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
    except subprocess.TimeoutExpired:
        raise ValueError("Emacs antwortet nicht.") from None
    except OSError as err:
        raise ValueError(f"emacsclient lässt sich nicht starten: {err.strerror}") from None
    if m := re.search(r"\*ERROR\*: (.*)", done.stdout + done.stderr):
        raise ValueError(m[1].strip())
    if done.returncode:
        raise ValueError("Emacs läuft nicht oder nimmt keine Verbindung an (in ~/.emacs fehlt dann server-start).")
    return done.stdout.strip().strip('"')


def _words(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return []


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
