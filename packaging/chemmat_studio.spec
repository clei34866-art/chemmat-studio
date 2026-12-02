# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for ChemMat Studio Windows standalone package."""
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT / "backend"))
FRONTEND_DIST = ROOT / "frontend" / "dist"
BACKEND_APP = ROOT / "backend" / "app"
ICON_FILE = ROOT / "packaging" / "chemmat.ico"

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "backend")],
    binaries=[],
    datas=[
        (str(FRONTEND_DIST), "frontend/dist"),
    ],
    hiddenimports=sorted(
        set(
            collect_submodules("app")
            + [
                "uvicorn.logging",
                "uvicorn.loops",
                "uvicorn.loops.auto",
                "uvicorn.protocols",
                "uvicorn.protocols.http",
                "uvicorn.protocols.http.auto",
                "uvicorn.protocols.websockets",
                "uvicorn.protocols.websockets.auto",
                "uvicorn.lifespan",
                "uvicorn.lifespan.on",
                "multipart",
                "python_multipart",
                "scipy.linalg",
                "scipy.ndimage",
                "scipy.optimize",
                "scipy.signal",
                "scipy.special._cdflib",
                "matplotlib.backends.backend_agg",
                "matplotlib.backends.backend_svg",
                "matplotlib.backends.backend_pdf",
                "PIL.Image",
                "openpyxl",
                "cv2",
                "sqlite3",
            ]
        )
    ),
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "PyQt5", "PyQt6", "PySide6"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ChemMatStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    icon=str(ICON_FILE),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="ChemMatStudio",
)
