"""NoteMinds desktop launcher.

Spawns the NiceGUI HTTP server (`app.py`) as a subprocess, waits for it
to bind port 7860, then opens a pywebview desktop window pointed at it.
On window close, terminates the server subprocess cleanly.

Why this exists
---------------
NiceGUI's built-in `native=True` mode uses Python's multiprocessing.spawn
to host the pywebview window in a child process. On Windows the child
re-imports our entire `app.py`, which pulls in `sentence_transformers ->
transformers` — and transformers' lazy-import system doesn't survive
Windows spawn semantics. The child crashes during import, no window
ever appears.

The launcher / server split sidesteps this: the parent process imports
pywebview only (tiny, no heavy ML deps), and `app.py` runs in its own
clean subprocess that nothing else re-imports. It's also the canonical
pattern most Python desktop apps using pywebview + Flask/FastAPI follow.

Usage
-----
Dev:     python launcher.py
Frozen:  NoteMinds.exe   (PyInstaller bundles this script as the
                          entry point; it spawns app.py via sys.executable)
"""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

# Suppress WebView2's anonymous diagnostic uploads before pywebview spawns
# the webview. Same env var is set in app.py too so the toggle is honest
# regardless of how the user starts NoteMinds (launcher or direct).
os.environ.setdefault(
    "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS",
    "--disable-features=msEdgeTelemetry "
    "--disable-domain-reliability "
    "--no-pings",
)

import webview  # noqa: E402 — must come after env var

HERE = Path(__file__).parent
APP_SCRIPT = HERE / "app.py"
HOST = "127.0.0.1"
PORT = 7860
URL = f"http://{HOST}:{PORT}/"
# Generous timeout: the first run after install may need to download
# the GGUF (~2.3 GB) before the server can even start responding.
STARTUP_TIMEOUT_S = 180


def _wait_for_port(host: str, port: int, timeout_s: float) -> bool:
    """Poll TCP connect until the server accepts, or timeout."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def _spawn_server() -> subprocess.Popen:
    """Start app.py in its own process. stdout/stderr inherit so the
    server's startup logs surface in the parent's console — useful in
    dev and for the "log file" output the PyInstaller-built exe writes."""
    env = os.environ.copy()
    env["NOTEMINDS_HOST"] = HOST  # belt-and-braces: pin to loopback
    return subprocess.Popen(
        [sys.executable, str(APP_SCRIPT)],
        env=env,
        cwd=str(HERE),
    )


def _terminate(proc: subprocess.Popen) -> None:
    """Best-effort graceful shutdown of the server subprocess."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def main() -> int:
    server = _spawn_server()
    print(f"[launcher] server PID {server.pid}, waiting for {URL}",
          file=sys.stderr)

    try:
        if not _wait_for_port(HOST, PORT, STARTUP_TIMEOUT_S):
            print(
                f"[launcher] server did not bind {HOST}:{PORT} within "
                f"{STARTUP_TIMEOUT_S}s. Aborting.",
                file=sys.stderr,
            )
            return 1

        print("[launcher] server up — opening desktop window.",
              file=sys.stderr)
        webview.create_window(
            "NoteMinds — Local AI Notes",
            URL,
            width=1280,
            height=800,
            min_size=(960, 640),
            confirm_close=False,
        )
        # webview.start() blocks until the user closes the window. On
        # Windows it uses Edge WebView2 (Chromium); on macOS WKWebView;
        # on Linux WebKit2GTK. We don't pass gui="edgechromium" or any
        # backend hint because pywebview's autodetect is reliable.
        webview.start()
    finally:
        print("[launcher] window closed — stopping server.",
              file=sys.stderr)
        _terminate(server)

    return 0


if __name__ == "__main__":
    sys.exit(main())
