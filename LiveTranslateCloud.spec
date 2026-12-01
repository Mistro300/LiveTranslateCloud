# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for LiveTranslate Cloud (--onedir --windowed)."""

from PyInstaller.utils.hooks import (
    collect_all,
    collect_data_files,
    collect_submodules,
)

datas = [
    ("assets", "assets"),
]
binaries = []
hiddenimports = [
    "PyQt6.sip",
    "PyQt6.QtCore",
    "PyQt6.QtGui",
    "PyQt6.QtWidgets",
    "google.genai",
    "google.genai.types",
    "google.genai.errors",
    "google.auth",
    "google.auth.transport.requests",
    "groq",
    "deep_translator",
    "numpy",
    "certifi",
    "truststore",
    "httpx",
    "httpx2",
    "httpcore",
    "httpcore2",
    "anyio",
    "anyio._backends._asyncio",
    "pydantic",
    "pydantic_core",
    "packaging.version",
    "websockets",
    "bs4",
    "requests",
]

# Collect pyaudiowpatch binaries/extensions (WASAPI loopback PortAudio DLLs)
pa_datas, pa_bins, pa_hidden = collect_all("pyaudiowpatch")
datas += pa_datas
binaries += pa_bins
hiddenimports += pa_hidden

# Bundle SSL root certificates (certifi) + truststore
datas += collect_data_files("certifi")
hiddenimports += collect_submodules("google.genai")
hiddenimports += collect_submodules("deep_translator")

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "torch",
        "torchaudio",
        "torchvision",
        "tensorflow",
        "transformers",
        "faster_whisper",
        "whisper",
        "ctranslate2",
        "scipy",
        "matplotlib",
        "tkinter",
        "pytest",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LiveTranslateCloud",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # --windowed: no black console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/app_icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="LiveTranslateCloud",
)
