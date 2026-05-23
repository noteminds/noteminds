# NoteMinds License Server

Tiny FastAPI service that issues and revalidates offline license tokens for
NoteMinds desktop clients. Backed by SQLite (file-based, no Postgres needed
for MVP scale).

## Local dev

```
cd license_server
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt httpx pytest
pytest tests/
NOTEMINDS_LICENSE_SECRET=dev-secret uvicorn app.main:app --reload --port 8001
```

## Endpoints

- `GET  /healthz` — liveness probe.
- `POST /activate` — `{license_key, machine_id}` → `{status, token, expires_at}`.
  Records the activation, enforces `max_activations`, returns an HMAC-signed
  token good for 30 days of offline use.
- `POST /revalidate` — `{token}` → fresh `{token, expires_at}`. Called by the
  app every 30 days while online.
- `POST /webhook/lemon` — Lemon Squeezy delivery endpoint. Verifies
  `X-Signature` (HMAC-SHA256 hex of raw body, signed with
  `LEMON_WEBHOOK_SECRET`). Acts on `license_key_created` events only and
  upserts the license into the DB. Other events (e.g. `order_created`) are
  acknowledged but ignored — LS license-key products fire
  `license_key_created` after `order_created` and that's the one that
  carries the actual key string.

### Configuring Lemon Squeezy

1. In LS dashboard → Settings → Webhooks → add endpoint
   `https://license.noteminds.app/webhook/lemon`.
2. Subscribe at minimum to `license_key_created`. (Subscribing to
   `order_created` too is safe — we ignore it.)
3. Copy the signing secret LS shows and put it in
   `/etc/noteminds/license.env` as `LEMON_WEBHOOK_SECRET=...`.
4. On the product, enable "License keys" so LS generates the key string.

## Day-1 scope (what's NOT here yet)

- Admin endpoints (revoke, list activations) — out of MVP scope.
- Rate limiting — handled at Caddy layer in prod.

## Deploy (Hetzner CX22, Caddy + systemd)

Reference notes for Day 2 — not yet executed.

```bash
# On the VPS:
adduser noteminds
git clone https://github.com/noteminds/noteminds.git /opt/noteminds
cd /opt/noteminds/license_server
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt

# /etc/systemd/system/noteminds-license.service
[Service]
User=noteminds
WorkingDirectory=/opt/noteminds/license_server
Environment=NOTEMINDS_LICENSE_DB=/var/lib/noteminds/license.sqlite
EnvironmentFile=/etc/noteminds/license.env   # NOTEMINDS_LICENSE_SECRET + LEMON_WEBHOOK_SECRET
ExecStart=/opt/noteminds/license_server/.venv/bin/uvicorn app.main:app \
    --host 127.0.0.1 --port 8001
Restart=on-failure

# /etc/caddy/Caddyfile
license.noteminds.app {
    reverse_proxy 127.0.0.1:8001
}
```

## Secret rotation

`NOTEMINDS_LICENSE_SECRET` signs all offline tokens. Rotating it invalidates
every cached client token at once — every user will see a "license check
required" prompt on next launch. Do not rotate casually.
