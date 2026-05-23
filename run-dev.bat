@echo off
REM Dev-mode shortcut: launches NoteMinds via launcher.py (native window
REM + splash + eager Phi load). Use this for testing changes that aren't
REM in the installed build yet. Double-click or pin to taskbar.
cd /d "%~dp0"
".\.venv\Scripts\python.exe" launcher.py
pause
