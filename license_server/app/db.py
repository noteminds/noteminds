"""SQLite schema + connection helper.

Schema is small enough to live in code — no Alembic, no migrations table. If we
ever need a schema change before launch, do it by editing this file and
recreating the dev DB. After launch, add a real migration tool.
"""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(os.environ.get("NOTEMINDS_LICENSE_DB", "license.sqlite"))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS licenses (
    license_key       TEXT PRIMARY KEY,
    email             TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'active',  -- active | revoked | expired
    lemon_order_id    TEXT,
    max_activations   INTEGER NOT NULL DEFAULT 3,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS activations (
    license_key       TEXT NOT NULL REFERENCES licenses(license_key),
    machine_id        TEXT NOT NULL,
    first_seen_at     TEXT NOT NULL DEFAULT (datetime('now')),
    last_seen_at      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (license_key, machine_id)
);

-- Webhook idempotency: LS retries on any 5xx with exponential backoff for
-- ~3 days, and replay of a captured (raw_body, signature) pair is also
-- valid HMAC. Storing meta.event_id and skipping repeats means a single
-- license_key_created event can never create two rows or two activations.
CREATE TABLE IF NOT EXISTS webhook_events (
    event_id          TEXT PRIMARY KEY,
    event_name        TEXT NOT NULL,
    received_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def init() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(_SCHEMA)


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, isolation_level=None)  # autocommit
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
    finally:
        conn.close()
