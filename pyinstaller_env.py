"""Läuft im Binary vor dem Programm: latexmk, biber usw. sollen ihre eigenen Bibliotheken laden."""

import os

_original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
os.environ.pop("LD_LIBRARY_PATH", None)
if _original:
    os.environ["LD_LIBRARY_PATH"] = _original
