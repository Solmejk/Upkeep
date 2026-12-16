# PyInstaller build recipe — the same one for Windows and macOS.
# Build with:  python build.py   (or:  python -m PyInstaller Upkeep.spec)
# Output:      Windows: dist/Upkeep.exe  (one file; installer/upkeep.iss then wraps it in a Setup.exe)
#              macOS:   dist/Upkeep.app  (build.py then packs it into a .dmg)
#
# The app carries the code plus the bundled read-only files (icons,
# stylesheet). Your cache and data go to %APPDATA%\Upkeep (Windows) or
# ~/Library/Application Support/Upkeep (macOS) — see files/core/paths.py.

import os
import re
import sys
from pathlib import Path

ROOT = Path(SPECPATH)
FILES = ROOT / "files"
MAC = sys.platform == "darwin"
# the version macOS shows in Finder (build.py sets UPKEEP_VERSION); dev builds: 0.0.0
VERSION = os.environ.get("UPKEEP_VERSION", "")
VERSION = VERSION if re.fullmatch(r"\d+(\.\d+){0,2}", VERSION) else "0.0.0"

a = Analysis(
    [str(FILES / "main.py")],
    pathex=[str(FILES)],  # the app's modules import each other from files/
    datas=[
        (str(FILES / "assets"), "assets"),
        (str(FILES / "ui" / "style.qss"), "ui"),
    ],
    hiddenimports=["keyring.backends.macOS"] if MAC else [],
    excludes=["tkinter", "pytest", "IPython", "matplotlib"],
    noarchive=False,
)

pyz = PYZ(a.pure)

if not MAC:
    # Windows: everything in a single .exe
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="Upkeep",
        icon=str(FILES / "assets" / "app_icon.ico"),
        console=False,  # a windowed app — no console window
        upx=False,      # UPX-compressed exes trip antivirus tools more often
        runtime_tmpdir=None,
    )
else:
    # macOS: a normal app bundle (Upkeep.app), a folder rather than one file
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="Upkeep",
        console=False,
        upx=False,
    )
    coll = COLLECT(exe, a.binaries, a.datas, name="Upkeep", upx=False)
    app = BUNDLE(
        coll,
        name="Upkeep.app",
        icon=str(FILES / "assets" / "app_icon.png"),  # PyInstaller turns it into .icns (needs Pillow)
        bundle_identifier="io.github.solmejk.upkeep",
        info_plist={
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        },
    )
