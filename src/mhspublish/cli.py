"""Kommandozeile."""

import argparse
import configparser
import sys
from pathlib import Path

from mhspublish import __version__, bible, build, checker, config, hilfe, htmlwriter, progress, reader, schema, spec, writer
from mhspublish.latex2ebook import app


_DESCRIPTION = """Erzeugt aus XML ein LaTeX-Dokument und ein PDF, eine Webseite oder ein E-Book.

  mhspublish text.xml               LaTeX und PDF
  mhspublish text.xml --epub        E-Book text_DE.epub
  mhspublish text.xml --html        Webseite text_DE.html
  mhspublish altes.tex --epub       E-Book aus einem vorhandenen LaTeX-Dokument
  mhspublish altes.ini              dasselbe mit einer Konfiguration von LaTeX2Ebook"""


class _Print(argparse.Action):
    """Das Ergebnis von const ausgeben und enden; datei ist dann nicht nötig."""

    def __call__(self, parser, namespace, values, option_string=None):
        try:
            if text := self.const(*([values] if self.nargs is None else [])):
                print(text)
        except (ValueError, OSError) as err:
            parser.exit(1, f"{err}\n")
        parser.exit()


def _gui() -> str:
    try:
        from mhspublish import gui          # erst hier: tkinter gibt es nicht überall
    except ImportError as err:
        raise OSError(f"Für die Oberfläche fehlt tkinter (Paket python3-tk): {err}") from None
    gui.main()
    return ""


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="mhspublish", description=_DESCRIPTION, add_help=False,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("datei", type=Path, help="XML-Datei, altes LaTeX-Dokument oder INI-Datei von LaTeX2Ebook")
    p.add_argument("--lang", choices=spec.LANGS, help="Sprache der Ausgabe (Standard: Sprache des Dokuments)")
    p.add_argument("--epub", action="store_true", help="E-Book erzeugen, kein PDF")
    p.add_argument("--html", action="store_true", help="Webseite erzeugen, kein PDF")
    p.add_argument("--tex", action="store_true", help="nur LaTeX erzeugen, kein PDF")
    p.add_argument("--check", action="store_true", help="nur prüfen, nichts schreiben")
    p.add_argument("--nowarnings", action="store_true", help="keine Warnungen, etwa zu leeren Angaben in <meta>")
    p.add_argument("--force", action="store_true", help="von Hand geänderte .tex-Datei ersetzen (mit Sicherung)")
    p.add_argument("--emacs", action=_Print, nargs=0, const=schema.emacs,
                   help="Zeilen für ~/.emacs anzeigen (Vervollständigung beim Schreiben)")
    p.add_argument("--cjhebrew", action=_Print, const=bible.from_cjhebrew, metavar="EINGABE",
                   help="cjhebrew-Eingabe als hebräische Zeichen ausgeben (--cjhebrew=…)")
    p.add_argument("--explain", action=_Print, const=hilfe.explain, metavar="ELEMENT",
                   help="Hilfe zu einem Element, auch ELEMENT@ATTRIBUT (F1 in Emacs)")
    p.add_argument("--gui", action=_Print, nargs=0, const=_gui, help="Oberfläche öffnen: Projekte wählen und umwandeln")
    p.add_argument("--version", action="version", version=__version__, help="Version anzeigen")
    p.add_argument("-h", "--help", action="help", help="diese Hilfe anzeigen")
    args = p.parse_args(argv)
    progress.current = progress.Progress()
    if progress.current.mode == "lines" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)     # Meldungen und Fortschritt in der richtigen Folge
    try:
        return _from_latex(args) if args.datei.suffix.lower() in (".tex", ".ini") else _from_xml(args)
    except reader.XmlError as err:
        for message in err.messages:
            print(message, file=sys.stderr)
        return 1
    except (build.BuildError, config.ConfigError, OSError) as err:
        print(err, file=sys.stderr)
        return 1


def _from_latex(args) -> int:
    """Der Weg von LaTeX2Ebook für Dokumente, die es nur als LaTeX gibt."""
    path = args.datei
    if args.tex or args.check or args.force:
        raise build.BuildError("--tex, --check und --force gibt es nur für XML.")
    targets = [t for t in ("html", "epub") if getattr(args, t)]
    if not path.is_file():
        raise build.BuildError(f"Datei nicht gefunden: {path}")
    if path.suffix.lower() == ".ini":
        jobs = [lambda t=t: app.convert_ini(path, t, args.lang) for t in targets or [None]]
    else:
        if build.is_ours(path.read_text(encoding="utf-8", errors="replace")):
            raise build.BuildError(f"{path.name} ist aus XML entstanden. Das E-Book kommt direkt aus der XML-Datei: "
                                   f"mhspublish {path.stem}.xml --epub")
        if not targets:
            raise build.BuildError("Aus .tex entsteht ein E-Book oder eine Webseite; bitte --epub oder --html angeben.")
        conf = config.Config.load(path.resolve().parent)
        jobs = [lambda t=t: app.convert_tex(path.resolve(), t, args.lang or "de", conf) for t in targets]
    for job in jobs:
        try:
            print(f"{job().name} geschrieben.")
        except (ValueError, configparser.Error) as err:
            raise build.BuildError(f"{path.name}: {err}") from None
    return 0


def _from_xml(args) -> int:
    path = args.datei
    directory, name = path.resolve().parent, build.base_name(path)
    with progress.step("XML wird gelesen und geprüft", brief=True):
        root = reader.read(path)
        conf = config.Config.load(directory)
        errors = checker.check(root, path.name, conf)
    if errors:
        raise reader.XmlError(errors)
    if not args.nowarnings:
        for message in checker.warnings(root, path.name):
            print(message, file=sys.stderr)
    langs = spec.doc_langs(root)
    lang = args.lang or langs[0]
    if lang not in langs:
        raise build.BuildError(f"{path.name} enthält keine Fassung „{lang}“ (vorhanden: {', '.join(langs)}).")
    if args.check:
        print("Keine Fehler gefunden.")
        return 0

    notes = []
    for target in ("html", "epub"):
        if getattr(args, target):
            file = directory / f"{name}_{lang.upper()}.{target}"
            with progress.step({"html": "Webseite", "epub": "E-Book"}[target]):
                out = htmlwriter.write(root, conf, lang, target, path.name)
                progress.current.detail(f"{file.name} wird geschrieben")
                if target == "html":
                    file.write_text(htmlwriter.page(out, conf, lang), encoding="utf-8")
                else:
                    htmlwriter.write_epub(out, conf, lang, file)
            print(f"{file.name} geschrieben.")
            notes += [n for n in out.notes if n not in notes]
    for note in notes:
        print(f"Hinweis: {note}")
    if (args.html or args.epub) and not args.tex:
        return 0

    with progress.step("LaTeX wird erzeugt", brief=True):
        output = writer.write(root, conf, name, path.name)
    offsets = build.write_files(directory, output.files, args.force)
    parts = [f.name for f in output.files[1:]]
    created = build.write_scripts(directory, name, langs[0])
    both = f" ({' und '.join(langs)})" if len(langs) > 1 else ""  # die .tex enthält immer alle Sprachen
    print(f"{name}.tex geschrieben{both}" + (f", {' und '.join(created)} angelegt." if created else "."))
    if parts:
        print(f"Teile: {', '.join(parts)} (einzeln setzen: ./go {parts[0].removeprefix(name + '_')})")
    if args.tex:
        return 0
    if not build.make_pdf(directory, name, lang, writer.registers(root, conf), parts):
        print("LaTeX meldet Fehler:", file=sys.stderr)
        for line in build.latex_errors(directory / f"{build.pdf_name(name, lang)}.log", output.files, offsets):
            print("  " + line, file=sys.stderr)
        return 1
    print(f"{build.pdf_name(name, lang)}.pdf gesetzt ({lang}).")
    return 0
