# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Sherlock Desktop (Windows PC app).
# Build with:  python -m PyInstaller --noconfirm --clean --distpath desktop/dist --workpath desktop/build desktop/sherlock.spec
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent      # repo root (SPECPATH = <repo>/desktop)
ASSETS = ROOT / "desktop" / "assets"

datas = [
    # site manifest read at runtime by sherlock_desktop.resources.bundled_sites_path()
    (str(ROOT / "sherlock_project" / "resources" / "data.json"), "sherlock_project/resources"),
    # lets sherlock_project.__init__.get_version() read the version when no package metadata exists
    (str(ROOT / "pyproject.toml"), "."),
    (str(ASSETS), "desktop/assets"),
]

hiddenimports = [
    "sherlock_project.query",
    "sherlock_project.sites",
    "sherlock_project.result",
    "sherlock_project.notify",
    "PySide6.QtMultimedia",
    "PySide6.QtNetwork",
    "bs4",
]

a = Analysis(
    [str(ROOT / "desktop" / "launcher.py")],
    pathex=[str(ROOT), str(ROOT / "desktop")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter", "pandas", "numpy", "openpyxl", "pytest", "PIL", "matplotlib", "tomli",
        "IPython", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
        "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets",
        "PySide6.QtMultimediaWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtSql",
        "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtBluetooth", "PySide6.QtPositioning",
        "PySide6.QtLocation", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtOpenGL",
        "PySide6.QtOpenGLWidgets", "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtSvg",
        "PySide6.QtSvgWidgets", "PySide6.QtPrintSupport", "PySide6.QtDBus",
        "PySide6.QtXml", "PySide6.QtConcurrent", "PySide6.QtHelp", "PySide6.QtUiTools",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Sherlock",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ASSETS / "sherlock.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Sherlock",
)
