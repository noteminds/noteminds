"""
WiFi Sync — exposes a local REST API so an Apple Shortcut on iPhone can
push all notes to NoteMinds over the local network in one tap.

Endpoints mounted on the NiceGUI FastAPI app:
  POST /api/import_note    { "title": str, "body": str, "source": str }
  POST /api/import_batch   { "notes": [{"title": str, "body": str}] }
  GET  /api/status         → { "ready": bool, "notes_queued": int, "notes_processed": int }

Usage in app.py:
  from wifi_sync import mount_api, get_local_ip, make_qr_image, sync_stats
  mount_api(demo.app, vector_store, model_generate_fn)
"""
import socket
import threading
import queue
from typing import Callable, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel


# ── Shared state ──────────────────────────────────────────────────────────────

class _SyncState:
    def __init__(self):
        self.ready = False
        self.queue: queue.Queue = queue.Queue()
        self.processed = 0
        self.errored = 0
        self._vector_store = None
        self._model_generate: Optional[Callable] = None
        self._lock = threading.Lock()

    def set_deps(self, vector_store, model_generate):
        self._vector_store = vector_store
        self._model_generate = model_generate
        self.ready = True
        # Start background worker
        t = threading.Thread(target=self._worker, daemon=True)
        t.start()

    def enqueue(self, title: str, body: str, source: str = "wifi"):
        raw = f"{title}\n\n{body}".strip() if body else title
        self.queue.put({"title": title, "body": body, "raw": raw, "source": source})

    def _worker(self):
        import note_pipeline
        while True:
            try:
                item = self.queue.get(timeout=1)
            except queue.Empty:
                continue
            try:
                note_pipeline.process_note(
                    item["raw"],
                    source=item["source"],
                    source_file="iphone_sync",
                    source_title=item.get("title", ""),
                    model_generate=self._model_generate,
                    vector_store=self._vector_store,
                )
                with self._lock:
                    self.processed += 1
            except Exception as e:
                print(f"WiFi sync worker error: {e}")
                with self._lock:
                    self.errored += 1
            finally:
                self.queue.task_done()


sync_stats = _SyncState()


# ── Request models ────────────────────────────────────────────────────────────

class NoteIn(BaseModel):
    title: str = ""
    body: str = ""
    source: str = "wifi"


class BatchIn(BaseModel):
    notes: list[NoteIn]


# ── Mount endpoints onto NiceGUI's FastAPI app ────────────────────────────────

def mount_api(app: FastAPI, vector_store, model_generate: Callable):
    """Call this after building the NiceGUI app, before ui.run()."""
    sync_stats.set_deps(vector_store, model_generate)

    @app.post("/api/import_note")
    async def import_note(note: NoteIn):
        if not note.title and not note.body:
            raise HTTPException(400, "title or body required")
        sync_stats.enqueue(note.title, note.body, note.source)
        return {"queued": True, "queue_size": sync_stats.queue.qsize()}

    @app.post("/api/import_batch")
    async def import_batch(batch: BatchIn):
        if not batch.notes:
            raise HTTPException(400, "notes list is empty")
        for note in batch.notes:
            if note.title or note.body:
                sync_stats.enqueue(note.title, note.body, note.source)
        return {
            "queued": len(batch.notes),
            "queue_size": sync_stats.queue.qsize(),
        }

    @app.get("/api/status")
    async def status():
        return JSONResponse({
            "ready": sync_stats.ready,
            "notes_queued": sync_stats.queue.qsize(),
            "notes_processed": sync_stats.processed,
            "notes_errored": sync_stats.errored,
        })


# ── Utilities ─────────────────────────────────────────────────────────────────

def get_local_ip() -> str:
    """Best-effort local LAN IP (not 127.0.0.1)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def make_qr_image(url: str):
    """Generate a QR code PIL image for the given URL."""
    try:
        import qrcode
        qr = qrcode.QRCode(box_size=6, border=2)
        qr.add_data(url)
        qr.make(fit=True)
        return qr.make_image(fill_color="black", back_color="white").convert("RGB")
    except ImportError:
        # qrcode not installed — return a placeholder
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (200, 200), "white")
        d = ImageDraw.Draw(img)
        d.text((10, 90), "pip install qrcode", fill="black")
        return img


def shortcut_instructions(ip: str, port: int = 7860) -> str:
    base = f"http://{ip}:{port}"
    return f"""**Apple Shortcut setup (one-time, ~2 min):**

1. On iPhone: open **Shortcuts** app → tap **+** (new shortcut)
2. Add action → search **"Find Notes"** → select it (finds all notes)
3. Add action → **"Repeat with Each"** (loops over notes)
4. Inside the loop, add **"Get Details of Notes"** → select **Name**
   Add another **"Get Details of Notes"** → select **Note Body**
5. Add action → **"Get Contents of URL"**
   - URL: `{base}/api/import_note`
   - Method: **POST**
   - Request Body: **JSON**
   - Add fields: `title` → **Name** (from step 4), `body` → **Note Body**
6. Tap **Done** → name it **"Send to NoteMinds"**
7. Run the shortcut — it sends all notes to NoteMinds on this machine

**Server URL:** `{base}`
**Batch endpoint:** `{base}/api/import_batch`
**Status:** `{base}/api/status`"""
