"""RELAX-NG-Schema (Kompaktschreibweise) für Emacs, erzeugt aus spec.py.

Das Schema dient der Vervollständigung und der Prüfung beim Schreiben. Es ist nie strenger als
checker.py, meldet aber weniger (zum Beispiel keine fehlenden Verweisziele).

Nach Änderungen an spec.py neu schreiben:  python -m mhspublish.schema
"""

from pathlib import Path

from mhspublish import spec

DIRECTORY = Path(__file__).parent / "schema"
RNC = DIRECTORY / "mhspublish.rnc"
LOCATE = DIRECTORY / "schemas.xml"      # sagt Emacs, für welche Dokumente das Schema gilt

_NAME = 'xsd:string { pattern = "[A-Za-z]+" }'
_REGISTER = 'xsd:string { pattern = "[a-z]+" }'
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
    (None, "id"): _ID,
    (None, "span"): _NUMBER,
    (None, "start"): _NUMBER,
}
_NUMBERED = ("number", "alpha", "roman")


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

    limits = [] if tag in ("document", "preamble", "td", "th") else ["limits"]
    children = _refs(rule.children)
    if tag == "list":           # Begriffslisten haben andere Attribute und Punkte
        plain = _define("e.list", "list", [
            f'((attribute type {{ {_choice(_NUMBERED)} }}, {_attribute(tag, "start", None, False)}, '
            f'{_attribute(tag, "continue", spec.YESNO, False)})\n     | attribute type {{ "bullet" | "plain" }}?)',
            *attributes(("type", "start", "continue")), *limits, "e.item+"])
        terms = _define("e.terms", "list", [
            'attribute type { "terms" }', *attributes(("type", "start", "continue")), *limits, "e.term+"])
        return plain + "\n" + terms
    if tag == "item":
        flow = _mixed(children)
        return (_define("e.item", "item", [*limits, flow]) + "\n"
                + _define("e.term", "item", ["attribute term { text }", *limits, flow]))
    if tag == "document":
        single = {"meta": "", "preamble": "?", "front": "?", "back": "?"}
        rest = _mixed(_refs(rule.children - set(single)))
        body = "(" + " & ".join([*(_ref(c) + n for c, n in single.items()), rest]) + ")"
    elif tag in ("heading", "meta"):
        rest = _refs(rule.children - {"title"})
        body = f"(e.title+ & {_mixed(rest) if rule.text else '(' + ' | '.join(rest) + ')*'})"
    elif tag == "table":
        body = "(e.caption* & e.column* & e.tr+)"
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
        "# heading und block: Dateien für <include>",
        "start = e.document | e.heading | e.block\n",
        "limits =\n"
        f"  attribute lang {{ list {{ ({_choice(spec.LANGS)})+ }} }}?,\n"
        f"  attribute only {{ list {{ ({_choice(spec.TARGETS)})+ }} }}?\n",
        *(_element(tag, rule) for tag, rule in spec.ELEMENTS.items())])


def emacs() -> str:
    """Zeile für ~/.emacs."""
    return ("(with-eval-after-load 'rng-loc\n"
            f"  (add-to-list 'rng-schema-locating-files \"{LOCATE}\"))")


if __name__ == "__main__":
    RNC.write_text(rnc(), encoding="utf-8")
    print(f"{RNC} geschrieben.")
