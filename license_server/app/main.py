"""NoteMinds license server — FastAPI app.

Day-1 scope: skeleton with /activate happy path against a SQLite licenses
table seeded manually. Lemon Squeezy webhook + signature verify lands Day 2
once the LS account is provisioned.
"""
from contextlib import asynccontextmanager

import json

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from . import db, tokens, webhooks


@asynccontextmanager
async def _lifespan(app: FastAPI):
    db.init()
    yield


app = FastAPI(title="NoteMinds License Server", version="0.1.0", lifespan=_lifespan)


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


class ActivateIn(BaseModel):
    license_key: str = Field(min_length=8, max_length=128)
    machine_id: str = Field(min_length=8, max_length=128)


class ActivateOut(BaseModel):
    status: str
    token: str
    expires_at: int


@app.post("/activate", response_model=ActivateOut)
def activate(payload: ActivateIn) -> ActivateOut:
    with db.connect() as conn:
        lic = conn.execute(
            "SELECT * FROM licenses WHERE license_key = ?", (payload.license_key,)
        ).fetchone()
        if lic is None:
            raise HTTPException(status_code=404, detail="unknown_license_key")
        if lic["status"] != "active":
            raise HTTPException(status_code=403, detail=f"license_{lic['status']}")

        existing = conn.execute(
            "SELECT machine_id FROM activations WHERE license_key = ?",
            (payload.license_key,),
        ).fetchall()
        machine_ids = {row["machine_id"] for row in existing}
        if payload.machine_id not in machine_ids and len(machine_ids) >= lic["max_activations"]:
            raise HTTPException(status_code=409, detail="activation_limit_reached")

        conn.execute(
            """
            INSERT INTO activations (license_key, machine_id)
            VALUES (?, ?)
            ON CONFLICT(license_key, machine_id)
            DO UPDATE SET last_seen_at = datetime('now')
            """,
            (payload.license_key, payload.machine_id),
        )

    tok = tokens.issue(payload.license_key, payload.machine_id)
    return ActivateOut(status="ok", token=tok["token"], expires_at=tok["expires_at"])


class RevalidateIn(BaseModel):
    token: str


@app.post("/revalidate", response_model=ActivateOut)
def revalidate(payload: RevalidateIn) -> ActivateOut:
    parsed = tokens.verify(payload.token)
    if parsed is None:
        raise HTTPException(status_code=401, detail="invalid_or_expired_token")
    # Re-check license status — could have been revoked since last token.
    with db.connect() as conn:
        lic = conn.execute(
            "SELECT status FROM licenses WHERE license_key = ?", (parsed["lic"],)
        ).fetchone()
        if lic is None or lic["status"] != "active":
            raise HTTPException(status_code=403, detail="license_revoked")
        conn.execute(
            "UPDATE activations SET last_seen_at = datetime('now') "
            "WHERE license_key = ? AND machine_id = ?",
            (parsed["lic"], parsed["mid"]),
        )
    tok = tokens.issue(parsed["lic"], parsed["mid"])
    return ActivateOut(status="ok", token=tok["token"], expires_at=tok["expires_at"])


@app.post("/webhook/lemon")
async def lemon_webhook(request: Request) -> dict:
    raw = await request.body()
    sig = request.headers.get("x-signature") or request.headers.get("X-Signature")
    if not webhooks.verify_signature(raw, sig):
        raise HTTPException(status_code=401, detail="bad_signature")

    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="invalid_json")

    # Idempotency: LS retries any 5xx for ~3 days and a captured
    # (body, sig) pair replays validly. Drop duplicate event_ids before
    # any side effect.
    meta = payload.get("meta") or {}
    event_id = meta.get("event_id")
    event_name = meta.get("event_name") or ""
    if event_id:
        with db.connect() as conn:
            seen = conn.execute(
                "SELECT 1 FROM webhook_events WHERE event_id = ?",
                (str(event_id),),
            ).fetchone()
            if seen:
                return {"status": "duplicate", "event_id": str(event_id)}
            conn.execute(
                "INSERT INTO webhook_events (event_id, event_name) "
                "VALUES (?, ?)",
                (str(event_id), str(event_name)),
            )

    info = webhooks.extract_license(payload)
    if info is None:
        # Not an event we act on (e.g. order_created) — ack so LS stops retrying.
        return {"status": "ignored"}

    with db.connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO licenses (license_key, email, lemon_order_id) "
            "VALUES (?, ?, ?)",
            (info["license_key"], info["email"], info["lemon_order_id"]),
        )
    return {"status": "ok", "license_key": info["license_key"]}
