"""Dateien schreiben und mit latexmk setzen – verträglich mit dem Skript go."""

import hashlib
import os
import re
import shutil
import subprocess
from datetime import datetime
from importlib import resources
from pathlib import Path

from mhspublish import progress

_HEADER = "%% Erzeugt von mhspublish aus "
_OLD_HEADER = "%% Erzeugt von xml2latex aus "        # früherer Name des Programms
_CHECKSUM = re.compile(r"^%% Prüfsumme: ([0-9a-f]{64})\n", re.M)
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})


class BuildError(Exception):
    pass


def base_name(xml: Path) -> str:
    """Name ohne Leerzeichen und Umlaute (wie bei neues_projekt)."""
    return re.sub(r"[^A-Za-z0-9_-]+", "_", xml.stem.translate(_UMLAUTS)).strip("_") or "dokument"


def part_name(name: str, xml: Path) -> str:
    """Name eines Teils wie bei neues_projekt; go findet ihn auch über die Kurzform."""
    part = base_name(xml)
    return part if part.startswith(f"{name}_") else f"{name}_{part}"    # buch_eins.xml heißt schon richtig


def _hash(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def is_ours(text: str) -> bool:
    return text.startswith((_HEADER, _OLD_HEADER))


def is_untouched(text: str) -> bool:
    """Stammt die Datei von mhspublish und wurde seither nicht von Hand geändert?"""
    m = _CHECKSUM.search(text)
    return is_ours(text) and bool(m) and _hash(text[m.end():]) == m[1]


def _edited(path: Path) -> bool:
    return path.exists() and not is_untouched(path.read_text(encoding="utf-8", errors="replace"))


def write_files(directory: Path, files: list, force: bool) -> dict[str, int]:
    """Schreibt Hauptdatei und Teile; gibt je Datei die Anzahl der Kopfzeilen zurück.

    Ist eine davon von Hand geändert, bleiben ohne --force alle unverändert.
    """
    edited = [f.name for f in files if _edited(directory / f"{f.name}.tex")]
    if edited and not force:
        raise BuildError(
            f"{', '.join(f'{name}.tex' for name in edited)} wurde von Hand geändert (oder stammt nicht von "
            "mhspublish) und bleibt unverändert.\n"
            f"  PDF aus der geänderten Datei:  ./go\n"
            f"  Neu aus dem XML erzeugen:      mhspublish --force {files[0].source}\n"
            f"  (Die geänderte Fassung wird dabei in Backup/ aufgehoben.)")
    return {f.name: _write_tex(directory / f"{f.name}.tex", f.text, f.source) for f in files}


def _write_tex(path: Path, body: str, source: str) -> int:
    if _edited(path):
        backup = path.parent / "Backup"
        backup.mkdir(exist_ok=True)
        target = backup / f"{path.name}.vor_mhspublish_{datetime.now():%Y%m%d_%H%M%S_%f}"
        shutil.copy2(path, target)
        print(f"Bisherige Fassung gesichert: Backup/{target.name}")
    head = (f"{_HEADER}{source}\n"
            "%% Änderungen von Hand sind erlaubt: mhspublish erkennt sie und überschreibt\n"
            "%% die Datei dann nur noch mit --force.\n")
    text = f"{head}%% Prüfsumme: {_hash(body)}\n{body}"
    path.write_text(text, encoding="utf-8")
    return text[:len(text) - len(body)].count("\n")


def write_scripts(directory: Path, name: str, lang: str) -> list[str]:
    """Legt go und latexmkrc an, falls es sie noch nicht gibt."""
    created = []
    for filename in ("go", "latexmkrc"):
        path = directory / filename
        if path.exists():
            text = path.read_text(encoding="utf-8", errors="replace")
            if not re.search(rf"\b{re.escape(name)}\b", text):
                print(f"Hinweis: {filename} gehört zu einem anderen Dokument und setzt {name}.tex nicht.")
            elif filename == "go" and "latexmk ${NAME}.tex" in text:
                print(f"Hinweis: go ist älter und schreibt noch {name}.pdf ohne Sprache im Namen. "
                      "Wird es gelöscht, entsteht es neu.")
            continue
        text = resources.files("mhspublish").joinpath("templates", filename).read_text(encoding="utf-8")
        text = text.replace("Generisch", name)
        if lang != "de":
            text = text.replace('DOCLANG="de"\n', f'DOCLANG="{lang}"\n').replace("Standard: 'de'", f"Standard: '{lang}'")
            text = text.replace("// 'de'", f"// '{lang}'")
        path.write_text(text, encoding="utf-8")
        if filename == "go":
            path.chmod(0o755)
        created.append(filename)
    return created


def pdf_name(name: str, lang: str) -> str:
    """Rumpf des PDFs und seiner Hilfsdateien, wie bei HTML und EPUB mit der Sprache."""
    return f"{name}_{lang.upper()}"


def make_pdf(directory: Path, name: str, lang: str, registers: list[str] = (), parts: list[str] = ()) -> bool:
    """Wie ein Komplettlauf von go, aber ohne Backup und PDF-Anzeige."""
    if not shutil.which("latexmk"):
        raise BuildError("latexmk ist nicht installiert; das LaTeX wurde trotzdem erzeugt.")
    lang_file, partial = directory / f"{name}.lang", directory / f"{name}.partial"
    out = pdf_name(name, lang)
    pdf = directory / f"{out}.pdf"
    command = "\\def\\SETLANG" + lang.upper() + "{}"
    rc = directory / "latexmkrc"
    own_rc = rc.exists() and re.search(rf"\b{re.escape(name)}\b", rc.read_text(encoding="utf-8", errors="replace"))
    # Dieselben Einstellungen wie go; nur wenn latexmkrc zu einem anderen Dokument gehört, eigene
    latexmk = ["latexmk", f"-jobname={out}", f"{name}.tex"] if own_rc else [
               "latexmk", "-norc", "-pdf",
               "-e", "$max_repeat=6; $bibtex_use=2; $makeindex='makeindex -s mhs.ist %O -o %D %S';",
               "-e", f"$pre_tex_code='{command}';",
               "-e", "$pdflatex='pdflatex -interaction=nonstopmode -file-line-error %O %P';", f"-jobname={out}",
               f"{name}.tex"]
    pages = _page_count(directory / f"{out}.log")
    previous = lang_file.read_text().strip() if lang_file.exists() else None
    if previous != lang:
        # Verweise und Verzeichnisse hängen von der Sprache ab
        for ending in "aux bbl bcf blg fdb_latexmk fls log out pdf run.xml toc".split():
            (directory / f"{out}.{ending}").unlink(missing_ok=True)
        for part in parts:
            (directory / f"{part}.aux").unlink(missing_ok=True)
        for register in registers:
            for ending in ("idx", "ind", "ilg"):
                (directory / f"{register}.{ending}").unlink(missing_ok=True)
    if partial.exists():
        pdf.unlink(missing_ok=True)
    watch = progress.Latexmk({part: part.removeprefix(f"{name}_") for part in parts}, pages)
    with progress.step("latexmk", brief=True), subprocess.Popen(
            latexmk, cwd=directory, env={**os.environ, "GO_LANG": lang},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as run:
        try:
            while data := run.stdout.read1(65536):
                watch.feed(data)
        except BaseException:
            run.kill()
            raise
    if run.returncode == 0:
        partial.unlink(missing_ok=True)
        lang_file.write_text(lang + "\n")
    return run.returncode == 0


def _page_count(log: Path) -> int:
    """Seitenzahl des letzten Laufs, 0 wenn unbekannt."""
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    m = re.search(r"^Output written on .*\((\d+) pages?", text, re.M)
    return int(m[1]) if m else 0


def latex_errors(log: Path, files: list, offsets: dict[str, int]) -> list[str]:
    """Fehlermeldungen aus dem Protokoll, zurückgeführt auf die XML-Zeile."""
    if not log.exists():
        return ["LaTeX hat kein Protokoll geschrieben."]
    text = log.read_text(encoding="utf-8", errors="replace")
    out = []
    by_name = {f.name: f for f in files}
    names = "|".join(re.escape(n) for n in by_name)
    for m in re.finditer(rf"^(?:\./)?({names})\.tex:(\d+): (.+)$", text, re.M):
        name, tex_line = m[1], int(m[2])
        source = by_name[name].mapping.get(tex_line - offsets[name])
        where = f"{source[0]}, bei Zeile {source[1]}" if source else "Präambel"
        # "l.12 ... \\befehl": der letzte Befehl vor dem Umbruch ist der Auslöser
        culprit = re.search(r"^l\.\d+ (.*)$", text[m.end():m.end() + 600], re.M)
        command = re.search(r"(\\[A-Za-z@]+)\s*$", culprit[1]) if culprit else None
        what = m[3] + (f" {command[1]}" if command and "Undefined" in m[3] else "")
        line = f"{where}: {what} ({name}.tex:{tex_line})"
        if line not in out:
            out.append(line)
    return out[:10] or [f"Details in {log.name}"]
