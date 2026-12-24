# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building standalone single-file LumenCitizen.exe."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

root = Path(SPECPATH)

datas = []
binaries = []
hiddenimports = [
    "hid",
    "grpc",
    "google.protobuf",
    "requests",
    "certifi",
] + collect_submodules("google.protobuf")

# Bundle LumenCitizen icons and logo assets
assets_dir = root / "assets"
if assets_dir.exists():
    datas.append((str(assets_dir), "assets"))

# Bundle third-party license notices (required by Star Citizen SDK Terms)
notices_dir = root / "THIRD_PARTY_NOTICES"
if notices_dir.exists():
    datas.append((str(notices_dir), "THIRD_PARTY_NOTICES"))

# Bundle hidapi native binaries so physical VKB USB LED control works standalone
import hid  # noqa: F401
h_datas, h_bins, h_hidden = collect_all("hid")
datas += h_datas
binaries += h_bins
hiddenimports += h_hidden

# Bundle certifi CA certificates so HTTPS Home Assistant servers validate cleanly
try:
    import certifi  # noqa: F401
    c_datas, c_bins, c_hidden = collect_all("certifi")
    datas += c_datas
    binaries += c_bins
    hiddenimports += c_hidden
except Exception:
    pass

# Bundle compiled Star Citizen protobuf stubs if present at build time (skip __pycache__)
sc_proto_dir = root / "src" / "sc_proto"
if sc_proto_dir.exists() and any(sc_proto_dir.rglob("*_pb2_grpc.py")):
    for py_file in sc_proto_dir.rglob("*.py"):
        rel_parent = py_file.relative_to(root).parent
        datas.append((str(py_file), str(rel_parent)))

icon_path = assets_dir / "LumenCitizen.ico"

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "numpy",
        "scipy",
        "pandas",
        "PySide6.QtWebEngine",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "PySide6.QtMultimedia",
        "PySide6.QtDesigner",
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
    name="LumenCitizen",
    icon=str(icon_path) if icon_path.exists() else None,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
