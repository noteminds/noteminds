# NoteMinds installer

Two-stage build: PyInstaller produces the runtime bundle, then Inno Setup
wraps it into a single `NoteMinds-Setup-<version>.exe`.

## One-time setup

1. **PyInstaller** (installed into the project venv):
   ```powershell
   .venv\Scripts\python.exe -m pip install pyinstaller
   ```
2. **Inno Setup 6**: download from <https://jrsoftware.org/isinfo.php>.
   The installer defaults to per-user install at
   `%LOCALAPPDATA%\Programs\Inno Setup 6\` (i.e.
   `C:\Users\<you>\AppData\Local\Programs\Inno Setup 6\`). The build
   command below uses that path; switch to
   `C:\Program Files (x86)\Inno Setup 6\ISCC.exe` if you picked the
   system-wide option.

## Build

From the repo root:

```powershell
# 1. Bundle the app (~2.6 GB onedir output)
.venv\Scripts\pyinstaller.exe noteminds.spec --noconfirm --clean

# 2. Wrap into a single self-extracting installer (~645 MB after LZMA2)
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer\noteminds.iss
```

Output: `installer\Output\NoteMinds-Setup-0.2.1.exe`.

## What the installer does

- Installs to `C:\Program Files\NoteMinds` (admin required).
- Creates Start Menu shortcut; desktop shortcut optional (unchecked by
  default).
- Registers a standard uninstaller in Add/Remove Programs.
- **Does NOT touch `%USERPROFILE%\.noteminds`** — user notes/chat/cards/
  models survive uninstall and reinstall.

## What the installer does NOT do (yet)

- Bundle the GGUF model weights. Phi-3.5-mini Q4_K_M (~2.3 GB) must be
  placed in `%USERPROFILE%\.noteminds\models\` before first launch, or
  downloaded via the in-app first-run flow (Day 2).
- License activation. The app boots in unlicensed-trial mode; activation
  happens in-app via Settings → Account once the Lemon Squeezy
  integration lands (Day 4–5).
- Auto-update. Day 2 task.

## Known size considerations

The PyInstaller bundle is ~2.6 GB, dominated by `torch/lib/*.dll` (CUDA
runtime, cuDNN, cuBLAS — ~2.7 GB combined). We use torch only for the
MiniLM embedder, which runs CPU-only (`device="cpu"` in
`vector_store.py`). Switching the venv to a CPU-only torch wheel
(`pip install torch --index-url https://download.pytorch.org/whl/cpu`)
would cut the bundle to ~2.5 GB and the installer to ~1.5 GB. Tracked
as a Day 2 follow-up — needs verification that no transitive code path
calls `.cuda()` or expects a CUDA device.
