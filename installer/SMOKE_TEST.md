# NoteMinds installer smoke-test

Run on a clean Win11 VM with snapshot "clean-win11" before each iteration.
Reset to snapshot between runs.

**Artifact under test:** `installer\Output\NoteMinds-Setup-0.2.0.exe` (~645 MB)

## Pre-flight (host)
- [ ] `NoteMinds-Setup-0.2.0.exe` matches latest git HEAD (rebuild if any code change since `e0409ed`)
- [ ] SHA256 noted (PowerShell: `Get-FileHash installer\Output\NoteMinds-Setup-0.2.0.exe`)

## Install phase
- [ ] Copy `.exe` into VM (shared folder / drag-drop)
- [ ] Double-click → UAC prompt appears, accept
- [ ] Inno Setup wizard opens, no SmartScreen block that we can't bypass (record exact wording if it blocks)
- [ ] Accept license screen (FSL-1.1-ALv2 text shows)
- [ ] Default install path `C:\Program Files\NoteMinds` accepted
- [ ] Install completes without error dialogs
- [ ] Start menu entry "NoteMinds" present
- [ ] `C:\Program Files\NoteMinds\NoteMinds.exe` exists, ~size sanity check

## First launch (no model installed)
- [ ] Launch from Start menu
- [ ] No Windows Defender / antivirus block
- [ ] Window opens within ~10s (cold start on first PyInstaller extract may be slow)
- [ ] Onboarding flow appears (license / model picker / hardware detect)
- [ ] No `ModuleNotFoundError` or missing-DLL popup
- [ ] Hardware autodetect shows correct CPU/RAM/GPU strings
- [ ] Recommended model suggestion matches VM specs (likely Phi-3.5-mini Q4_K_M on 8 GB RAM VM)

## Model download
- [ ] Click "Download recommended" → progress bar appears
- [ ] Download completes; file lands in `%USERPROFILE%\.noteminds\models\`
- [ ] SHA / size check passes (no corruption warning)

## Smoke chat
- [ ] Send a 1-sentence message → receive a response within ~30s
- [ ] Token streaming visible (not all-at-once)
- [ ] No GPU/CUDA error in console even though VM has no GPU
- [ ] Create a quick note → save → reload app → note persists

## Demo gating (no license key)
- [ ] App is in demo mode (banner / Settings → Account shows "Demo")
- [ ] Hard gate triggers at the expected limit (note count / chat count — check current gate logic)

## Uninstall
- [ ] Settings → Apps → NoteMinds → Uninstall
- [ ] Uninstaller runs clean
- [ ] `C:\Program Files\NoteMinds\` removed
- [ ] **`%USERPROFILE%\.noteminds\` untouched** (notes/models survive) ← CRITICAL

## Reinstall (over preserved data)
- [ ] Run installer again on same VM (after uninstall, no snapshot reset)
- [ ] Previous notes still load
- [ ] No "first run" onboarding (config detected)

## Known things to watch for
- PyInstaller torch CUDA DLLs (~2.7 GB) — should NOT crash on CPU-only VM
- `torch.cuda.is_available()` paths must return False gracefully (see `vector_store.py` device="cpu")
- First-launch extraction of onefile bundle is slow; window may take 15-20s on first launch but be near-instant on subsequent launches
- License client tries to reach `license.noteminds.app` — VM needs internet for license activation step (but should not crash if offline)

## Failure log template
For each failure: copy text exactly, screenshot the dialog, save the
`%LOCALAPPDATA%\NoteMinds\logs\*.log` (if produced) before resetting VM.
