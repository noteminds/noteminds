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

Why the splash is rendered by the launcher, not by NiceGUI
----------------------------------------------------------
Cold start of app.py takes 15-30s on the first run (torch, transformers,
llama_cpp, chromadb, sentence_transformers, kokoro imports + model
warm-up). A NiceGUI-side splash can only appear AFTER the server binds
its port — meaning the user stares at nothing for half a minute and
assumes the app is broken. Instead we open a native window with a
self-contained HTML splash IMMEDIATELY, then navigate it to the real
URL once the server is ready.
"""
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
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
    # Force line-buffered stdout/stderr. The parent passes PYTHONUNBUFFERED=1
    # in env, but PyInstaller's frozen interpreter doesn't always honor it
    # consistently — and when stdout is redirected to a file (which it is,
    # via subprocess.Popen(stdout=log_f)), Python falls back to full
    # buffering. Without this, the "NoteMinds ready." marker stays in the
    # process's stdout buffer indefinitely and launcher._wait_for_server
    # times out after 5 minutes even though the app is fully running.
    try:
        sys.stdout.reconfigure(line_buffering=True)
        sys.stderr.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    import runpy
    runpy.run_module("app", run_name="__main__", alter_sys=True)
    sys.exit(0)


# ── Launcher mode ────────────────────────────────────────────────────────────

FROZEN = getattr(sys, "frozen", False)
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
DEV_APP_SCRIPT = HERE / "app.py"
HOST = "127.0.0.1"
# Port scan range. 7860 is NiceGUI's default but also collides with
# Gradio / A1111. We try the canonical port first, fall through to
# 7861-7870 if it's busy.
PORT_RANGE = range(7860, 7871)
# Generous: first-run install may need to fetch the GGUF (~2.3 GB) AND
# transformers' first SentenceTransformer load can be 60-90s on cold
# disk caches. 5 minutes covers a realistic worst case without leaving
# the user staring at a frozen splash forever on a real failure.
STARTUP_TIMEOUT_S = 300
LOG_PATH: Path | None = None       # launcher.log, set inside _setup_logging()
SERVER_LOG_PATH: Path | None = None  # server.log, set before _spawn_server()


# Redirect stdout/stderr to a log file when frozen (PyInstaller windowed
# build has no console; without this any traceback would vanish). In dev,
# logs go to the existing console — much faster iteration.
def _setup_logging() -> None:
    global LOG_PATH
    if not FROZEN:
        return
    log_dir = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".noteminds"
    log_dir.mkdir(parents=True, exist_ok=True)
    LOG_PATH = log_dir / "launcher.log"
    # Truncate on each launch so the file doesn't grow without bound.
    log_f = open(LOG_PATH, "w", encoding="utf-8", buffering=1)
    sys.stdout = log_f
    sys.stderr = log_f
    print(f"=== launcher start {time.strftime('%Y-%m-%d %H:%M:%S')} ===")


_setup_logging()


# ── platform.uname() WMI hang workaround ────────────────────────────────────
# Python 3.12 reimplemented platform.win32_ver() to use WMI under the hood.
# pywebview 6.x's winforms backend calls platform.machine() during import to
# pick the right Edge Chromium build folder, which transitively triggers the
# WMI call. On systems where the WMI service is slow or unresponsive (we hit
# this on the dev box, and it's not rare in the wild — corporate Group Policy,
# antivirus interference, recent Windows updates with broken winmgmt) the call
# hangs indefinitely and pywebview never finishes importing.
#
# Workaround: pre-populate platform._uname_cache before importing webview so
# platform.uname() and friends return immediately without ever touching WMI.
# Architecture is read from struct.calcsize (no syscall needed); the other
# fields are best-effort but unused by pywebview's code path.
def _prime_platform_cache() -> None:
    import platform, struct
    if getattr(platform, "_uname_cache", None) is not None:
        return  # already cached, nothing to do
    arch = "AMD64" if struct.calcsize("P") * 8 == 64 else "x86"
    release = os.environ.get("OS_RELEASE", "10")
    # Python 3.12 removed `processor` from uname_result.__new__; it's now
    # computed lazily. Construct with the 5 base fields only.
    platform._uname_cache = platform.uname_result(
        system="Windows",
        node=os.environ.get("COMPUTERNAME", ""),
        release=release,
        version=f"{release}.0",
        machine=arch,
    )


if os.name == "nt":
    _prime_platform_cache()

import webview  # noqa: E402 — after env var + log redirect + platform prime


# ── Error reporting ──────────────────────────────────────────────────────────

def _error_box(title: str, message: str) -> None:
    """Show a native Windows MessageBox so the user actually sees the failure.

    Without this, a frozen-mode crash is invisible — the launcher exits
    silently and the user has no idea where to look. We point them at
    both log files explicitly.
    """
    print(f"[error] {title}: {message}", file=sys.stderr)
    if os.name != "nt":
        return
    try:
        import ctypes
        full = message
        log_paths = [p for p in (SERVER_LOG_PATH, LOG_PATH) if p is not None]
        if log_paths:
            full += "\n\nLog files:\n" + "\n".join(f"  {p}" for p in log_paths)
        # MB_ICONERROR | MB_OK = 0x10 | 0x00. Topmost = 0x40000.
        ctypes.windll.user32.MessageBoxW(0, full, title, 0x10 | 0x40000)
    except Exception as e:
        print(f"[error] MessageBox failed: {e}", file=sys.stderr)


# ── Port discovery ───────────────────────────────────────────────────────────

def _find_free_port() -> int | None:
    """Return the first port in PORT_RANGE that no other process holds.

    Bind+close on 0.0.0.0 to check; the server will rebind on 127.0.0.1.
    """
    for port in PORT_RANGE:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
                s.bind((HOST, port))
                return port
        except OSError:
            continue
    return None


# ── Splash HTML ──────────────────────────────────────────────────────────────

def _splash_html() -> str:
    """Self-contained HTML for the pre-server splash window.

    No external assets, no JS dependencies. Brand mark inlined as SVG so
    there's nothing to fetch. JS updates progress via window.setProgress()
    called from the Python side after webview starts.
    """
    return """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>NoteMinds</title>
<style>
  html, body { margin: 0; padding: 0; height: 100%;
    background: #FDFCF6; color: #2A2A2A;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    overflow: hidden; }
  .wrap { height: 100%; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 18px;
    text-align: center; padding: 24px; box-sizing: border-box; }
  .logo { line-height: 0; }
  .title { font-size: 28px; font-weight: 600; margin-top: 4px; }
  .bar { width: 280px; height: 6px; border-radius: 3px;
    background: rgba(201, 100, 66, 0.15); overflow: hidden;
    margin-top: 6px; }
  .fill { height: 100%; width: 0%; background: #C96442;
    border-radius: 3px; transition: width 280ms ease-out; }
  .status { font-size: 13px; color: #6B6B6B;
    min-height: 1.4em; line-height: 1.4; max-width: 360px; }
  .tag { font-size: 11px; color: #8A8A8A;
    letter-spacing: 0.08em; text-transform: uppercase;
    margin-top: 22px; }
  .err { display: none; max-width: 400px; padding: 14px 16px;
    background: #FEF2F2; border: 1px solid #FECACA;
    border-radius: 10px; margin-top: 18px; text-align: left; }
  .err-title { color: #B91C1C; font-weight: 600;
    font-size: 14px; margin-bottom: 6px; }
  .err-msg { font-size: 12px; color: #6B6B6B; line-height: 1.5;
    font-family: ui-monospace, monospace; word-break: break-word; }
</style></head>
<body><div class="wrap">
  <div class="logo">
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"
         width="96" height="96" aria-label="NoteMinds">
      <rect width="64" height="64" rx="14" fill="#C96442"/>
      <path d="M 12 50 L 12 22 Q 12 14 20 14 Q 26 14 30 22 L 32 26
               L 34 22 Q 38 14 44 14 Q 52 14 52 22 L 52 50"
            fill="none" stroke="#FDFCF6" stroke-width="7"
            stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
  </div>
  <div class="title">NoteMinds</div>
  <div class="bar"><div class="fill" id="fill"></div></div>
  <div class="status" id="status">Starting&hellip;</div>
  <div class="tag">Your notes. Your GPU. Zero cloud.</div>
  <div class="err" id="errbox">
    <div class="err-title">Couldn&rsquo;t start NoteMinds.</div>
    <div class="err-msg" id="errmsg"></div>
  </div>
</div>
<script>
  window.setProgress = function(pct, label) {
    document.getElementById('fill').style.width = Math.max(0, Math.min(100, pct)) + '%';
    if (label) document.getElementById('status').textContent = label;
  };
  window.showError = function(msg) {
    document.getElementById('errmsg').textContent = msg;
    document.getElementById('errbox').style.display = 'block';
    document.getElementById('status').style.display = 'none';
  };
</script>
</body></html>"""


# ── Server lifecycle ─────────────────────────────────────────────────────────

def _open_server_log() -> tuple[Path, "object"]:
    """Open ~/.noteminds/server.log for fresh-on-each-launch tee of the
    NiceGUI server subprocess stdout+stderr. We always want this — in
    frozen mode it's the only diagnostic channel for app.py crashes, and
    in dev mode it's still cheaper than scrolling a noisy terminal."""
    log_dir = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".noteminds"
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "server.log"
    # Line-buffered so a hung server still shows the last successful line.
    f = open(path, "w", encoding="utf-8", buffering=1)
    return path, f


def _spawn_server(port: int) -> subprocess.Popen:
    """Start the NiceGUI server in its own process. In a frozen build
    that means re-executing ourselves with --server; in dev it means
    running app.py via the venv python.

    Subprocess group note: on Windows, terminating a Popen by default
    only kills the immediate child, leaving grandchildren (transformers
    worker threads / multiprocessing helpers / nicegui's uvicorn loop)
    alive. Spawn with CREATE_NEW_PROCESS_GROUP and we can taskkill /T
    the whole tree later in _terminate().
    """
    global SERVER_LOG_PATH
    SERVER_LOG_PATH, log_f = _open_server_log()

    env = os.environ.copy()
    env["NOTEMINDS_HOST"] = HOST            # belt-and-braces: pin to loopback
    env["NOTEMINDS_PORT"] = str(port)       # honored by app.py
    # Force unbuffered stdout in the child so tail-the-log diagnostics
    # are actually informative — Python defaults to block-buffering
    # stdout when it's not a TTY (which it isn't, when we redirect it
    # into a file).
    env.setdefault("PYTHONUNBUFFERED", "1")

    if FROZEN:
        cmd = [sys.executable, "--server"]
        cwd = str(Path(sys.executable).parent)
        # CREATE_NO_WINDOW (0x08000000) keeps a cmd flash from
        # appearing when the server spawns under a windowed-mode exe.
        # CREATE_NEW_PROCESS_GROUP (0x00000200) so we can taskkill /T the tree.
        creationflags = (0x08000000 | 0x00000200) if os.name == "nt" else 0
    else:
        cmd = [sys.executable, str(DEV_APP_SCRIPT)]
        cwd = str(HERE)
        creationflags = 0x00000200 if os.name == "nt" else 0

    return subprocess.Popen(
        cmd, env=env, cwd=cwd,
        creationflags=creationflags,
        stdout=log_f, stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
    )


def _terminate(proc: subprocess.Popen) -> None:
    """Terminate the server and ALL its descendants.

    Plain proc.terminate() only signals the immediate child on Windows,
    which leaks transformers / chromadb / nicegui worker processes that
    were started with multiprocessing. taskkill /T /F walks the parent
    tree and kills everything.
    """
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                check=False, capture_output=True, timeout=10,
            )
        except Exception as e:
            print(f"[launcher] taskkill failed: {e!r}", file=sys.stderr)
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def _wait_for_server(host: str, port: int, proc: subprocess.Popen,
                     timeout_s: float, progress_cb) -> str | None:
    """Wait until app.py finishes init_backend, signaling real readiness.

    The NiceGUI server binds its port almost immediately (~1s after spawn)
    BUT init_backend (Phi load, embedding model load, vector-store warm-up)
    is an `on_startup` callback that runs after the port is open — taking
    20-40s on cold caches. If we navigated the webview on port-bind, the
    user would land on an in-app placeholder splash and stare at it for
    the rest of init.

    Instead we tail server.log for the "NoteMinds ready." marker that
    init_backend prints last. By the time we see it, ui.run() is serving
    AND init is done, so the next page load shows the real UI directly.

    Returns None on success; a human-readable error string on failure
    (timeout / crash). Calls progress_cb(pct, label) so the splash bar
    advances. Labels mirror the most recent informative server-log line
    when one is available; otherwise we synthesize a "Loading…" status.
    """
    deadline = time.monotonic() + timeout_s
    start = time.monotonic()
    last_pct = -1
    log_pos = 0
    last_label = "Loading model and indexes…"

    READY_MARKER = "NoteMinds ready"
    # init_backend prints this on its except path so we can fail fast
    # instead of timing out after 5 minutes on a frozen splash.
    FAIL_MARKER = "INIT_FAILED:"
    # Skip lines that are pure progress-bar noise from tqdm/huggingface_hub.
    # They scroll fast and don't tell the user anything actionable.
    NOISE_PATTERNS = ("it/s]", "%|", "B/s]")

    while time.monotonic() < deadline:
        # If the child died, no point waiting any longer.
        rc = proc.poll()
        if rc is not None:
            return (f"The NoteMinds server process exited unexpectedly "
                    f"(code {rc}) during startup. See server.log for "
                    f"the traceback.")

        # Tail server.log for the readiness marker + a friendly status.
        if SERVER_LOG_PATH is not None and SERVER_LOG_PATH.exists():
            try:
                with open(SERVER_LOG_PATH, "r",
                          encoding="utf-8", errors="replace") as f:
                    f.seek(log_pos)
                    chunk = f.read()
                    log_pos += len(chunk)
                if FAIL_MARKER in chunk:
                    # Extract everything after the marker for the message.
                    idx = chunk.find(FAIL_MARKER) + len(FAIL_MARKER)
                    tail = chunk[idx:].splitlines()
                    detail = tail[0].strip() if tail else "unknown error"
                    return (f"NoteMinds couldn't finish starting: "
                            f"{detail}. See server.log for the full "
                            f"traceback.")
                if READY_MARKER in chunk:
                    progress_cb(98, "Almost ready…")
                    # Belt-and-braces: confirm the port is actually
                    # accepting connections before we hand the webview
                    # over to it. Should be instant since the server
                    # bound it 20+ seconds ago.
                    for _ in range(20):
                        try:
                            with socket.create_connection((host, port),
                                                          timeout=1):
                                return None
                        except OSError:
                            time.sleep(0.25)
                    return ("NoteMinds finished initialization but its "
                            "HTTP port never accepted connections. See "
                            "server.log for details.")
                # Pull the latest non-noise line as a status label so
                # the splash mirrors what's actually happening backend-side.
                for line in chunk.splitlines():
                    line = line.strip()
                    if not line or any(p in line for p in NOISE_PATTERNS):
                        continue
                    if len(line) > 70:
                        line = line[:67] + "…"
                    last_label = line
            except OSError:
                pass

        # Synthesize a smooth fake-progress bar so the visual never
        # freezes even when the server has nothing new to say.
        elapsed = time.monotonic() - start
        pct = min(90, int(elapsed / timeout_s * 100))
        if pct != last_pct:
            progress_cb(pct, last_label)
            last_pct = pct
        time.sleep(0.25)

    return (f"NoteMinds didn't finish starting within "
            f"{int(timeout_s)} seconds. This usually means a model "
            f"file is missing or a dependency failed to load. See "
            f"server.log for details.")


# ── Main ─────────────────────────────────────────────────────────────────────

def main() -> int:
    port = _find_free_port()
    if port is None:
        _error_box(
            "NoteMinds — port unavailable",
            "Ports 7860–7870 are all in use. Close other apps (Gradio, "
            "Stable Diffusion WebUI, JupyterLab) and try again.",
        )
        return 1
    url = f"http://{HOST}:{port}/"
    print(f"[launcher] using port {port}", file=sys.stderr)

    # Spawn server FIRST so it can warm up while the splash renders.
    # The splash will sit there showing progress regardless.
    server = _spawn_server(port)
    print(f"[launcher] server PID {server.pid}, target {url}", file=sys.stderr)

    # Two-window architecture (the VS Code / Discord / Slack pattern):
    #   - splash_window: small, fixed-size, branded "we're starting up" UI
    #   - main_window:   created hidden once the server is ready, shown
    #                    only after the real UI has finished painting
    # Each window is sized correctly from the moment it's created, so
    # there's no resize/hide/show race and zero visible flicker. The
    # splash stays on screen the entire warm-up; once the main window
    # is on screen with its UI painted, we destroy the splash — the user
    # never sees an empty taskbar gap between them.
    splash_window = webview.create_window(
        "NoteMinds",
        html=_splash_html(),
        width=520,
        height=420,
        resizable=False,
        confirm_close=False,
    )

    nav_result: dict[str, str | None] = {"error": None}

    def _bring_up_server() -> None:
        try:
            def progress(pct: int, label: str) -> None:
                # JS string escaping — labels are static so single quotes
                # are safe, but be defensive.
                safe = label.replace("'", "\\'")
                try:
                    splash_window.evaluate_js(
                        f"window.setProgress({pct}, '{safe}')"
                    )
                except Exception:
                    pass  # splash may already be closing

            progress(5, "Starting NoteMinds server…")
            err = _wait_for_server(HOST, port, server,
                                   STARTUP_TIMEOUT_S, progress)
            if err is not None:
                nav_result["error"] = err
                safe = err.replace("'", "\\'").replace("\n", " ")
                try:
                    splash_window.evaluate_js(f"window.showError('{safe}')")
                except Exception:
                    pass
                return

            print("[launcher] server up — opening main window (hidden).",
                  file=sys.stderr)
            # Create the main window already at full size, but hidden,
            # pointing at the live server URL. The `hidden=True` flag
            # means webview doesn't actually map the OS window until we
            # call .show() — so the user never sees a blank frame while
            # the page parses.
            main_window = webview.create_window(
                "NoteMinds",
                url=url,
                width=1280,
                height=800,
                min_size=(960, 640),
                resizable=True,
                confirm_close=False,
                hidden=True,
                # Let the OS center on the primary monitor — hardcoding
                # x/y assumed 1080p and pushed the window off-screen on
                # 1366×768 laptops (still common on cheap Win11 hardware).
            )

            def _on_main_loaded() -> None:
                # Once the real UI has painted, swap the windows in one
                # frame: show main, then destroy the splash. Doing it in
                # this order means the taskbar always has exactly one
                # NoteMinds entry — no empty-taskbar flicker.
                try:
                    main_window.show()
                except Exception as e:
                    print(f"[launcher] main_window.show failed: {e!r}",
                          file=sys.stderr)
                try:
                    splash_window.destroy()
                except Exception as e:
                    print(f"[launcher] splash destroy failed: {e!r}",
                          file=sys.stderr)
                # One-shot listener: drop it so in-app SPA navigation
                # inside NiceGUI doesn't re-trigger the swap logic.
                try:
                    main_window.events.loaded -= _on_main_loaded
                except Exception:
                    pass

            main_window.events.loaded += _on_main_loaded

        except Exception:
            nav_result["error"] = traceback.format_exc()
            print(nav_result["error"], file=sys.stderr)

    # pywebview fires this once the splash is on screen and JS is alive.
    splash_window.events.shown += lambda: threading.Thread(
        target=_bring_up_server, daemon=True
    ).start()

    try:
        webview.start()
    except Exception as e:
        # Most common cause on Windows is WebView2 Runtime missing.
        # Fall back to opening the URL in the default browser so the
        # user still gets the product.
        print(f"[launcher] webview.start failed: {e!r}", file=sys.stderr)
        traceback.print_exc()
        # Wait briefly for the server in case it's still warming up.
        sock_err = _wait_for_server(HOST, port, server, 60,
                                    lambda p, l: None)
        if sock_err is None:
            _error_box(
                "NoteMinds — opening in browser",
                "The desktop window couldn't start (this usually means "
                "the Microsoft Edge WebView2 Runtime is missing). "
                "Opening NoteMinds in your default browser instead.\n\n"
                "Install WebView2 from https://go.microsoft.com/fwlink/p/?LinkId=2124703 "
                "to get the native window back.",
            )
            try:
                os.startfile(url)  # noqa: SIM117 — Windows only
            except Exception:
                pass
            # Block until user kills the process via tray / task manager.
            try:
                server.wait()
            except KeyboardInterrupt:
                pass
        else:
            _error_box("NoteMinds — failed to start", sock_err)
        _terminate(server)
        return 2
    finally:
        print("[launcher] window closed — stopping server.",
              file=sys.stderr)
        _terminate(server)

    if nav_result["error"]:
        _error_box("NoteMinds — failed to start", nav_result["error"])
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        _error_box(
            "NoteMinds — unexpected error",
            "An unexpected error occurred during launch. The full "
            "traceback is in launcher.log.",
        )
        sys.exit(99)
