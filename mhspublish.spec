# PyInstaller: Programm als einzelne Datei, z.B.
#   pyinstaller --noconfirm --distpath ~/bin mhspublish.spec

a = Analysis(
    ["src/mhspublish/__main__.py"],
    pathex=["src"],
    datas=[(f"src/mhspublish/{d}", f"mhspublish/{d}") for d in ("templates", "schema", "icons", "latex2ebook/data")]
    + [(f"{d}/{d}_DE.pdf", "mhspublish/doku") for d in ("anleitung", "spickzettel")],
    runtime_hooks=["pyinstaller_env.py"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="mhspublish", console=True, upx=False)
