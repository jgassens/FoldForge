# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

project_root = Path(SPECPATH).parent
src_root = project_root / "src"
entry_script = project_root / "packaging" / "foldforge_entry.py"

hiddenimports = [
    "foldfoundry.launcher",
    "foldfoundry.cli",
    "InquirerPy",
    "InquirerPy.inquirer",
]

a = Analysis(
    [str(entry_script)],
    pathex=[str(src_root), str(project_root)],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "_tkinter",
        "tcl",
        "tk",
        "setuptools",
        "pkg_resources",
        "distutils",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="foldforge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
