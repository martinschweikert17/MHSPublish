"""Oberfläche: Projekte wählen, umwandeln, Ergebnisse ansehen (mhspublish --gui)."""

import codecs
import os
import queue
import re
import signal
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

from mhspublish import __version__, bible, hilfe, markdown, projects, reader, spec, stelle

_HERE = Path(__file__).parent
_XML = [("XML-Dateien", "*.xml"), ("Alle Dateien", "*")]
_LANGS = {"de": "Deutsch", "en": "Englisch"}


def main() -> None:
    try:
        root = tk.Tk(className="Mhspublish")
    except tk.TclError as err:
        raise OSError(f"Die Oberfläche braucht einen Bildschirm: {err}") from None
    App(root)
    root.mainloop()


class App:
    """Fenster mit Menü; jedes offene Projekt hat darin seinen Tab (Page)."""

    def __init__(self, root: tk.Tk, settings: projects.Settings | None = None):
        self.root = root
        self.settings = settings or projects.Settings()
        self.pages: list[Page] = []
        self.bible: BibleDialog | None = None
        self.markdown: MarkdownDialog | None = None
        self.markdown_options = markdown.Options()      # gelten bis zum Ende des Programms
        self.bible_show = "full"            # zuletzt gewählte Ausgabe einer Bibelstelle
        self.events: queue.Queue = queue.Queue()
        self.viewers: dict[Path, subprocess.Popen] = {}
        self.editors: dict[Path, subprocess.Popen] = {}

        root.title("MHSPublish")
        self.icon = tk.PhotoImage(file=_HERE / "icons" / "mhspublish.png")
        root.iconphoto(True, self.icon)
        _style(root)
        self._menu()
        self.empty = ttk.Frame(root, padding=14)
        ttk.Label(self.empty, text="Kein Projekt", style="Title.TLabel").pack(anchor="w")
        ttk.Label(self.empty, text="Mit Projekte → Neu, Öffnen oder Wählen beginnen", style="Dim.TLabel").pack(anchor="w")
        self.tabs = ttk.Notebook(root)
        self.tabs.enable_traversal()        # Strg+Tab wechselt
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self._switched())
        self.tabs.bind("<Button-1>", self._press)
        self.tabs.bind("<ButtonRelease-1>", self._release)
        self.tabs.bind("<Button-2>", lambda e: self._close_at(e))
        self.pressed: Page | None = None    # Tab, auf dessen × die Maus gedrückt wurde
        root.minsize(620, 500)
        root.geometry(self.settings.geometry if re.fullmatch(r"\d+x\d+[+-]-?\d+[+-]-?\d+", self.settings.geometry)
                      else "820x680")
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.bind("<FocusIn>", lambda e: e.widget is root and self.page and self.page.look())
        # die Tabs vom letzten Mal
        last, files = self.settings.last, [f for f in self.settings.open if f.is_file()]
        for file in files:
            self._add(self.settings.project(file))
        if last in files:
            self.tabs.select(self.pages[files.index(last)])
        self._arrange()
        self._poll()

    # ---------------------------------------------------------------- Aufbau

    def _menu(self) -> None:
        bar = tk.Menu(self.root, tearoff=False)
        self.menus = {}
        for title, items in {
            "Projekte": (("Neu …", self.new, "Ctrl+N"), ("Öffnen …", self.open, "Ctrl+O"),
                         ("Wählen", None, ""), ("Schließen", self.close, "Ctrl+W"), ("Verwalten …", self.manage, ""), None,
                         ("Beenden", self.quit, "Ctrl+Q")),
            "Konfiguration": (("Einstellungen …", self.configure, ""),),
            "Tools": (("Bibelstelle formatieren …", self.scripture, "Ctrl+B"),
                      ("Importiere MD …", self.import_markdown, "")),
            "Hilfe": (("Anleitung", lambda: self.document("anleitung"), ""),
                      ("Spickzettel", lambda: self.document("spickzettel"), ""), ("Hilfe zu einem Element …", self.explain, "F1"), None,
                      ("Über …", self.about, "")),
        }.items():
            menu = self.menus[title] = tk.Menu(bar, tearoff=False)
            for item in items:
                if item is None:
                    menu.add_separator()
                    continue
                label, command, key = item
                if command is None:         # die bekannten Projekte, bei jedem Aufklappen neu
                    self.known = tk.Menu(menu, tearoff=False, postcommand=self._fill_known)
                    menu.add_cascade(label=label, menu=self.known)
                    continue
                menu.add_command(label=label, command=command, accelerator=key.replace("Ctrl", "Strg"))
                if key:
                    sequence = f"<Control-{key[-1].lower()}>" if "+" in key else f"<{key}>"
                    self.root.bind(sequence, lambda e, c=command: c())
            bar.add_cascade(label=title, menu=menu)
        tools = self.menus["Tools"]
        tools.add_separator()
        self._emacs_menu(tools, projects.EMACS_MENU)
        # nur mit Emacs als Editor; das kann sich in den Einstellungen ändern
        tools.configure(postcommand=lambda: [
            tools.entryconfigure(label, state="normal" if projects.uses_emacs(self.settings.editor) else "disabled")
            for label, _ in projects.EMACS_MENU])
        self.root.configure(menu=bar)

    def _emacs_menu(self, menu: tk.Menu, items) -> None:
        for item in items:
            if item is None:
                menu.add_separator()
            elif isinstance(item[1], str):
                menu.add_command(label=item[0], command=lambda call=item[1]: self.perform(call))
            else:
                child = tk.Menu(menu, tearoff=False)
                self._emacs_menu(child, item[1])
                menu.add_cascade(label=item[0], menu=child)

    # ------------------------------------------------------------------ Tabs

    @property
    def page(self) -> "Page | None":
        """Der Tab, der vorn liegt."""
        return self.root.nametowidget(self.tabs.select()) if self.pages and self.tabs.select() else None

    def select(self, project: projects.Project) -> None:
        """Den Tab des Projekts nach vorn holen; gibt es ihn noch nicht, einen anlegen."""
        page = next((p for p in self.pages if p.project.file == project.file), None) or self._add(project)
        self._arrange()
        self.tabs.select(page)
        self.show_title()

    def _add(self, project: projects.Project) -> "Page":
        page = Page(self, project)
        self.pages.append(page)
        self.tabs.add(page, text=page.label())
        return page

    def _arrange(self) -> None:
        """Ohne Projekt statt der Tabs ein Hinweis, wie es losgeht."""
        shown, hidden = (self.tabs, self.empty) if self.pages else (self.empty, self.tabs)
        hidden.pack_forget()
        shown.pack(fill="both", expand=True)

    def _switched(self) -> None:
        self.settings.open = [p.project.file for p in self.pages]
        if page := self.page:
            self.settings.last = page.project.file
            page.look()
        self.save()
        self.show_title()

    def show_title(self) -> None:
        for page in self.pages:
            page.title.configure(text=page.project.name)
            self.tabs.tab(page, text=page.label())
        self.root.title(f"{self.page.project.name} – MHSPublish" if self.page else "MHSPublish")

    def close(self, page: "Page | None" = None) -> None:
        page = page or self.page
        if not page:
            return
        if page.busy:
            if not messagebox.askyesno("Projekt schließen", f"„{page.project.name}“ wird noch transformiert. "
                                       "Abbrechen und schließen?", parent=self.root):
                return
            page.cancel()
        self.pages.remove(page)
        self.tabs.forget(page)
        page.destroy()
        self._arrange()
        self._switched()

    def _page_at(self, event) -> "Page | None":
        try:
            return self.pages[self.tabs.index(f"@{event.x},{event.y}")]
        except tk.TclError:                 # neben den Tabs
            return None

    def _press(self, event):
        self.pressed = self._page_at(event) if "close" in self.tabs.identify(event.x, event.y) else None
        return "break" if self.pressed else None        # den Tab dabei nicht nach vorn holen

    def _release(self, event) -> None:
        pressed, self.pressed = self.pressed, None
        if pressed and "close" in self.tabs.identify(event.x, event.y) and self._page_at(event) is pressed:
            self.close(pressed)

    def _close_at(self, event) -> None:
        if page := self._page_at(event):
            self.close(page)

    def _poll(self) -> None:
        """Was die Threads melden, im Fenster zeigen; tkinter darf nur von hier aus bedient werden."""
        try:
            while True:
                page, kind, *data = self.events.get_nowait()
                if page in self.pages:      # sonst ist der Tab inzwischen zu
                    page.handle(kind, *data)
        except queue.Empty:
            pass
        self.root.after(80, self._poll)

    # -------------------------------------------------------------- Projekte

    def save(self) -> None:
        try:
            self.settings.save()
        except OSError as err:
            if self.page:
                self.page.say(f"Einstellungen nicht gespeichert: {err}")

    def new(self) -> None:
        NewDialog(self)

    def open(self) -> None:
        start = self.page.project.file.parent if self.page else self.settings.directory
        name = filedialog.askopenfilename(parent=self.root, title="Projekt öffnen", filetypes=_XML,
                                          initialdir=start if start.is_dir() else Path.home())
        if not name:
            return
        file = Path(name)
        try:
            is_document = b"<document" in file.read_bytes()
        except OSError as err:
            return _error(self.root, err)
        if not is_document:
            return _error(self.root, f"{file.name} ist kein Hauptdokument: Darin fehlt <document>.\n"
                                     "Bitte die Datei öffnen, die diese mit <include> einbindet.")
        project = self.settings.projects.get(file)
        if not project or not project.known:
            return OpenDialog(self, file)
        self.choose(project)

    def _fill_known(self) -> None:
        self.known.delete(0, "end")
        known = self.settings.known()
        names = [p.name for p in known]
        for p in known:
            label = p.name if names.count(p.name) == 1 else f"{p.name}  ({_short(p.file.parent)})"
            if p.file.is_file():
                mark = "●" if p.file in self.settings.open else ""
                self.known.add_command(label=label, accelerator=mark, command=lambda p=p: self.choose(p))
            else:
                self.known.add_command(label=f"{label}  – Datei fehlt", state="disabled")
        if not known:
            self.known.add_command(label="Noch keine Projekte", state="disabled")

    def choose(self, project: projects.Project) -> None:
        self.select(project)
        self.page.open_editor()

    def manage(self) -> None:
        ManageDialog(self)

    def view(self, file: Path, again: bool = True) -> None:
        """Ergebnis ansehen. Ein offener PDF-Viewer lädt die neue Fassung selbst (again: trotzdem öffnen)."""
        viewer = self.viewers.get(file)
        if not again and file.suffix == ".pdf" and viewer and viewer.poll() is None:
            return
        try:
            self.viewers[file] = projects.launch(self.settings.viewers[file.suffix[1:]], file)
        except ValueError as err:
            _error(self.root, err)

    # ------------------------------------------------------ Einstellungen, Hilfe

    def configure(self) -> None:
        ConfigDialog(self)

    def scripture(self) -> None:
        """Es gibt nur ein solches Fenster; ist es schon offen, kommt es nach vorn."""
        if self.bible and self.bible.window.winfo_exists():
            return self.bible.raise_()
        self.bible = BibleDialog(self)

    def import_markdown(self) -> None:
        if self.markdown and self.markdown.window.winfo_exists():
            return self.markdown.raise_()
        self.markdown = MarkdownDialog(self)

    def perform(self, call: str) -> None:
        """Befehl aus dem Menü MHSPublish von Emacs dort an der Cursorposition ausführen."""
        try:
            place = projects.perform(self.settings.editor, call)
        except ValueError as err:
            return _error(self.root, err)
        if self.page:
            self.page.say(f"In Emacs: {place}")

    def document(self, name: str) -> None:
        """Anleitung oder Spickzettel: im Binary liegen sie bei, sonst im Verzeichnis der Quellen."""
        for file in (_HERE / "doku" / f"{name}_DE.pdf", _HERE.parents[1] / name / f"{name}_DE.pdf"):
            if file.is_file():
                return self.view(file)
        _error(self.root, f"{name}_DE.pdf ist hier nicht installiert.")

    def explain(self) -> None:
        ElementDialog(self)

    def about(self) -> None:
        window = _dialog(self.root, "Über MHSPublish")
        self.small = self.icon.subsample(2)
        ttk.Label(window.body, image=self.small).grid(row=0, column=0, rowspan=3, padx=(0, 18))
        ttk.Label(window.body, text="MHSPublish", style="Title.TLabel").grid(row=0, column=1, sticky="sw")
        ttk.Label(window.body, text=f"Version {__version__}\nAus XML werden PDF, Webseite und E-Book.").grid(
            row=1, column=1, sticky="w")
        ttk.Label(window.body, text="MIT-Lizenz", style="Dim.TLabel").grid(row=2, column=1, sticky="nw")
        _buttons(window, ("Schließen", window.destroy))

    def quit(self) -> None:
        busy = [p for p in self.pages if p.busy]
        if busy:
            if not messagebox.askyesno("Beenden", "Es läuft noch eine Transformation. Abbrechen und beenden?",
                                       parent=self.root):
                return
            for page in busy:
                page.cancel()
        self.settings.geometry = self.root.geometry()
        self.save()
        self.root.destroy()


def _mtime(file: Path) -> int:
    try:
        return file.stat().st_mtime_ns
    except OSError:
        return 0


class Page(ttk.Frame):
    """Ein Projekt: Auswahl, Transformation und Ausgabe. Mehrere können gleichzeitig laufen."""

    def __init__(self, app: App, project: projects.Project):
        super().__init__(app.tabs, padding=14)
        self.app, self.project = app, project
        self.langs: list[str] = []          # Sprachen des Dokuments, die Hauptsprache zuerst
        self.files: list[str] = []          # eingebundene Dateien
        self.stamp = None                   # Stand der Dateien, für den self.langs und self.files gelten
        self.run: subprocess.Popen | None = None
        self.target: Path | None = None     # was der laufende Aufruf schreibt
        self.busy = self.cancelled = self.checking = False
        self._build()
        self.format.set(project.format)
        self.show.set(project.show)
        self.nowarnings.set(project.nowarnings)
        self.title.configure(text=project.name)
        self.path.configure(text=_short(project.file))
        self._show_results()
        self._enable()

    def label(self) -> str:
        """Beschriftung des Tabs; ▸ heißt: läuft gerade."""
        name = self.project.name
        return ("▸ " if self.busy else "") + (name if len(name) <= 28 else name[:27].rstrip() + "…")

    def _build(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)

        head = ttk.Frame(self)
        head.grid(sticky="ew")
        head.columnconfigure(0, weight=1)
        self.title = ttk.Label(head, style="Title.TLabel")
        self.title.grid(sticky="w")
        self.path = ttk.Label(head, style="Dim.TLabel")
        self.path.grid(sticky="w")
        self.edit = ttk.Button(head, text="Im Editor öffnen", command=self.open_editor)
        self.edit.grid(row=0, column=1, rowspan=2, padx=(10, 0))
        self.edit_file = tk.StringVar()     # leer: das Hauptdokument
        self.parts = ttk.Frame(head)        # nur bei Dokumenten mit <include>
        self.parts.bind("<Configure>", lambda e: self._flow_parts(e.width))
        # ein langer Projekttitel bricht um, statt den Knopf zu verdrängen
        head.bind("<Configure>", lambda e: self.title.configure(
            wraplength=max(200, e.width - self.edit.winfo_reqwidth() - 20)))

        options = ttk.Frame(self)
        options.grid(sticky="ew", pady=(14, 0))
        self.format, self.lang = tk.StringVar(), tk.StringVar()
        self.show, self.nowarnings, self.force = tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar()
        self.boxes, self.lang_boxes = [], {}
        ttk.Label(options, text="Format").grid(row=0, column=0, sticky="w", padx=(0, 12))
        for column, f in enumerate(projects.FORMATS, 1):
            self._radio(options, f.upper(), self.format, f).grid(row=0, column=column, sticky="w", padx=(0, 14))
        ttk.Label(options, text="Sprache").grid(row=1, column=0, sticky="w", padx=(0, 12))
        for column, x in enumerate(spec.LANGS, 1):
            self.lang_boxes[x] = self._radio(options, _LANGS.get(x, x), self.lang, x)
            self.lang_boxes[x].grid(row=1, column=column, sticky="w", padx=(0, 14))
        ttk.Separator(options, orient="vertical").grid(row=0, column=5, rowspan=3, sticky="ns", padx=(4, 18))
        for row, (text, var) in enumerate((("Ergebnis anzeigen", self.show),
                                           ("Warnungen ausblenden", self.nowarnings),
                                           ("Manuell geänderte .tex ersetzen", self.force))):
            self._box(options, text, var).grid(row=row, column=6, sticky="w")

        buttons = ttk.Frame(self)
        buttons.grid(sticky="ew", pady=(14, 0))
        self.go = ttk.Button(buttons, text="Transformieren", style="Go.TButton", command=self.transform)
        self.check = ttk.Button(buttons, text="Nur prüfen", command=lambda: self.transform(check=True))
        self.stop = ttk.Button(buttons, text="Abbrechen", command=self.cancel)
        for button in (self.go, self.check, self.stop):
            button.pack(side="left", padx=(0, 8))
        self.status = ttk.Label(buttons, style="Dim.TLabel")
        self.status.pack(side="left", padx=6)

        self.results = ttk.Frame(self)
        self.results.grid(sticky="ew", pady=(10, 0))

        self.output = _text(self, wrap="word", height=10)
        self.output.master.grid(row=4, sticky="nsew", pady=(10, 0))
        self.output.tag_configure("place", foreground="#24566f", underline=True)
        self.output.tag_raise("sel")
        self.output.tag_bind("place", "<Enter>", lambda e: self.output.configure(cursor="hand2"))
        self.output.tag_bind("place", "<Leave>", lambda e: self.output.configure(cursor="xterm"))
        self.output.tag_bind("place", "<ButtonRelease-1>", self._jump)

        foot = ttk.Frame(self)
        foot.grid(row=5, sticky="ew", pady=(8, 0))
        self.copy = ttk.Button(foot, text="In Zwischenablage kopieren", command=self.copy_output)
        self.store = ttk.Button(foot, text="Speichern …", command=self.save_output)
        self.copy.pack(side="left", padx=(0, 8))
        self.store.pack(side="left")

    def _box(self, parent, text: str, var) -> ttk.Checkbutton:
        box = ttk.Checkbutton(parent, text=text, variable=var, command=self._remember)
        self.boxes.append(box)
        return box

    def _radio(self, parent, text: str, var, value: str) -> ttk.Radiobutton:
        button = ttk.Radiobutton(parent, text=text, variable=var, value=value, command=self._remember)
        self.boxes.append(button)
        return button

    def look(self) -> None:
        """Hat sich die Datei geändert, ihre Sprachen neu bestimmen; bei großen Dokumenten dauert das etwas."""
        file = self.project.file
        stamp = [_mtime(file.parent / name) for name in (file.name, *self.files)]
        if not stamp[0]:
            return
        if stamp == self.stamp:
            return
        self.stamp = stamp

        def read():
            self.app.events.put((self, "parts", projects.parts(file)))
            try:
                langs = spec.doc_langs(reader.read(file))
            except (reader.XmlError, OSError):
                langs = []                  # Fehler zeigt „Nur prüfen“
            self.app.events.put((self, "langs", langs))
        threading.Thread(target=read, daemon=True).start()

    def _show_parts(self, files: list[str]) -> None:
        """Auswahl, welche Datei „Im Editor öffnen“ öffnet."""
        if files == self.files:
            return
        self.files = files
        self.stamp = [_mtime(self.project.file.parent / name) for name in (self.project.file.name, *files)]
        for child in self.parts.winfo_children():
            child.destroy()
        if not files:
            self.edit_file.set("")
            return self.parts.grid_remove()
        self.edit_file.set(self.project.edit if self.project.edit in files else "")
        ttk.Label(self.parts, text="Datei").grid(row=0, column=0, sticky="w", padx=(0, 12))
        for name in ("", *files):
            text = projects.part_label(self.project.file, name) if name else self.project.file.stem
            ttk.Radiobutton(self.parts, text=text, variable=self.edit_file, value=name, command=self._remember)
        self.parts.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self._flow_parts(self.winfo_width())

    def _flow_parts(self, width: int) -> None:
        """So viele nebeneinander, wie in die Breite passen."""
        label, *buttons = self.parts.winfo_children() or [None]
        if buttons:
            columns = max(1, (width - label.winfo_reqwidth() - 12) // (max(b.winfo_reqwidth() for b in buttons) + 14))
            for i, button in enumerate(buttons):
                button.grid(row=i // columns, column=i % columns + 1, sticky="w", padx=(0, 14))

    def _show_langs(self) -> None:
        self.lang.set(self._chosen_lang())
        for x, box in self.lang_boxes.items():
            box.state(["!disabled" if not self.busy and (x in self.langs or not self.langs)
                       else "disabled"])

    def _chosen_lang(self) -> str:
        """Gewählte Sprache, wenn es sie im Dokument gibt, sonst die Hauptsprache."""
        if self.langs and self.project.lang not in self.langs:
            return self.langs[0]
        return self.project.lang or self._main_lang()

    def _remember(self) -> None:
        p = self.project
        p.format = self.format.get()
        if self.lang.get() != self._chosen_lang():      # sonst bliebe eine nur ersatzweise gezeigte Sprache hängen
            p.lang = self.lang.get()
        if self.files:
            p.edit = self.edit_file.get()
        p.show, p.nowarnings = self.show.get(), self.nowarnings.get()
        self.app.save()

    def open_editor(self) -> None:
        file, command = self.project.file, self.app.settings.editor
        if self.edit_file.get():
            file = Path(os.path.normpath(file.parent / self.edit_file.get()))
        # in Emacs kommt eine offene Datei nach vorn, andere Editoren öffneten sie zweimal
        running = self.app.editors.get(file)
        if "emacsclient" not in command and running and running.poll() is None:
            self.say("Die Datei ist schon im Editor offen.")
            return
        try:
            self.app.editors[file] = projects.open_window(command, file)
        except ValueError as err:
            _error(self.app.root, err)

    # --------------------------------------------------------- Transformation

    def transform(self, check: bool = False) -> None:
        if self.busy:
            return
        lang = self._chosen_lang()
        self.target = None if check else self.project.output(self.project.format, lang)
        self.cancelled, self.busy, self.checking = False, True, check
        self._clear()
        self._enable()
        self.say("Wird geprüft …" if check else "Läuft …")
        self._start(projects.arguments(self.project, lang, self.force.get(), check))

    def _main_lang(self) -> str:
        """Hauptsprache, wenn das Dokument sich (noch) nicht lesen lässt."""
        try:
            found = re.search(rb"<document\b[^>]*\slang=[\"'](\w+)", self.project.file.read_bytes())
        except OSError:
            found = None
        lang = found[1].decode() if found else ""
        return lang if lang in spec.LANGS else spec.LANGS[0]

    def _start(self, arguments: list[str]) -> None:
        try:
            self.run = subprocess.Popen(
                [*projects.program(), *arguments], cwd=self.project.file.parent, start_new_session=True,
                env=projects.environment(MHSPUBLISH_PROGRESS="lines", PYTHONIOENCODING="utf-8"),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        except OSError as err:
            self._write(f"{err}\n")
            return self._finish(1)
        threading.Thread(target=self._read, args=(self.run,), daemon=True).start()

    def _read(self, run: subprocess.Popen) -> None:
        decode = codecs.getincrementaldecoder("utf-8")("replace").decode     # ein Zeichen kann geteilt ankommen
        while data := run.stdout.read1(65536):          # nicht zeilenweise: der laufende Schritt soll dastehen
            self.app.events.put((self, "text", decode(data)))
        self.app.events.put((self, "end", run.wait()))

    def handle(self, kind: str, data) -> None:
        """Eine Meldung aus einem der Threads."""
        if kind == "text":
            self._write(data)
        elif kind == "parts":
            self._show_parts(data)
        elif kind == "langs":
            self.langs = data
            self._show_langs()
        elif kind == "end":
            self._finish(data)

    def _finish(self, code: int) -> None:
        self.run, self.busy = None, False
        self.force.set(False)               # gilt nur für einen Lauf
        self._enable()
        self._show_langs()
        self._show_results()
        self.look()
        if self.cancelled:
            self._write("\nAbgebrochen.\n" if self.output.index("end-1c linestart") != self.output.index("end-1c")
                        else "Abgebrochen.\n")
        self.say("Abgebrochen" if self.cancelled else "Fehler, siehe Ausgabe" if code else
                  "Geprüft" if self.checking else "Fertig")
        if code == 0 and not self.cancelled and self.target and self.show.get():
            self.app.view(self.target, again=False)

    def cancel(self) -> None:
        if self.run and self.run.poll() is None:
            self.cancelled = True
            self.say("Wird abgebrochen …")
            _kill(self.run)

    # ---------------------------------------------------------------- Ausgabe

    def _write(self, text: str) -> None:
        at_end = self.output.yview()[1] >= 0.999        # wer zurückgeblättert hat, bleibt dort
        self.output.configure(state="normal")
        first = int(self.output.index("end-1c").split(".")[0])
        self.output.insert("end", text)
        # die erste Zeile kann schon halb dagestanden haben
        for row, line in enumerate(self.output.get(f"{first}.0", "end-1c").split("\n"), first):
            self.output.tag_remove("place", f"{row}.0", f"{row}.end")
            for start, end, *_ in self._places(line):
                self.output.tag_add("place", f"{row}.{start}", f"{row}.{end}")
        self.output.configure(state="disabled")
        if at_end:
            self.output.see("end")

    def _places(self, line: str) -> list:
        return projects.places(line, self.project.file.parent)

    def _jump(self, event) -> None:
        """Klick auf eine Stelle in der Ausgabe: Datei im Editor bei dieser Zeile öffnen."""
        if self.output.tag_ranges("sel"):
            return                          # es wurde nur Text markiert
        row, column = map(int, self.output.index(f"@{event.x},{event.y}").split("."))
        for start, end, file, line in self._places(self.output.get(f"{row}.0", f"{row}.end")):
            if start <= column < end:
                try:
                    projects.launch(self.app.settings.editor, file, line)
                except ValueError as err:
                    return _error(self.app.root, err)
                self.say(f"{file.name}, Zeile {line}" if projects.can_jump(self.app.settings.editor)
                          else f"{file.name} geöffnet; die Zeile ist {line}")

    def _clear(self) -> None:
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")

    def say(self, text: str) -> None:
        self.status.configure(text=text)

    def _show_results(self) -> None:
        for child in self.results.winfo_children():
            child.destroy()
        files = self.project.outputs()
        if files:
            ttk.Label(self.results, text="Ansehen").pack(side="left", padx=(0, 10))
        for file in files:
            fmt, lang = file.suffix[1:].upper(), file.stem[-2:]
            ttk.Button(self.results, text=f"{fmt} {lang}", command=lambda f=file: self.app.view(f)).pack(
                side="left", padx=(0, 6))
        if not files:                       # sonst behielte der leere Rahmen seine Höhe
            ttk.Frame(self.results, height=1).pack()

    def _enable(self) -> None:
        def state(*widgets, on):
            for widget in widgets:
                widget.state(["!disabled" if on else "disabled"])
        state(self.go, self.check, *self.boxes, on=not self.busy)
        state(self.stop, on=self.busy)
        if self.busy:
            for child in self.results.winfo_children():
                if isinstance(child, ttk.Button):
                    child.state(["disabled"])
        else:
            self._show_langs()
        self.app.show_title()               # auch das ▸ im Tab

    def copy_output(self) -> None:
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(self.output.get("1.0", "end-1c"))
        self.say("Ausgabe kopiert")

    def save_output(self) -> None:
        project = self.project
        name = filedialog.asksaveasfilename(
            parent=self.app.root, title="Ausgabe speichern", defaultextension=".txt",
            initialdir=project.file.parent,
            initialfile=f"{project.file.stem}_ausgabe.txt",
            filetypes=[("Textdateien", "*.txt *.log"), ("Alle Dateien", "*")])
        if not name:
            return
        try:
            Path(name).write_text(self.output.get("1.0", "end-1c"), encoding="utf-8")
            self.say(f"Gespeichert: {Path(name).name}")
        except OSError as err:
            _error(self.app.root, err)


# -------------------------------------------------------------------- Dialoge


class NewDialog:
    def __init__(self, app: App):
        self.app = app
        self.window = w = _dialog(app.root, "Neues Projekt")
        self.directory = tk.StringVar(value=str(app.settings.directory))
        self.folder, self.file = tk.StringVar(), tk.StringVar()
        self.name, self.title = tk.StringVar(), tk.StringVar()
        self.kind, self.lang = tk.StringVar(value=next(iter(projects.TYPES))), tk.StringVar(value=_LANGS["de"])
        self.known, self.last = tk.BooleanVar(value=True), ""
        _path_row(w, 0, "Verzeichnis", self.directory, folder=True)
        first = _entry_row(w, 1, "Unterverzeichnis", self.folder)
        _entry_row(w, 2, "Dateiname", self.file)
        _entry_row(w, 3, "Projekttitel", self.name)
        _entry_row(w, 4, "Titel des Dokuments", self.title)
        for row, (label, var, values) in enumerate((("Art", self.kind, list(projects.TYPES)),
                                                    ("Hauptsprache", self.lang, list(_LANGS.values()))), 5):
            ttk.Label(w.body, text=label).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 12))
            ttk.Combobox(w.body, textvariable=var, values=values, state="readonly", width=14).grid(
                row=row, column=1, sticky="w")
        ttk.Checkbutton(w.body, text="In die Liste der bekannten Projekte aufnehmen", variable=self.known).grid(
            row=7, column=1, columnspan=2, sticky="w", pady=(8, 0))
        self.folder.trace_add("write", lambda *_: self._suggest())
        _buttons(w, ("Anlegen", self.create), ("Abbrechen", w.destroy))
        first.focus_set()

    def _suggest(self) -> None:
        """Dateiname und die Titel folgen dem Unterverzeichnis, bis man sie selbst ändert."""
        folder = self.folder.get().strip()
        if self.file.get() == projects.file_name(self.last):
            self.file.set(projects.file_name(folder))
        for var in (self.name, self.title):
            if var.get() == self.last:
                var.set(folder)
        self.last = folder

    def create(self) -> None:
        lang = next(k for k, v in _LANGS.items() if v == self.lang.get())
        try:
            file = projects.create(Path(self.directory.get()).expanduser(), self.folder.get(), self.file.get(),
                                   projects.TYPES[self.kind.get()], lang, self.title.get())
        except (ValueError, OSError) as err:
            return _error(self.window, err)
        project = self.app.settings.project(file)
        project.known, project.title = self.known.get(), " ".join(self.name.get().split())
        self.window.destroy()
        self.app.choose(project)


class OpenDialog:
    """Nach der Wahl einer Datei, die noch nicht in der Liste steht: Wie soll das Projekt heißen?"""

    def __init__(self, app: App, file: Path):
        self.app, self.file = app, file
        project = app.settings.projects.get(file)
        self.window = w = _dialog(app.root, "Projekt öffnen")
        self.name = tk.StringVar(value=project and project.title or projects.document_title(file))
        self.known = tk.BooleanVar(value=True)
        ttk.Label(w.body, text="Datei").grid(row=0, column=0, sticky="w", pady=4, padx=(0, 12))
        ttk.Label(w.body, text=_short(file), style="Dim.TLabel", wraplength=460).grid(
            row=0, column=1, columnspan=2, sticky="w")
        entry = _entry_row(w, 1, "Projekttitel", self.name)
        ttk.Checkbutton(w.body, text="In die Liste der bekannten Projekte aufnehmen", variable=self.known).grid(
            row=2, column=1, columnspan=2, sticky="w", pady=(8, 0))
        _buttons(w, ("Öffnen", self.open), ("Abbrechen", w.destroy))
        entry.selection_range(0, "end")
        entry.focus_set()

    def open(self) -> None:
        project = self.app.settings.project(self.file)      # erst jetzt; „Abbrechen“ hinterlässt nichts
        project.title, project.known = " ".join(self.name.get().split()), self.known.get()
        self.window.destroy()
        self.app.choose(project)


class ManageDialog:
    """Projekttitel ändern; Projekte aus der Liste der bekannten nehmen, auch mehrere auf einmal."""

    def __init__(self, app: App):
        self.app = app
        w = _dialog(app.root, "Projekte verwalten", resizable=True)
        w.body.rowconfigure(0, weight=1)
        w.body.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(w.body, columns=("ort",), height=12, selectmode="extended")
        self.tree.heading("#0", text="Projekt", anchor="w")
        self.tree.heading("ort", text="Verzeichnis", anchor="w")
        self.tree.column("#0", width=230)
        self.tree.column("ort", width=430)
        self.tree.tag_configure("fehlt", foreground="#a33")
        self.tree.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(w.body, command=self.tree.yview)
        bar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=bar.set)
        line = ttk.Frame(w.body)
        line.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        line.columnconfigure(1, weight=1)
        self.name = tk.StringVar()
        ttk.Label(line, text="Projekttitel").grid(row=0, column=0, padx=(0, 12))
        self.entry = ttk.Entry(line, textvariable=self.name)
        self.entry.grid(row=0, column=1, sticky="ew")
        self.name.trace_add("write", lambda *_: self.rename())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.chosen())
        self.tree.bind("<Double-1>", lambda e: self.entry.focus_set())
        self.fill()
        _buttons(w, ("Aus Liste entfernen", self.remove), ("Schließen", w.destroy))
        w.unbind("<Return>")                # nicht aus Versehen
        self.tree.focus_set()

    def chosen(self) -> None:
        """Den Titel des gewählten Projekts ins Eingabefeld."""
        rows = self.tree.selection()
        self.row = None                     # solange das Feld gefüllt wird, nichts umbenennen
        self.name.set(self.app.settings.projects[self.files[rows[0]]].name if len(rows) == 1 else "")
        self.entry.state(["!disabled" if len(rows) == 1 else "disabled"])
        self.row = rows[0] if len(rows) == 1 else None

    def rename(self) -> None:
        """Schon beim Tippen; ein leeres Feld heißt: wieder der Dateiname."""
        if self.row:
            project = self.app.settings.projects[self.files[self.row]]
            project.title = " ".join(self.name.get().split())
            self.tree.item(self.row, text=project.name)
            self.app.show_title()
            self.app.save()

    def fill(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.files, self.row = {}, None
        for p in self.app.settings.known():
            there = p.file.is_file()
            row = self.tree.insert("", "end", text=p.name, tags=() if there else ("fehlt",),
                                   values=(_short(p.file.parent) + ("" if there else "  (Datei fehlt)"),))
            self.files[row] = p.file
        if rows := self.tree.get_children():
            self.tree.selection_set(rows[0])
        self.chosen()

    def remove(self) -> None:
        for row in self.tree.selection():
            self.app.settings.forget(self.files[row])
        self.app.save()
        self.fill()


class ConfigDialog:
    def __init__(self, app: App):
        self.app, s = app, app.settings
        self.window = w = _dialog(app.root, "Einstellungen")
        self.directory, self.editor = tk.StringVar(value=str(s.directory)), tk.StringVar(value=s.editor)
        self.viewers = {f: tk.StringVar(value=s.viewers[f]) for f in projects.FORMATS}
        _path_row(w, 0, "Verzeichnis für Projekte", self.directory, folder=True)
        _path_row(w, 1, "Editor", self.editor)
        for row, (f, var) in enumerate(self.viewers.items(), 2):
            _path_row(w, row, f"Viewer für {f.upper()}", var)
        ttk.Label(w.body, style="Dim.TLabel", text=f"Programme mit Optionen sind möglich; der Dateiname kommt "
                                                   f"dahinter.\nGespeichert in {_short(s.path)}").grid(
            row=6, column=1, columnspan=2, sticky="w", pady=(8, 0))
        _buttons(w, ("Übernehmen", self.apply), ("Abbrechen", w.destroy))

    def apply(self) -> None:
        directory = Path(self.directory.get().strip()).expanduser()
        if not directory.is_dir():
            return _error(self.window, f"Das Verzeichnis gibt es nicht: {directory}")
        for label, var in {"Editor": self.editor, **{f.upper(): v for f, v in self.viewers.items()}}.items():
            if problem := projects.problem(var.get()):
                return _error(self.window, f"{label}: {problem}")
        s = self.app.settings
        s.directory, s.editor = directory, self.editor.get().strip()
        s.viewers = {f: v.get().strip() for f, v in self.viewers.items()}
        self.app.save()
        self.window.destroy()


class BibleDialog:
    """Bibelstelle als <bible/> in Emacs oder die Zwischenablage; dieselbe Abfrage wie C-l TAB s r in Emacs.

    Ein eigenes Fenster neben dem Hauptfenster, das man beim Schreiben offen lassen kann."""

    def __init__(self, app: App):
        self.app = app
        self.window = w = _dialog(app.root, "Bibelstelle formatieren", modal=False)
        self.place, self.kind = tk.StringVar(), tk.StringVar(value=app.bible_show)
        self.index, self.bold = tk.BooleanVar(value=True), tk.BooleanVar(value=False)
        self.entry = _entry_row(w, 0, "Bibelstelle", self.place)
        ttk.Label(w.body, text="z. B. Joh 3,16 oder 1. Sam 3,16.18; 4,1", style="Dim.TLabel").grid(
            row=1, column=1, columnspan=2, sticky="w")
        ttk.Label(w.body, text="Ausgabe").grid(row=2, column=0, sticky="w", pady=(10, 0))
        for row, (show, (text, example)) in enumerate(stelle.SHOW.items(), 2):
            top = (10, 0) if row == 2 else 0
            ttk.Radiobutton(w.body, text=text, value=show, variable=self.kind).grid(
                row=row, column=1, columnspan=1 if example else 2, sticky="w", pady=top)
            ttk.Label(w.body, text=example, style="Dim.TLabel").grid(row=row, column=2, sticky="w", pady=top)
        row = ttk.Frame(w.body)
        row.grid(row=8, column=1, columnspan=2, sticky="w", pady=(8, 0))
        self.boxes = [ttk.Checkbutton(row, text=text, variable=var)
                      for text, var in (("Index", self.index), ("Fett", self.bold))]
        for box in self.boxes:
            box.pack(side="left", padx=(0, 16))
        self.preview = ttk.Label(w.body, width=60, wraplength=560, font="TkFixedFont")
        self.preview.grid(row=9, column=0, columnspan=3, sticky="w", pady=(14, 0))
        self.done = ttk.Label(w.body, style="Dim.TLabel")
        self.done.grid(row=10, column=0, columnspan=3, sticky="w", pady=(4, 0))
        for var in (self.place, self.kind, self.index, self.bold):
            var.trace_add("write", lambda *_: self.show())
        self.entry.bind("<Up>", lambda e: self.move(-1))
        self.entry.bind("<Down>", lambda e: self.move(1))
        emacs = projects.uses_emacs(app.settings.editor)
        _buttons(w, *([("In Emacs einfügen", self.insert)] if emacs else []), ("In Zwischenablage", self.copy),
                 ("Schließen", w.destroy))
        w.bind("<Control-Return>", lambda e: self.copy())
        self.show()
        self.entry.focus_set()

    def raise_(self) -> None:
        self.window.deiconify()
        self.window.lift()
        self.entry.selection_range(0, "end")
        self.entry.focus_force()

    def move(self, step: int) -> None:
        kinds = list(stelle.SHOW)
        self.kind.set(kinds[(kinds.index(self.kind.get()) + step) % len(kinds)])

    def result(self) -> str:
        return stelle.element(self.place.get(), self.kind.get(), self.index.get(), self.bold.get())

    def show(self) -> None:
        """Schon beim Tippen: das fertige Element oder, was daran noch fehlt."""
        self.app.bible_show = self.kind.get()
        for box in self.boxes:
            box.state(["disabled" if self.kind.get() == "none" else "!disabled"])
        self.done.configure(text="")
        try:
            self.preview.configure(text=self.result(), foreground="#24566f")
        except bible.RefError as err:
            self.preview.configure(text=str(err) if self.place.get().strip() else "", foreground="#a33")

    def copy(self) -> None:
        try:
            text = self.result()
        except bible.RefError as err:
            return _error(self.window, err)
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(text)
        self._next(text, "In die Zwischenablage kopiert")

    def insert(self) -> None:
        """An der Cursorposition der XML-Datei, die in Emacs zuletzt benutzt wurde."""
        try:
            text = self.result()
            place = projects.insert(self.app.settings.editor, text)
        except ValueError as err:           # auch RefError
            return _error(self.window, err)
        self._next(text, f"Eingefügt in {place}")

    def _next(self, text: str, message: str) -> None:
        """Melden, was geschehen ist, und bereit sein für die nächste Stelle."""
        self.index.set(True)                # wie in Emacs: „kein Index“ gilt nur für eine Stelle, ebenso „Fett“
        self.bold.set(False)
        self.preview.configure(text=text)
        self.done.configure(text=message)
        self.entry.selection_range(0, "end")        # die nächste Stelle überschreibt diese
        self.entry.focus_set()


class MarkdownDialog:
    """Text aus Claude (Markdown) links einfügen, rechts steht gleich das XML."""

    def __init__(self, app: App):
        self.app, self.xml, self.later = app, "", None
        self.window = w = _dialog(app.root, "Importiere MD", resizable=True, modal=False)
        w.body.columnconfigure((0, 1), weight=1, uniform="half")
        w.body.rowconfigure(1, weight=1)
        ttk.Label(w.body, text="Markdown").grid(row=0, column=0, sticky="w", pady=(0, 4))
        ttk.Label(w.body, text="XML").grid(row=0, column=1, sticky="w", padx=(10, 0), pady=(0, 4))
        self.source = _text(w.body, wrap="word", height=26, width=62, undo=True)
        self.source.configure(state="normal")
        self.source.master.grid(row=1, column=0, sticky="nsew")
        self.result = _text(w.body, wrap="none", height=26, width=62)
        self.result.master.grid(row=1, column=1, sticky="nsew", padx=(10, 0))

        options = ttk.Frame(w.body)
        options.grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))
        old = app.markdown_options
        self.bible, self.bible_index = tk.BooleanVar(value=old.bible), tk.BooleanVar(value=old.bible_index)
        self.words_index, self.book = tk.BooleanVar(value=old.words_index), tk.StringVar()
        self.numbered = tk.BooleanVar(value=old.numbered)
        ttk.Checkbutton(options, text="Bibelstellen umwandeln", variable=self.bible).grid(row=0, column=0, sticky="w")
        self.index_box = ttk.Checkbutton(options, text="mit Registereintrag", variable=self.bible_index)
        self.index_box.grid(row=0, column=1, sticky="w", padx=(16, 0))
        self.book_label = ttk.Label(options, text="Stellen ohne Buch wie 1,22 gehören zu")
        self.book_label.grid(row=0, column=2, padx=(24, 8))
        self.book_entry = ttk.Entry(options, textvariable=self.book, width=8)
        self.book_entry.grid(row=0, column=3)
        ttk.Checkbutton(options, text="Griechisch und Hebräisch ins Wortregister", variable=self.words_index).grid(
            row=1, column=0, columnspan=4, sticky="w")
        ttk.Checkbutton(options, text="Überschriften nummerieren", variable=self.numbered).grid(
            row=2, column=0, columnspan=4, sticky="w")
        self.done = ttk.Label(w.body, style="Dim.TLabel")
        self.done.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))

        for var in (self.bible, self.bible_index, self.words_index, self.numbered, self.book):
            var.trace_add("write", lambda *_: self.show())
        self.source.bind("<<Modified>>", self._modified)
        self.source.bind("<<Paste>>", self._paste)
        self.source.bind("<Control-a>", lambda e: self.source.tag_add("sel", "1.0", "end-1c") or "break")
        self.emacs = projects.uses_emacs(app.settings.editor)
        _buttons(w, *([("In Emacs einfügen", self.insert)] if self.emacs else []), ("In Zwischenablage", self.copy),
                 ("Aus Datei …", self.load), ("Leeren", self.clear), ("Schließen", w.destroy))
        w.unbind("<Return>")                    # gehört hier zum Text
        self.source.bind("<Control-Return>", lambda e: self.copy() or "break")
        self._from_clipboard()
        self.show()
        self.source.focus_set()

    def raise_(self) -> None:
        self.window.deiconify()
        self.window.lift()
        if not self._markdown().strip():
            self._from_clipboard()
        self.source.focus_force()

    def _markdown(self) -> str:
        return self.source.get("1.0", "end-1c")

    def _from_clipboard(self) -> None:
        """Was man in Claude eben kopiert hat, gleich übernehmen; eigenes XML und einzelne Zeilen nicht."""
        try:
            text = self.app.root.clipboard_get()
        except tk.TclError:
            return
        if "\n" in text.strip() and not text.lstrip().startswith("<"):
            self._fill(text)

    def _fill(self, text: str) -> None:
        self.source.delete("1.0", "end")
        self.source.insert("1.0", text)
        self.source.mark_set("insert", "1.0")

    def _paste(self, event) -> str:
        """Unter X11 ersetzt Tk den markierten Text sonst nicht."""
        try:
            text = self.source.clipboard_get()
        except tk.TclError:
            return "break"
        if self.source.tag_ranges("sel"):
            self.source.delete("sel.first", "sel.last")
        self.source.insert("insert", text)
        self.source.see("insert")
        return "break"

    def _modified(self, event) -> None:
        if self.source.edit_modified():
            self.source.edit_modified(False)
            if self.later:
                self.window.after_cancel(self.later)
            self.later = self.window.after(200, self.show)

    def show(self) -> None:
        if self.later:
            self.window.after_cancel(self.later)
            self.later = None
        on = self.bible.get()
        for widget in (self.index_box, self.book_label, self.book_entry):
            widget.state(["!disabled" if on else "disabled"])
        options = markdown.Options(on, self.bible_index.get(), self.words_index.get(), self.numbered.get(),
                                   self.book.get() if on else "")
        message = ""
        try:
            self.xml = markdown.convert(self._markdown(), options)
        except bible.RefError as err:           # das Buch ist noch nicht fertig getippt
            message = str(err)
            options.book = ""
            self.xml = markdown.convert(self._markdown(), options)
        self.app.markdown_options = options
        self.done.configure(text=message)
        self.result.configure(state="normal")
        place = self.result.yview()[0]
        self.result.delete("1.0", "end")
        self.result.insert("1.0", self.xml)
        self.result.yview_moveto(place)
        self.result.configure(state="disabled")

    def _ready(self) -> bool:
        self.show()
        if not self.xml:
            self.done.configure(text="Links ist noch kein Text.")
        return bool(self.xml)

    def copy(self) -> None:
        if self._ready():
            self.app.root.clipboard_clear()
            self.app.root.clipboard_append(self.xml)
            self.done.configure(text="In die Zwischenablage kopiert")

    def insert(self) -> None:
        if not self._ready():
            return
        try:
            place = projects.insert_blocks(self.app.settings.editor, self.xml)
        except ValueError as err:
            return _error(self.window, err)
        self.done.configure(text=f"Eingefügt in {place}")

    def load(self) -> None:
        name = filedialog.askopenfilename(parent=self.window, title="Markdown öffnen",
                                          filetypes=[("Markdown und Text", "*.md *.markdown *.txt"), ("Alle Dateien", "*")])
        if name:
            try:
                self._fill(Path(name).read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeDecodeError) as err:
                _error(self.window, f"{Path(name).name} lässt sich nicht lesen: {err}")

    def clear(self) -> None:
        self._fill("")
        self.source.focus_set()


class ElementDialog:
    """Dieselbe Erklärung wie F1 in Emacs."""

    def __init__(self, app: App):
        self.window = w = _dialog(app.root, "Hilfe zu einem Element", resizable=True)
        w.body.columnconfigure(1, weight=1)
        w.body.rowconfigure(1, weight=1)
        self.names = sorted(spec.ELEMENTS, key=str.lower)
        self.name = tk.StringVar()
        ttk.Label(w.body, text="Element").grid(row=0, column=0, padx=(0, 10))
        self.box = ttk.Combobox(w.body, textvariable=self.name, values=self.names, width=28, height=20)
        self.box.grid(row=0, column=1, sticky="w")
        self.text = _text(w.body, wrap="word", height=22, width=84)
        self.text.master.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(10, 0))
        self.name.trace_add("write", lambda *_: self.show())
        _buttons(w, ("Schließen", w.destroy))
        w.unbind("<Return>")
        self.show()
        self.box.focus_set()

    def show(self) -> None:
        """Schon beim Tippen: die Erklärung oder, was mit dem Getippten beginnt."""
        name = self.name.get().strip().strip("</> ")
        found = [n for n in self.names if n.lower().startswith(name.partition("@")[0].lower())]
        try:
            text = hilfe.explain(name)
        except ValueError:
            text = "\n".join(["Namen wählen oder tippen:", "", ", ".join(found)] if found else
                             [f"Ein Element „{name}“ gibt es nicht."])
        self.box.configure(values=found or self.names)
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.text.configure(state="disabled")


# --------------------------------------------------------------- Hilfsfunktionen


def _style(root: tk.Tk) -> None:
    style = ttk.Style(root)
    style.theme_use("clam")
    paper, line, ink, blue = "#f4f2ec", "#c9c4b8", "#22303a", "#24566f"
    root.configure(background=paper)
    root.option_add("*Menu.background", paper)
    root.option_add("*Menu.foreground", ink)
    root.option_add("*Menu.activeBackground", blue)
    root.option_add("*Menu.activeForeground", "white")
    root.option_add("*Menu.relief", "flat")
    root.option_add("*TCombobox*Listbox.background", "white")
    style.configure(".", background=paper, foreground=ink, bordercolor=line, lightcolor=paper, darkcolor=line,
                    focuscolor=blue)
    style.configure("TButton", padding=(12, 5), background="#e8e4d9")
    style.map("TButton", background=[("disabled", paper), ("active", "#dcd7c9")], foreground=[("disabled", "#a5a196")])
    style.configure("Go.TButton", background=blue, foreground="white", lightcolor=blue, darkcolor=blue)
    style.map("Go.TButton", background=[("disabled", "#b9c6cd"), ("active", "#2f6f8f")],
              foreground=[("disabled", "white")])
    style.configure("TCheckbutton", padding=(0, 3), indicatorbackground="white", indicatorforeground=blue)
    style.map("TCheckbutton", background=[("active", paper)], foreground=[("disabled", "#a5a196")])
    style.configure("TRadiobutton", padding=(0, 3), indicatorbackground="white", indicatorforeground=blue)
    style.map("TRadiobutton", background=[("active", paper)])
    style.configure("Dim.TLabel", foreground="#6c6a62")
    style.configure("Treeview", background="white", fieldbackground="white", rowheight=26)
    style.map("Treeview", background=[("selected", blue)], foreground=[("selected", "white")])
    style.map("TCombobox", fieldbackground=[("readonly", "white")])
    style.configure("TNotebook", background=paper, borderwidth=0, tabmargins=(8, 8, 8, 0))
    style.configure("TNotebook.Tab", padding=(10, 5), background="#e8e4d9", foreground="#6c6a62")
    style.map("TNotebook.Tab", background=[("selected", paper), ("active", "#dcd7c9")], foreground=[("selected", ink)],
              padding=[("selected", (10, 5))], expand=[("selected", (0, 0, 0, 0))])
    root.cross = [_cross(color) for color in ("#9a968a", ink)]      # auch die Bilder räumte Python sonst weg
    style.element_create("close", "image", root.cross[0], ("active", root.cross[1]), ("selected", root.cross[1]),
                         border=0, sticky="")
    style.layout("TNotebook.Tab", [("Notebook.tab", {"sticky": "nswe", "children": [
        ("Notebook.padding", {"sticky": "nswe", "children": [
            ("Notebook.label", {"side": "left"}), ("close", {"side": "left"})]})]})])
    big = font.nametofont("TkDefaultFont").copy()
    big.configure(size=17, weight="bold")
    style.configure("Title.TLabel", font=big)
    root.big = big                          # sonst räumt Python die Schrift weg


def _cross(color: str) -> tk.BitmapImage:
    """Kleines × zum Schließen eines Tabs, links mit etwas Abstand zum Titel."""
    size, left = 11, 8
    rows = []
    for y in range(size):
        bits = sum(1 << (left + x) for x in range(size) if abs(x - y) <= 0 or abs(x + y - size + 1) <= 0
                   or 0 < x < size - 1 and (x - y == 1 or x + y == size - 2))
        rows.append(", ".join(hex(bits >> shift & 255) for shift in (0, 8, 16)))
    return tk.BitmapImage(foreground=color, data=f"#define x_width {left + size}\n#define x_height {size}\n"
                                                 f"static char x_bits[] = {{ {', '.join(rows)} }};")


def _text(parent, **options) -> tk.Text:
    """Textfeld nur zum Lesen, mit Rollbalken, die nur erscheinen, wenn sie nötig sind."""
    frame = ttk.Frame(parent)
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    text = tk.Text(frame, state="disabled", font="TkFixedFont", background="white", foreground="#22303a", relief="flat",
                   padx=10, pady=8, highlightthickness=1, highlightbackground="#c9c4b8", highlightcolor="#c9c4b8",
                   **options)
    text.grid(row=0, column=0, sticky="nsew")
    bar = ttk.Scrollbar(frame, command=text.yview)

    def moved(first, last):
        bar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            bar.grid_remove()
        else:
            bar.grid(row=0, column=1, sticky="ns")
    text.configure(yscrollcommand=moved)
    text.bind("<Button-1>", lambda e: text.focus_set())     # damit Markieren und Strg+C gehen
    return text


def _dialog(parent, title: str, resizable: bool = False, modal: bool = True) -> tk.Toplevel:
    """Dialog über dem Hauptfenster; modal=False: ein selbständiges Fenster, das nichts blockiert."""
    window = tk.Toplevel(parent, background=parent["background"])
    window.withdraw()                       # erst zeigen, wenn alles darin ist
    window.title(title)
    if modal:
        window.transient(parent)
    window.resizable(resizable, resizable)
    window.body = ttk.Frame(window, padding=(16, 16, 16, 8))
    window.body.pack(fill="both", expand=True)
    window.bind("<Escape>", lambda e: window.destroy())

    def show():
        if not window.winfo_exists():
            return
        window.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - window.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + 40
        window.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        window.deiconify()
        if modal:
            window.wait_visibility()
            window.grab_set()
    window.after(1, show)                   # nicht after_idle: darin zeigt Tk kein Fenster an
    return window


def _buttons(window, *buttons) -> None:
    """Knöpfe unten rechts; der erste gilt auch für die Eingabetaste."""
    row = ttk.Frame(window, padding=(16, 8, 16, 16))
    row.pack(fill="x", side="bottom", before=window.body)
    for index, (text, command) in reversed(list(enumerate(buttons))):
        style = "Go.TButton" if index == 0 and len(buttons) > 1 else "TButton"
        ttk.Button(row, text=text, command=command, style=style).pack(side="right", padx=(8, 0))
    window.bind("<Return>", lambda e: buttons[0][1]())


def _entry_row(window, row: int, label: str, var, columns: int = 2) -> ttk.Entry:
    ttk.Label(window.body, text=label).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 12))
    entry = ttk.Entry(window.body, textvariable=var, width=52)
    entry.grid(row=row, column=1, columnspan=columns, sticky="ew")
    return entry


def _path_row(window, row: int, label: str, var, folder: bool = False) -> None:
    entry = _entry_row(window, row, label, var, columns=1)
    entry.xview_moveto(1)

    def browse():
        if folder:
            start = Path(var.get()).expanduser()
            name = filedialog.askdirectory(parent=window, title=label, initialdir=start if start.is_dir() else Path.home())
        else:
            name = filedialog.askopenfilename(parent=window, title=label, initialdir="/usr/bin")
            name = f"'{name}'" if " " in name else name     # die Zeile kann auch Optionen enthalten
        if name:
            var.set(name)
            entry.xview_moveto(1)
    ttk.Button(window.body, text="…", width=3, command=browse).grid(row=row, column=2, padx=(6, 0))


def _error(parent, message) -> None:
    messagebox.showerror("MHSPublish", str(message), parent=parent)


def _short(path: Path) -> str:
    home = str(Path.home())
    return "~" + str(path)[len(home):] if str(path).startswith(home + os.sep) else str(path)


def _kill(run: subprocess.Popen) -> None:
    """Den Lauf samt latexmk und pdflatex beenden, die in derselben Prozessgruppe sind."""
    try:
        os.killpg(run.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
