"""Was hinter der Oberfläche steckt; das Fenster selbst braucht einen Bildschirm."""

import tempfile
import unittest
from pathlib import Path

from lxml import etree

from mhspublish import checker, config, projects, reader, spec


class ProjectsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_settings_survive(self):
        s = projects.Settings(self.dir / "neu" / "gui.ini")
        self.assertEqual((s.editor, s.known()), (projects.EDITOR, []))
        p = s.project(self.dir / "50% [Ps] ü.xml")
        self.assertEqual((p.format, p.lang, p.show), ("pdf", "", True))
        self.assertEqual(p.name, "50% [Ps] ü")
        p.title, p.edit = "Ps 40: 50% „Warten“", "k/50% b.xml"
        self.assertEqual(p.name, p.title)
        p.known, p.format, p.lang, p.show, p.nowarnings = True, "epub", "en", False, True
        s.project(self.dir / "unbekannt.xml")
        s.open = [self.dir / "unbekannt.xml", p.file]
        s.last, s.editor, s.viewers["pdf"] = p.file, "vi %s", "evince"
        s.save()
        t = projects.Settings(s.path)
        self.assertEqual((t.projects, t.last, t.editor, t.viewers), (s.projects, s.last, s.editor, s.viewers))
        self.assertEqual((t.known(), t.open), ([p], s.open))

    def test_old_settings(self):
        """Früher waren mehrere Formate und Sprachen möglich."""
        ini = self.dir / "gui.ini"
        ini.write_text("[Allgemein]\nletztes = /a.xml\n[Projekt 1]\ndatei = /a.xml\nformate = html epub\nsprachen = en\n"
                       "[Projekt 2]\ndatei = /b.xml\nformate =\nsprachen =\n", encoding="utf-8")
        self.assertEqual([(p.format, p.lang) for p in projects.Settings(ini).projects.values()],
                         [("html", "en"), ("pdf", "")])
        self.assertEqual(projects.Settings(ini).open, [Path("/a.xml")])     # noch ohne Tabs

    def test_forget(self):
        s = projects.Settings(self.dir / "gui.ini")
        a, b = (s.project(self.dir / f"{x}.xml") for x in "ab")
        a.known = b.known = True
        s.open = [a.file]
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

    def test_arguments(self):
        p = projects.Project(self.dir / "a.xml")
        x = str(p.file)
        self.assertEqual(projects.arguments(p, "de", force=True), [x, "--lang", "de", "--force"])
        p.format, p.nowarnings = "epub", True
        self.assertEqual(projects.arguments(p, "en", force=True), [x, "--lang", "en", "--epub", "--nowarnings"])
        self.assertEqual(projects.arguments(p, "de", check=True), [x, "--check", "--nowarnings"])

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

    def test_insert(self):
        """Aufruf und Antworten von emacsclient, hier durch ein Skript ersetzt."""
        client = self.dir / "emacsclient"
        command = f"{client} -n -s nebenan -a emacs"
        for answer, expected in (('echo "\\"a.xml, Zeile 3\\""', "a.xml, Zeile 3"),
                                 ('echo "*ERROR*: Nur lesen." >&2; exit 1', ValueError), ("exit 1", ValueError)):
            client.write_text(f'#!/bin/sh\nprintf "%s|" "$@" > "$0.out"\n{answer}\n')
            client.chmod(0o755)
            if expected is ValueError:
                self.assertRaises(ValueError, projects.insert, command, "x")
            else:
                self.assertEqual(projects.insert(command, '<bible ref="Mt 1:1"/>'), expected)
        projects_call = Path(f"{client}.out").read_text()
        self.assertTrue(projects_call.startswith("-s|nebenan|-a|false|--eval|"), projects_call)
        self.assertEqual([projects.uses_emacs(x) for x in (command, "kate", "a 'b")], [True, False, False])

    def test_insert_blocks(self):
        client = self.dir / "emacsclient"
        client.write_text('#!/bin/sh\nprintf "%s" "$*" > "$0.out"\necho "\\"a.xml, Zeile 3\\""\n')
        client.chmod(0o755)
        self.assertEqual(projects.insert_blocks(str(client), "Eins\n\nZwei \"2\"\ndrei\n"), "a.xml, Zeile 3")
        self.assertIn('\'("Eins\n\n" "Zwei \\"2\\"\n" "drei") indent', Path(f"{client}.out").read_text())

    def test_emacs_menu(self):
        """Jede Vorlage ist gültiges XML mit genau einer Stelle für den Cursor."""
        def calls(items):
            for item in filter(None, items):
                yield from [item[1]] if isinstance(item[1], str) else calls(item[1])
        found = list(calls(projects.EMACS_MENU))
        self.assertEqual(len(found), len(set(found)))
        for call in found:
            self.assertRegex(call, r"(?s)\A\((call-interactively 'mhspublish-[a-z-]+|mhspublish-(list-of-type|environment) \".*\")\)\Z")
            if "environment" in call:
                template = call.split(" ", 1)[1][1:-2].replace('\\"', '"')
                self.assertEqual(template.replace("<![CDATA[", "").count("!"), 1)
                self.assertIn(etree.fromstring(template).tag, spec.ELEMENTS)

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

    def test_parts(self):
        main = self.dir / "Buch.xml"
        (self.dir / "k").mkdir()
        main.write_text('<document><include src="Buch_A.xml"/><!-- <include src="Buch_C.xml"/> -->'
                        '<include src="k/b.xml"/><include src="fehlt.xml"/><include/></document>')
        (self.dir / "Buch_A.xml").write_text('<textunit><p>kaputt</textunit>')
        (self.dir / "Buch_C.xml").write_text('<textunit/>')
        (self.dir / "k/b.xml").write_text('<block><include src="c.xml"/><include src="../Buch.xml"/></block>')
        (self.dir / "k/c.xml").write_text('<textunit/>')
        found = projects.parts(main)
        self.assertEqual(found, ["Buch_A.xml", "k/b.xml", "k/c.xml"])
        self.assertEqual([projects.part_label(main, x) for x in found], ["A", "k/b", "k/c"])
        self.assertEqual(projects.parts(self.dir / "gibt-es-nicht.xml"), [])

    def test_open_window(self):
        client, file = self.dir / "emacsclient", self.dir / "a b.xml"
        for answer, options, expected in (("nil", "-n", f"-c|-n|{file}|"), ("t", "-n", None), ("nil", "-t", f"-t|{file}|")):
            client.write_text(f'#!/bin/sh\ncase "$*" in *--eval*) echo {answer};; *) printf "%s|" "$@" > "$0.out";; esac\n')
            client.chmod(0o755)
            process = projects.open_window(f"{client} {options}", file)
            if expected is None:
                self.assertIsNone(process)
            else:
                process.wait()
                self.assertEqual(Path(f"{client}.out").read_text(), expected)

    def test_problem(self):
        self.assertEqual(projects.problem("sh -c"), "")
        for command in ("", "'offen", "gibt-es-nicht -n"):
            self.assertTrue(projects.problem(command))


if __name__ == "__main__":
    unittest.main()
