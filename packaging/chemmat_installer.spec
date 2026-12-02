# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onefile spec for ChemMat Studio Windows GUI + Silent Setup Installer."""
from pathlib import Path

ROOT = Path(SPECPATH).parent
PORTABLE_ZIP = ROOT / "dist" / "ChemMatStudio-v0.4.0-win64-portable.zip"
ICON_FILE = ROOT / "packaging" / "chemmat.ico"

a = Analysis(
    [str(ROOT / "packaging" / "installer_gui.py")],
    pathex=[str(ROOT / "packaging")],
    binaries=[],
    datas=[
        (str(PORTABLE_ZIP), "."),
        (str(ICON_FILE), "."),
    ],
    hiddenimports=["tkinter", "tkinter.ttk", "tkinter.filedialog", "tkinter.messagebox", "winreg"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "numpy",
        "scipy",
        "pandas",
        "matplotlib",
        "cv2",
        "PIL",
        "openpyxl",
        "fastapi",
        "uvicorn",
        "pydantic",
        "starlette",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ChemMatStudio-v0.4.0-win64-setup",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ICON_FILE),
)
