"""Was hinter der Oberfläche steckt; das Fenster selbst braucht einen Bildschirm."""

import tempfile
import unittest
from pathlib import Path

from mhspublish import checker, config, projects, reader


class ProjectsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_settings_survive(self):
        s = projects.Settings(self.dir / "neu" / "gui.ini")
        self.assertEqual((s.editor, s.known()), (projects.EDITOR, []))
        p = s.project(self.dir / "50% [Ps] ü.xml")
        self.assertEqual((p.formats, p.langs, p.show), (["pdf"], [], True))
        self.assertEqual(p.name, "50% [Ps] ü")
        p.title = "Ps 40: 50% „Warten“"
        self.assertEqual(p.name, p.title)
        p.known, p.formats, p.langs, p.show, p.nowarnings = True, ["html", "epub"], ["en"], False, True
        s.project(self.dir / "unbekannt.xml").formats = []
        s.last, s.editor, s.viewers["pdf"] = p.file, "vi %s", "evince"
        s.save()
        t = projects.Settings(s.path)
        self.assertEqual((t.projects, t.last, t.editor, t.viewers), (s.projects, s.last, s.editor, s.viewers))
        self.assertEqual(t.known(), [p])

    def test_forget(self):
        s = projects.Settings(self.dir / "gui.ini")
        a, b = (s.project(self.dir / f"{x}.xml") for x in "ab")
        a.known = b.known = True
        s.last = a.file
        s.forget(a.file)
        s.forget(b.file)
        self.assertEqual((s.known(), list(s.projects)), ([], [a.file]))

    def test_document_title(self):
        file = self.dir / "a_b.xml"
        for title, name in (("<title>Das <em>große</em>\n  Buch<!-- x --></title>", "Das große Buch"), ("<title/>", "a_b"),
                            ("", "a_b"), ("<title>Offen", "Offen")):
            file.write_text(f"<document><meta>{title}</meta></document>", encoding="utf-8")
            self.assertEqual(projects.document_title(file), name)
        file.write_text("", encoding="utf-8")
        self.assertEqual(projects.document_title(file), "a_b")

    def test_create(self):
        name = projects.file_name(" Ps  40 ")
        self.assertEqual(name, "Ps_40.xml")
        for kind in projects.TYPES.values():
            file = projects.create(self.dir, f"Ps 40 {kind}", name, kind, "en", "A & <B>")
            root = reader.read(file)
            self.assertEqual((root.get("type"), root.get("lang")), (kind, "en"))
            self.assertEqual(root.findtext("meta/title"), "A & <B>")
            self.assertEqual(checker.check(root, file.name, config.Config.load(file.parent)), [])
        for folder, wrong, title in (("Ps 40 book", name, "T"), ("", name, "T"), ("..", name, "T"), ("a/b", name, "T"),
                                     ("neu", "", "T"), ("neu", "../x", "T"), ("neu", name, " ")):
            with self.assertRaises(ValueError):
                projects.create(self.dir, folder, wrong, "book", "de", title)
        self.assertFalse((self.dir / "neu").exists())

    def test_runs(self):
        p = projects.Project(self.dir / "a.xml", formats=["pdf", "html", "epub"])
        x = str(p.file)
        self.assertEqual([r[0] for r in projects.runs(p, ["de", "en"], force=True)], [
            [x, "--lang", "de", "--html", "--epub"], [x, "--lang", "de", "--force", "--nowarnings"],
            [x, "--lang", "en", "--html", "--epub", "--nowarnings"], [x, "--lang", "en", "--force", "--nowarnings"]])
        self.assertEqual(projects.runs(p, ["de"])[0][1], [self.dir / "a_DE.html", self.dir / "a_DE.epub"])
        p.nowarnings = True
        self.assertEqual(projects.runs(p, ["de"], check=True), [([x, "--check", "--nowarnings"], [])])

    def test_places(self):
        (self.dir / "ka pitel").mkdir()
        for name in ("h.xml", "h.tex", "ka pitel/a.xml"):
            (self.dir / name).touch()
        for text, expected in (
                ("ka pitel/a.xml:3: Unbekanntes Element <falsch>.", [("ka pitel/a.xml:3", "ka pitel/a.xml", 3)]),
                ("h.xml:2: Warnung: <x> ist leer.", [("h.xml:2", "h.xml", 2)]),
                ("Hinweis: h.xml:12: fehlt", [("h.xml:12", "h.xml", 12)]),
                ("  h.xml, bei Zeile 5: Undefined \\foo (h.tex:182)",
                 [("h.xml, bei Zeile 5", "h.xml", 5), ("h.tex:182", "h.tex", 182)]),
                ("  Präambel: Fehler (h.tex:7)", [("h.tex:7", "h.tex", 7)]),
                ("fehlt.xml:3: x", []), ("h.tex geschrieben (de und en).", []), ("LaTeX, 1. Durchgang", [])):
            found = [(text[a:b], str(f.relative_to(self.dir)), n) for a, b, f, n in projects.places(text, self.dir)]
            self.assertEqual(found, expected)

    def test_launch_at_line(self):
        editor, file = self.dir / "vim", self.dir / "a b.xml"
        editor.write_text('#!/bin/sh\nprintf "%s|" "$@" > "$0.out"\n')
        editor.chmod(0o755)
        for name, line, expected in (("vim", 7, f"-x|+7|{file}|"), ("vim", None, f"-x|{file}|"),
                                     ("kate", 7, f"-x|-l|7|{file}|"), ("code", 7, f"-x|-g|{file}:7|"),
                                     ("anderer", 7, f"-x|{file}|")):
            program = editor.rename(self.dir / name) if not (self.dir / name).exists() else self.dir / name
            editor = program
            projects.launch(f"{program} -x", file, line).wait()
            self.assertEqual((self.dir / f"{name}.out").read_text(), expected)

    def test_problem(self):
        self.assertEqual(projects.problem("sh -c"), "")
        for command in ("", "'offen", "gibt-es-nicht -n"):
            self.assertTrue(projects.problem(command))


if __name__ == "__main__":
    unittest.main()
