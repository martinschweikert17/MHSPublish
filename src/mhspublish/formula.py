"""Einfache Formeln als HTML."""

import re
from html import escape

_SYMBOLS = {
    "cdot": "·", "times": "×", "div": "÷", "pm": "±", "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥",
    "neq": "≠", "ne": "≠", "approx": "≈", "equiv": "≡", "infty": "∞", "to": "→", "rightarrow": "→",
    "Rightarrow": "⇒", "leftarrow": "←", "sum": "∑", "prod": "∏", "int": "∫", "in": "∈", "ldots": "…",
    "dots": "…", "quad": " ", "qquad": " ", ",": " ", ";": " ", " ": " ", "!": "", "{": "{",
    "}": "}", "lbrace": "{", "rbrace": "}", "%": "%", "left": "", "right": "",
    "partial": "∂", "degree": "°", "sin": "sin", "cos": "cos", "tan": "tan", "log": "log", "ln": "ln",
    **dict(zip("alpha beta gamma delta epsilon varepsilon zeta eta theta iota kappa lambda mu nu xi pi rho "
               "sigma tau upsilon phi varphi chi psi omega".split(), "αβγδεεζηθικλμνξπρστυφφχψω")),
    **dict(zip("Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega".split(), "ΓΔΘΛΞΠΣΦΨΩ")),
}
_TOKEN = re.compile(r"\\([A-Za-z]+|.)|([A-Za-z]+)|(\s+)|(.)", re.S)


def html(tex: str) -> str | None:
    """Einfache Formel als HTML, None bei allem, was darüber hinausgeht."""
    tokens = [m.groups() for m in _TOKEN.finditer(tex)]
    try:
        out, rest = _math(tokens, 0, False)
    except (KeyError, IndexError):
        return None
    return out if rest == len(tokens) else None


def _math(tokens, i, group):
    out = []
    while i < len(tokens):
        command, letters, space, char = tokens[i]
        if char == "}" and group:
            return "".join(out), i + 1
        if char in ("^", "_"):
            inner, i = _argument(tokens, i + 1)
            tag = "sup" if char == "^" else "sub"
            out.append(f"<{tag}>{inner}</{tag}>")
            continue
        if command in ("frac", "sqrt", "text", "mathrm"):
            first, i = _argument(tokens, i + 1)
            if command == "frac":
                second, i = _argument(tokens, i)
                first = "/".join(f"({x})" if len(re.sub(r"<[^>]*>", "", x)) > 1 else x for x in (first, second))
            elif command == "sqrt":
                first = f"√({first})"
            else:
                first = re.sub(r"</?i>", "", first)
            out.append(first)
            continue
        if char == "{":
            inner, i = _math(tokens, i + 1, True)
            out.append(inner)
            continue
        if command is not None:
            out.append(_SYMBOLS[command])
        elif letters:
            out.append(f"<i>{letters}</i>")
        elif char:
            if char in "&}":
                raise KeyError(char)
            out.append({"-": "−", "=": " = ", "+": " + "}.get(char) or escape(char))
        i += 1
    if group:
        raise IndexError
    return "".join(out), i


def _argument(tokens, i):
    while tokens[i][2]:
        i += 1
    if tokens[i][3] == "{":
        return _math(tokens, i + 1, True)
    command, letters, _, char = tokens[i]
    if letters and len(letters) > 1:            # x^ab: nur das a gehört zum Exponenten
        tokens[i] = (None, letters[1:], None, None)
        return f"<i>{letters[0]}</i>", i
    return _math([tokens[i]], 0, False)[0], i + 1
