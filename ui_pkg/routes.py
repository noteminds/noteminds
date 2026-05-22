"""
FastAPI endpoints used by the browser-side JS bridge.

Import this module once at startup — the decorators register the routes on
`nicegui.app` as a side effect. No exported names are needed by callers.
"""
from fastapi import File, UploadFile
from nicegui import app as ng_app

import voice_manager
from ui_pkg.state import _graph_click_state, _voice_command_state


@ng_app.get("/_nm/graph/click")
def _graph_click_endpoint(id: str):
    _graph_click_state["last_id"] = id
    _graph_click_state["version"] += 1
    return {"ok": True, "id": id, "version": _graph_click_state["version"]}


@ng_app.post("/_nm/voice_command")
async def _voice_command_endpoint(audio: UploadFile = File(...)):
    """Receive a recorded audio blob from MediaRecorder, transcribe it with
    Whisper, and stash the result for the UI poller to pick up.

    Whisper expects ffmpeg on PATH. We explicitly convert the incoming webm
    to wav using imageio_ffmpeg so this works regardless of how Whisper's
    subprocess search resolves on Windows.
    """
    import subprocess
    import tempfile

    import imageio_ffmpeg

    try:
        in_tmp = tempfile.NamedTemporaryFile(
            suffix=".webm", delete=False, prefix="nm_in_"
        )
        in_tmp.write(await audio.read())
        in_tmp.close()
        out_path = in_tmp.name.replace(".webm", ".wav")
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        # 16 kHz mono PCM — Whisper's native input format
        subprocess.run(
            [ffmpeg, "-y", "-i", in_tmp.name, "-ac", "1", "-ar", "16000", out_path],
            check=True, capture_output=True,
        )
        text = voice_manager.transcribe(out_path)
    except subprocess.CalledProcessError as e:
        return {"ok": False, "error": f"ffmpeg failed: {e.stderr.decode()[:200]}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    _voice_command_state["transcript"] = text
    _voice_command_state["version"] += 1
    return {"ok": True, "transcript": text,
            "version": _voice_command_state["version"]}
