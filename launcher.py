"""NoteMinds desktop launcher (single-exe dual-mode).

When invoked normally, opens a pywebview window pointing at the NiceGUI
server running in a child process. When invoked with `--server`, IS the
NiceGUI server (i.e. runs `app.py`). PyInstaller bundles this script as
the entry point; the same .exe plays both roles depending on argv.

Why the split-process design
----------------------------
NiceGUI's built-in `native=True` mode hosts pywebview via
multiprocessing.spawn. On Windows the spawned child re-imports our
transformers stack and crashes — transformers' lazy-import system
doesn't survive Windows spawn semantics. Running the server in its own
clean subprocess sidesteps the problem entirely.

Why a single .exe instead of two
--------------------------------
Smaller install footprint (one bundle, not two), and `sys.executable`
inside the bundled exe correctly points at the launcher binary — so the
server subprocess command line is just `[sys.executable, "--server"]`
with no path-hunting needed.
"""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

# Suppress Edge WebView2's anonymous diagnostic uploads. Must be set
# before pywebview launches the webview process; also mirrored in app.py
# so the toggle is honest regardless of how the server is invoked.
os.environ.setdefault(
    "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS",
    "--disable-features=msEdgeTelemetry "
    "--disable-domain-reliability "
    "--no-pings",
)

# ── Server mode branch ───────────────────────────────────────────────────────
# When the bundled .exe re-executes itself with --server, runpy hands
# control off to app.py and we never reach the webview code below.
if "--server" in sys.argv:
    sys.argv = [a for a in sys.argv if a != "--server"]
    import runpy
    runpy.run_module("app", run_name="__main__", alter_sys=True)
    sys.exit(0)


# ── Launcher mode ────────────────────────────────────────────────────────────

FROZEN = getattr(sys, "frozen", False)

# Redirect stdout/stderr to a log file when frozen (PyInstaller windowed
# build has no console; without this any traceback would vanish). In dev,
# logs go to the existing console — much faster iteration.
if FROZEN:
    _log_dir = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".noteminds"
    _log_dir.mkdir(parents=True, exist_ok=True)
    _log_path = _log_dir / "launcher.log"
    # Truncate on each launch so the file doesn't grow without bound.
    # Users running NoteMinds for weeks would otherwise accumulate.
    _log_f = open(_log_path, "w", encoding="utf-8", buffering=1)
    sys.stdout = _log_f
    sys.stderr = _log_f
    print(f"=== launcher start {time.strftime('%Y-%m-%d %H:%M:%S')} ===")

import webview  # noqa: E402 — after env var + (optional) log redirect

HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
DEV_APP_SCRIPT = HERE / "app.py"
HOST = "127.0.0.1"
PORT = 7860
URL = f"http://{HOST}:{PORT}/"
# Generous: a first-run install may need to fetch the GGUF (~2.3 GB)
# before the server can accept connections. The splash inside the
# webview will be visible long before this timeout matters.
STARTUP_TIMEOUT_S = 180


def _wait_for_port(host: str, port: int, timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def _spawn_server() -> subprocess.Popen:
    """Start the NiceGUI server in its own process. In a frozen build
    that means re-executing ourselves with --server; in dev it means
    running app.py via the venv python."""
    env = os.environ.copy()
    env["NOTEMINDS_HOST"] = HOST  # belt-and-braces: pin to loopback
    if FROZEN:
        cmd = [sys.executable, "--server"]
        cwd = str(Path(sys.executable).parent)
        # CREATE_NO_WINDOW (0x08000000) keeps a cmd flash from
        # appearing when the server spawns under a windowed-mode exe.
        creationflags = 0x08000000 if os.name == "nt" else 0
    else:
        cmd = [sys.executable, str(DEV_APP_SCRIPT)]
        cwd = str(HERE)
        creationflags = 0
    return subprocess.Popen(cmd, env=env, cwd=cwd,
                            creationflags=creationflags)


def _terminate(proc: subprocess.Popen) -> None:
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
        webview.start()
    finally:
        print("[launcher] window closed — stopping server.",
              file=sys.stderr)
        _terminate(server)

    return 0


if __name__ == "__main__":
    sys.exit(main())
