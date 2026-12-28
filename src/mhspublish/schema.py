"""RELAX-NG-Schema (Kompaktschreibweise) für Emacs und DTD für andere Editoren, erzeugt aus spec.py.

Beide dienen der Vervollständigung und der Prüfung beim Schreiben. Sie sind nie strenger als
checker.py, melden aber weniger (zum Beispiel keine fehlenden Verweisziele). Die DTD kann weniger
ausdrücken als das Schema.

Nach Änderungen an spec.py neu schreiben:  python -m mhspublish.schema
"""

import os
import shutil
import sys
from pathlib import Path

from mhspublish import spec

DIRECTORY = Path(__file__).parent / "schema"
RNC = DIRECTORY / "mhspublish.rnc"
DTD = DIRECTORY / "mhspublish.dtd"
LOCATE = DIRECTORY / "schemas.xml"      # sagt Emacs, für welche Dokumente das Schema gilt

_NAME = 'xsd:string { pattern = "[A-Za-z]+" }'
_REGISTER = 'xsd:string { pattern = "[a-z]+" }'
_WORD = '"yes" | "no" | text'
_ID = 'xsd:string { pattern = "[A-Za-z0-9_.:\\-]+" }'
_NUMBER = 'xsd:string { pattern = "[0-9]+" }'
_LENGTH = r"[0-9]+(\.[0-9]+)?(cm|mm|em|pt{})"
# Attribute mit festem Aufbau; (None, Name) gilt für alle Elemente
_VALUES = {
    ("document", "type"): spec.DOC_TYPES,
    ("document", "top"): spec.LEVELS,
    ("define", "name"): _NAME,
    ("use", "name"): _NAME,
    ("index", "name"): _REGISTER,
    ("printindex", "name"): _REGISTER,
    ("figure", "width"): f'xsd:string {{ pattern = "{_LENGTH.format("|%")}" }}',
    ("figure", "height"): f'xsd:string {{ pattern = "{_LENGTH.format("")}" }}',
    ("hebrew", "index"): _WORD,
    ("greek", "index"): _WORD,
    (None, "id"): _ID,
    (None, "span"): _NUMBER,
    (None, "start"): _NUMBER,
}
_NUMBERED = ("number", "alpha", "roman")
_UNLIMITED = ("document", "preamble", "cell")   # ohne lang und only


def _choice(values) -> str:
    return " | ".join(f'"{v}"' for v in values)


def _attribute(tag, name, values, required) -> str:
    values = values or _VALUES.get((tag, name)) or _VALUES.get((None, name)) or "text"
    if not isinstance(values, str):
        values = _choice(values)
    return f"attribute {name} {{ {values} }}" + ("" if required else "?")


def _ref(tag) -> str:
    return f"e.{tag}"       # das Präfix vermeidet Schlüsselwörter wie „list“


def _refs(tags) -> list[str]:
    refs = [_ref(t) for t in sorted(tags)]
    if "list" in tags:
        refs.insert(refs.index("e.list") + 1, "e.terms")
    return refs


def _define(name, tag, parts) -> str:
    return f"{name} =\n  element {tag} {{\n    " + ",\n    ".join(parts) + "\n  }\n"


def _element(tag, rule) -> str:
    def attributes(skip=()):
        return [_attribute(tag, name, values, name in rule.required)
                for name, values in rule.attrs.items() if name not in skip]

    limits = [] if tag in _UNLIMITED else ["limits"]
    children = _refs(rule.children)
    if tag == "list":           # Begriffslisten haben andere Attribute und Punkte
        plain = _define("e.list", "list", [
            f'((attribute type {{ {_choice(_NUMBERED)} }}, {_attribute(tag, "start", None, False)}, '
            f'{_attribute(tag, "continue", spec.YESNO, False)})\n     | attribute type {{ "bullet" | "plain" }}?)',
            *attributes(("type", "start", "continue", "bold")), *limits, "e.item+"])
        terms = _define("e.terms", "list", [
            'attribute type { "terms" }', *attributes(("type", "start", "continue")), *limits, "e.termitem+"])
        return plain + "\n" + terms
    if tag == "item":
        flow = _mixed(_refs(rule.children - {"term"}))
        return (_define("e.item", "item", [*limits, flow]) + "\n"
                + _define("e.termitem", "item", [      # der Begriff als Attribut oder als <term>
                    *limits, f"((attribute term {{ text }}, {flow})\n     | (e.term+, {flow}))"]))
    if tag == "document":
        single = {"meta": "", "preamble": "?", "front": "?", "back": "?"}
        rest = _mixed(_refs(rule.children - set(single)))
        body = "(" + " & ".join([*(_ref(c) + n for c, n in single.items()), rest]) + ")"
    elif tag == "textunit":     # der Titel als Attribut oder als <title>
        rest = _mixed(_refs(rule.children - {"title"}))
        body = (f"((attribute title {{ text }}, attribute short {{ text }}?, {rest})\n"
                f"     | (e.title+ & {rest}))")
        return _define(_ref(tag), tag, [*attributes(("title", "short")), *limits, body])
    elif tag == "meta":
        body = f"(e.title+ & ({' | '.join(_refs(rule.children - {'title'}))})*)"
    elif tag == "table":
        body = "(e.caption* & e.column* & e.row+)"
    elif tag == "include" or not children:
        body = "text" if rule.text else "empty"
    elif rule.text:
        body = _mixed(children)
    else:
        body = "(" + " | ".join(children) + ")*"
    return _define(_ref(tag), tag, [*attributes(), *limits, body])


def _mixed(children) -> str:
    return "(" + " | ".join(["text", *children]) + ")*"


def rnc() -> str:
    return "\n".join([
        "# Erzeugt aus spec.py mit: python -m mhspublish.schema\n",
        "# textunit und block: Dateien für <include>",
        "start = e.document | e.textunit | e.block\n",
        "limits =\n"
        f"  attribute lang {{ list {{ ({_choice(spec.LANGS)})+ }} }}?,\n"
        f"  attribute only {{ list {{ ({_choice(spec.TARGETS)})+ }} }}?\n",
        *(_element(tag, rule) for tag, rule in spec.ELEMENTS.items())])


def _dtd_type(tag, name, values) -> str:
    values = values or _VALUES.get((tag, name)) or _VALUES.get((None, name))
    if values in (_NAME, _REGISTER, _ID, _NUMBER):
        return "NMTOKEN"        # nicht ID: deutsche und englische Fassung dürfen dieselbe id haben
    return "CDATA" if values is None or isinstance(values, str) else f"({' | '.join(values)})"


def _dtd_element(tag, rule) -> str:
    children = sorted(rule.children)
    if tag == "include" or not (children or rule.text):
        body = "EMPTY"
    elif rule.text:
        body = f"(#PCDATA | {' | '.join(children)})*" if children else "(#PCDATA)"
    else:
        body = f"({' | '.join(children)})" + ("+" if tag in ("list", "table") else "*")
    lines = [f"  {name} {_dtd_type(tag, name, values)} {'#REQUIRED' if name in rule.required else '#IMPLIED'}"
             for name, values in rule.attrs.items()] + ([] if tag in _UNLIMITED else ["  %limits;"])
    return f"<!ELEMENT {tag} {body}>\n" + (f"<!ATTLIST {tag}\n" + "\n".join(lines) + ">\n" if lines else "")


def dtd() -> str:
    return "\n".join([
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<!-- Erzeugt aus spec.py mit: python -m mhspublish.schema\n",
        '     <!DOCTYPE document SYSTEM "mhspublish.dtd">',
        "     In Dateien für <include> steht textunit oder block statt document. -->\n",
        f"<!-- lang: {', '.join(spec.LANGS)}; only: {', '.join(spec.TARGETS)}; mehrere durch Leerzeichen getrennt -->",
        '<!ENTITY % limits "lang NMTOKENS #IMPLIED\n  only NMTOKENS #IMPLIED">\n',
        *(_dtd_element(tag, rule) for tag, rule in spec.ELEMENTS.items())])


def emacs() -> str:
    """Zeile für ~/.emacs."""
    locate = LOCATE
    if getattr(sys, "frozen", False):       # das Binary entpackt sich nur vorübergehend
        target = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "mhspublish" / "schema"
        shutil.copytree(DIRECTORY, target, dirs_exist_ok=True)
        locate = target / LOCATE.name
    return ("(with-eval-after-load 'rng-loc\n"
            f"  (add-to-list 'rng-schema-locating-files \"{locate}\"))")


if __name__ == "__main__":
    RNC.write_text(rnc(), encoding="utf-8")
    DTD.write_text(dtd(), encoding="utf-8")
    print(f"{RNC} und {DTD.name} geschrieben.")
