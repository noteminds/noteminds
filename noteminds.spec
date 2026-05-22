# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for NoteMinds.

Build a onedir bundle (faster startup, smaller download than --onefile after
zstd compression at NSIS-wrap time):

    .venv\\Scripts\\pyinstaller.exe noteminds.spec --noconfirm --clean

Output: dist\\NoteMinds\\NoteMinds.exe (+ supporting DLLs/data).

Design notes:
- Entry point is app.py (NiceGUI / FastAPI / uvicorn).
- All user-mutable state lives in %USERPROFILE%\\.noteminds (see config.py).
  The bundle is read-only at runtime.
- GGUF model weights are NOT bundled. Phi-3.5-mini Q4_K_M is ~2.3 GB and
  ships via a first-run downloader (TBD, Day 2 task). The bundle assumes
  the user has dropped the GGUF into ~/.noteminds/models, or will be
  prompted on first launch.
- CUDA wheels for llama-cpp-python / torch bundle their own DLLs; we just
  ride on collect_all to grab them.
"""
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

block_cipher = None
ROOT = Path(SPECPATH)

# ── Bundled data: bundled-only assets ────────────────────────────────────────
datas = [
    (str(ROOT / "demo_data"), "demo_data"),
    (str(ROOT / "static"), "static"),
]

binaries = []
hiddenimports = []

# ── Heavy third-party packages with dynamic imports / data files ─────────────
# collect_all returns (datas, binaries, hiddenimports) for everything PyInstaller
# can find on disk for that package — the simplest way to handle libraries like
# llama_cpp (native DLLs) and chromadb (a forest of optional adapters).
for pkg in (
    "llama_cpp",
    "chromadb",
    "sentence_transformers",
    "transformers",
    "tokenizers",
    "huggingface_hub",
    "nicegui",
    "whisper",
    "faster_whisper",
    "kokoro",
    "soundfile",
    "imageio_ffmpeg",
):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception as e:
        print(f"[spec] WARN: collect_all({pkg!r}) failed: {e}")

# Submodules that PyInstaller's static analysis misses because they're loaded
# via importlib / __import__ at runtime.
for pkg in ("chromadb.utils", "chromadb.api"):
    hiddenimports += collect_submodules(pkg)

# Project-local modules — the tab modules are loaded via build_*_tab()
# references from app.py, which PyInstaller catches, but list them explicitly
# in case future code paths add lazy imports.
hiddenimports += [
    "ui_pkg",
    "ui_pkg.state",
    "ui_pkg.theme",
    "ui_pkg.widgets",
    "ui_pkg.routes",
    "ui_pkg.tabs.chat",
    "ui_pkg.tabs.onboarding",
    "ui_pkg.tabs.settings",
    "ui_pkg.tabs.graph_tab",
    "ui_pkg.tabs.photo",
]

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        # Cut weight where we know we don't need it. Adjust as failures
        # surface — better to under-exclude than break the build.
        # NOTE: do NOT exclude scipy — sentence_transformers → sklearn
        # imports it eagerly and a frozen build crashes on startup.
        "tkinter",
        "matplotlib.tests",
        "numpy.tests",
        "bitsandbytes",  # transformers optional dep, ~400 MB CUDA DLLs we never load
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NoteMinds",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,        # keep console for first builds — switch to False once stable
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon: requires .ico (SVG not supported by Windows PE). Skip for now —
    # add a real .ico in Day 2 polish.
    icon=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="NoteMinds",
)
