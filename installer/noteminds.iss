; NoteMinds installer — Inno Setup 6 script.
;
; Build prerequisites:
;   1. .venv\Scripts\pyinstaller.exe noteminds.spec --noconfirm --clean
;      (produces dist\NoteMinds\)
;   2. Inno Setup 6 installed: https://jrsoftware.org/isinfo.php
;      Default install path: C:\Program Files (x86)\Inno Setup 6\
;
; Build the installer:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\noteminds.iss
;
; Output: installer\Output\NoteMinds-Setup-<version>.exe (single self-extracting
; LZMA2 archive, ~645 MB from ~2.6 GB bundle, ~25% ratio).
;
; The installer does NOT bundle the GGUF model weights (~2.3 GB). Users either:
;   - place Phi-3.5-mini-instruct-Q4_K_M.gguf in %USERPROFILE%\.noteminds\models
;     manually before first launch, or
;   - wait for the first-run downloader (Day 2 deliverable).

#define MyAppName "NoteMinds"
#define MyAppVersion "0.2.1"
#define MyAppPublisher "NoteMinds"
#define MyAppURL "https://noteminds.app"
#define MyAppExeName "NoteMinds.exe"

[Setup]
AppId={{C1B6E1F4-7E20-4B7F-9E1C-1F2E9A3B0D11}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=Output
OutputBaseFilename=NoteMinds-Setup-{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Icon shown in Programs & Features, the setup wizard title bar, and
; the generated uninstaller. Same .ico embedded into the exe by PyInstaller.
SetupIconFile=..\static\icon.ico
; User data lives in %USERPROFILE%\.noteminds — see config.DATA_DIR.
; The installer never touches it, so uninstall preserves notes/chat/cards.
UninstallDisplayName={#MyAppName} {#MyAppVersion}
UninstallDisplayIcon={app}\{#MyAppExeName}
; Per-user install (no admin prompt) by default. Switch to "lowest" only
; if we ever ship a non-CUDA build that's safe to run from %APPDATA%.
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
; PyInstaller onedir output. Recursive copy of the entire bundle.
Source: "..\dist\NoteMinds\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
// Future hook: prompt for license key during install. For now the app
// runs in unlicensed-trial mode; license activation happens in-app via
// Settings → Account.
