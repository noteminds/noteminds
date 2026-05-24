# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for NoteMinds.

Build a onedir bundle (faster startup, smaller download than --onefile after
zstd compression at NSIS-wrap time):

    .venv\\Scripts\\pyinstaller.exe noteminds.spec --noconfirm --clean

Output: dist\\NoteMinds\\NoteMinds.exe (+ supporting DLLs/data).

Design notes:
- Entry point is launcher.py (tiny dual-mode wrapper). When invoked
  normally the .exe opens a pywebview desktop window; when re-invoked
  with --server it runs the NiceGUI server (app.py) via runpy. This
  sidesteps NiceGUI's native=True multiprocessing.spawn crash on
  Windows (transformers' lazy imports can't survive spawn).
- All user-mutable state lives in %USERPROFILE%\\.noteminds (see config.py).
  The bundle is read-only at runtime.
- GGUF model weights are NOT bundled. Phi-3.5-mini Q4_K_M is ~2.3 GB and
  ships via a first-run downloader. The bundle assumes the user has
  dropped the GGUF into ~/.noteminds/models, or will be prompted on
  first launch.
- CUDA wheels for llama-cpp-python / torch bundle their own DLLs; we just
  ride on collect_all to grab them.
"""
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

# ── WMI hang workaround (build-time) ────────────────────────────────────────
# Same bug as launcher.py / app.py: Python 3.12's platform.win32_ver() uses
# WMI under the hood, and on systems with a slow/broken WMI service it hangs
# forever. PyInstaller's analysis phase imports pywebview's winforms backend
# via collect_all("webview") below, which calls platform.machine() at module
# import time — turning a 25-minute build into an infinite wait.
# Pre-populate platform._uname_cache here so the import chain skips WMI.
if os.name == "nt":
    import platform as _pl, struct as _st
    if getattr(_pl, "_uname_cache", None) is None:
        _pl._uname_cache = _pl.uname_result(
            system="Windows",
            node=os.environ.get("COMPUTERNAME", ""),
            release="10", version="10.0",
            machine=("AMD64" if _st.calcsize("P") * 8 == 64 else "x86"),
        )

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
# Only call collect_all on packages with real surprises (native DLLs,
# dynamic plugin loading, runtime data files). For everything else,
# PyInstaller's standard import analysis is enough and pulls in only
# what's reachable from app.py.
for pkg in (
    "llama_cpp",         # bundles llama.dll + ggml-cuda*.dll
    "chromadb",          # rust bindings + adapters discovered via importlib
    "sentence_transformers",
    "huggingface_hub",   # CLI submodules discovered via dynamic dispatch
    "nicegui",           # static assets bundled as package data
    "soundfile",         # libsndfile DLL
    "imageio_ffmpeg",    # ffmpeg.exe shipped as package data
    "webview",           # pywebview — backend autodetect needs all submodules
    "clr_loader",        # .NET CLR shim used by pythonnet → pywebview
    "pythonnet",         # pywebview's Windows EdgeChromium backend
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
    # app.py is the server entry point but it's invoked via runpy from
    # launcher.py (--server mode), so static analysis can't follow the
    # import chain. Listing it explicitly pulls app.py + everything it
    # imports into the bundle.
    "app",
    "ui_pkg",
    "ui_pkg.state",
    "ui_pkg.splash",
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
    [str(ROOT / "launcher.py")],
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
        # ~400 MB CUDA DLLs we never load (we use llama.cpp, not bnb).
        "bitsandbytes",
        # Alternative ML backends transformers can use — we run torch only.
        "tensorflow", "tensorflow_text", "tf_keras", "keras",
        "jax", "jaxlib", "flax",
        # Alternative UI library — we use NiceGUI.
        "gradio", "gradio_client",
        # Not imported by any first-party module. transformers/
        # sentence_transformers use them only in pipelines/utilities
        # we don't invoke.
        # NOTE: sympy CANNOT be excluded — torch.utils._sympy.functions
        # imports it eagerly. Crash on startup. Stays in.
        "pandas",
        # Tempting but risky — leaving in for the first trimmed build,
        # revisit only if other size targets fall short:
        #   spacy (~77M) + blis (~22M) — pulled by kokoro→misaki
        #   babel (~31M) — pulled transitively, unclear by what
        #   numba/llvmlite (~100M) — librosa/whisper audio path
        #   onnxruntime (~33M) — chromadb's optional default embedder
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
    # Windowed mode: no flashing cmd window when the user clicks the
    # desktop shortcut. The launcher captures stdout/stderr to
    # %USERPROFILE%\\.noteminds\\launcher.log so we still get tracebacks
    # for debugging. The server subprocess inherits the same redirect.
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # Multi-resolution .ico generated by tools/make_icon.py from
    # static/mnemo-mark.svg. Regenerate any time the brand mark changes.
    icon=str(ROOT / "static" / "icon.ico"),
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
