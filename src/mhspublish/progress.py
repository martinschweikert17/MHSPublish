"""Anzeigen, was gerade geschieht.

Im Terminal eine Zeile, die sich laufend erneuert und am Ende verschwindet; in Emacs, wo das nicht geht,
eine Zeile je Schritt. Wird die Ausgabe umgeleitet, erscheint nichts. Alles geht auf die Fehlerausgabe.
"""

import os
import re
import shutil
import sys
import time
from contextlib import contextmanager


class Progress:
    def __init__(self, stream=None, mode: str | None = None):
        """mode: „live“, „lines“ oder „“ (nichts); ohne Angabe richtet es sich nach der Ausgabe."""
        self.stream = stream or sys.stderr
        self.mode = _mode(self.stream) if mode is None else mode
        self.began = self.step_began = time.monotonic()
        self.text, self.in_line, self.drawn = "", False, 0.0

    def start(self, text: str, brief: bool = False) -> None:
        """Ein neuer Schritt. Kurze Schritte (brief) stehen nur im Terminal."""
        self.stop()
        self.text, self.step_began = text, time.monotonic()
        if self.mode == "live":
            self._draw(text)
        elif self.mode == "lines" and not brief:
            self._write(text)
            self.in_line = True

    def detail(self, text: str, mark: str = "") -> None:
        """Wo der Schritt gerade ist; mark kommt in Emacs an das Ende der Zeile."""
        if self.mode == "live" and self.text and time.monotonic() - self.drawn > 0.1:
            self._draw(f"{self.text} … {text}")
        elif self.in_line and mark:
            self._write(f" … {mark}")

    def stop(self) -> None:
        if self.mode == "live" and self.text:
            self._write("\r\x1b[K")
        elif self.in_line:
            self._write(f" … fertig nach {_duration(time.monotonic() - self.step_began)}\n")
        self.text, self.in_line = "", False

    def _draw(self, text: str) -> None:
        self.drawn = time.monotonic()
        line = f"{text} … {_duration(self.drawn - self.began)}"
        self._write("\r" + line[:shutil.get_terminal_size().columns - 1] + "\x1b[K")

    def _write(self, text: str) -> None:
        self.stream.write(text)
        self.stream.flush()


def _mode(stream) -> str:
    if mode := os.environ.get("MHSPUBLISH_PROGRESS"):       # von der Oberfläche
        return mode
    terminal = stream.isatty()
    if terminal and os.environ.get("TERM", "dumb") != "dumb":
        return "live"
    return "lines" if terminal or "compile" in os.environ.get("INSIDE_EMACS", "") else ""


def _duration(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


current = Progress(mode="")         # main() stellt die richtige Anzeige ein


@contextmanager
def step(text: str, brief: bool = False):
    current.start(text, brief)
    try:
        yield
    finally:
        current.stop()


_EVENT = re.compile(rb"Run number (\d+) of rule '([^'\n]+)'"        # latexmk
                    rb"|\((?:\./)?([^\s()]+)\.tex\b"                # LaTeX öffnet eine Datei
                    rb"|\[(\d+)(?=[^\d])"                           # LaTeX gibt eine Seite aus
                    rb"|Output written on [^\n]*?\((\d+) pages?")


class Latexmk:
    """Liest die Ausgabe von latexmk mit. pages: Seitenzahl vom letzten Mal, falls bekannt."""

    def __init__(self, parts: dict[str, str], pages: int = 0):
        self.parts, self.total = parts, pages       # Dateiname -> Name in der Anzeige
        self.rest = b""
        self._reset()

    def _reset(self):
        self.part, self.count, self.number, self.candidate = "", 0, None, None

    def feed(self, data: bytes) -> None:
        self.rest += data
        end = 0
        for m in _EVENT.finditer(self.rest):
            end = m.end()
            if m[1]:
                self._rule(int(m[1]), m[2].decode("utf-8", "replace"))
            elif m[3]:
                name = self.parts.get(m[3].decode("utf-8", "replace"))
                if name:
                    self.part = name
                    self._show(name)
            elif m[4]:
                self._page(int(m[4]))
            else:
                self.total = int(m[5])
        self.rest = self.rest[max(end, len(self.rest) - 300):]     # Angefangenes für das nächste Mal

    def _rule(self, run: int, rule: str) -> None:
        self._reset()
        program, _, file = rule.partition(" ")
        if "latex" in program:
            current.start(f"LaTeX, {run}. Durchgang")
        elif program in ("biber", "bibtex"):
            current.start(f"Literaturverzeichnis ({program})")
        elif program == "makeindex":
            current.start(f"Register {file.removesuffix('.idx')}", brief=True)
        else:
            current.start(rule, brief=True)

    def _page(self, number: int) -> None:
        # Auch in Meldungen kommt [12] vor. Eine Seite ist es, wenn die Zählung weitergeht oder neu beginnt
        if self.number is not None and number not in (1, self.number + 1, (self.candidate or -1) + 1):
            self.candidate = number
            return
        self.number, self.candidate = number, None
        self.count += 1
        of = f" von {self.total}" if self.total >= self.count else ""
        self._show("" if self.parts or self.count % 100 else f"Seite {self.count}", f"Seite {self.count}{of}")

    def _show(self, mark: str, page: str = "") -> None:
        current.detail(" … ".join(filter(None, (self.part, page))), mark)
