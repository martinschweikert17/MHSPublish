"""XML einlesen. Kommentare werden so entfernt, dass keine falschen Absätze entstehen."""

import os
import re
from pathlib import Path

from lxml import etree

from mhspublish import bible


class XmlError(Exception):
    """Fehler in der Eingabe; die Meldungen sind für den Benutzer fertig formuliert."""

    def __init__(self, messages: list[str]):
        super().__init__("\n".join(messages))
        self.messages = messages


_MARK = ""


def read(path: Path):
    """Das Dokument mit allen <include>-Dateien; ihr Inhalt steht danach in <include>."""
    root = _parse(path, path.name)
    errors = []
    _include(root, path.name, path.parent, [path.resolve()], errors)
    if errors:
        raise XmlError(errors)
    bible.complete_hebrew(root)
    return root


def _include(root, shown, base, chain, errors) -> None:
    for el in list(root.iter("include")):
        src = (el.get("src") or "").strip()
        if not src:
            continue                        # meldet der Prüfer
        where = f"{shown}:{el.sourceline}: "
        if len(el) or (el.text or "").strip():
            errors.append(where + "<include> muss leer sein; der Inhalt kommt aus der Datei in „src“.")
            continue
        path = chain[-1].parent / src
        name = Path(os.path.relpath(path, base.resolve())).as_posix()
        if not path.is_file():
            errors.append(f"{where}Datei nicht gefunden: {name}")
            continue
        if path.resolve() in chain:
            errors.append(f"{where}{name} bindet sich selbst ein.")
            continue
        try:
            part = _parse(path, name)
        except XmlError as err:
            errors += err.messages
            continue
        if part.tag not in ("textunit", "block"):
            errors.append(f"{name}:{part.sourceline}: Eine eingebundene Datei muss aus einer <textunit> oder "
                          f"einem <block> (für mehrere) bestehen, nicht aus <{part.tag}>."
                          + (" Statt <heading> heißt es jetzt <textunit title=\"…\">." if part.tag == "heading" else ""))
            continue
        _include(part, name, base, [*chain, path.resolve()], errors)
        part.tail = None
        el.set("src", name)
        el.append(part)


def _parse(path: Path, shown: str):
    parser = etree.XMLParser(resolve_entities="internal", no_network=True, strip_cdata=True)
    try:
        root = etree.parse(str(path), parser).getroot()
    except etree.XMLSyntaxError as err:
        raise XmlError([f"{shown}:{err.lineno}: {_explain(err)}"]) from None
    except OSError as err:
        raise XmlError([f"{path}: nicht lesbar ({err})"]) from None
    _drop_comments(root)
    _titles(root)
    return root


def _titles(root) -> None:
    """Aus <textunit title="…" short="…"> auch ein <title> machen; alles Weitere kennt nur dieses."""
    for el in root.iter("textunit"):
        if "title" in el.attrib:
            title = el.makeelement("title", {"short": el.get("short")} if "short" in el.attrib else {})
            title.text, title.tail, el.text = el.get("title"), el.text, None
            el.insert(0, title)
            title.sourceline = el.sourceline


def _explain(err) -> str:
    msg = err.msg or "XML-Fehler"
    if "xmlParseEntityRef" in msg or "EntityRef" in msg:
        return "Ein einzelnes & muss als &amp; geschrieben werden."
    if "StartTag: invalid element name" in msg:
        return "Ein einzelnes < muss als &lt; geschrieben werden."
    if "Unescaped '<' not allowed in attributes" in msg:
        return ("In Attributen ist < nicht möglich, auch nicht mit \\ davor. Auszeichnungen gehen in einem eigenen Element: "
                "<title>…</title> in <textunit>, <term>…</term> in <item>. Oder es fehlt ein Anführungszeichen.")
    if "XML declaration allowed only at the start" in msg:
        return "Vor <?xml ...?> darf nichts stehen, auch kein Leerzeichen und keine Leerzeile."
    m = re.search(r"tag mismatch: (\S+) line (\d+) and ([^\s,]+)", msg)
    if m:
        return (f"</{m[3]}> passt nicht: Offen ist noch <{m[1]}> aus Zeile {m[2]}.")
    return f"Kein gültiges XML: {msg}"


def _drop_comments(root) -> None:
    for node in list(root.iter(etree.Comment, etree.ProcessingInstruction)):
        parent = node.getparent()
        if parent is None:
            continue
        rest = _MARK + (node.tail or "")
        prev = node.getprevious()
        if prev is not None:
            prev.tail = (prev.tail or "") + rest
        else:
            parent.text = (parent.text or "") + rest
        node.tail = None
        parent.remove(node)
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        el.text, el.tail = _clean(el.text), _clean(el.tail)


def _clean(text):
    if not text or _MARK not in text:
        return text
    # Zeilen, die nur aus Kommentaren bestehen, verschwinden ganz
    text = re.sub(rf"\n[ \t]*{_MARK}[ \t{_MARK}]*(?=\n)", "", text)
    return text.replace(_MARK, "")
