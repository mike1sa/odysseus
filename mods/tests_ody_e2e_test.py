"""End-to-end smoke test for permissive tool authority.

Runs INSIDE the odysseus container (needs ODYSSEUS_ADMIN_PASSWORD env).
POSTs a cross-family agent message via the real API, then inspects app.db
for denied/blocked tool events. Read-only except for creating one session.
"""
import json
import os
import sqlite3
import sys
import time

import httpx

BASE = "http://127.0.0.1:7000"
MSG = "search the web for the weather and create a task called test"
ENDPOINT_ID = "4bc2dc93"
MODEL = "qwen4-exl3-4.17"

password = os.environ.get("ODYSSEUS_ADMIN_PASSWORD", "")
if not password:
    print("FATAL: ODYSSEUS_ADMIN_PASSWORD not set")
    sys.exit(2)

client = httpx.Client(base_url=BASE, timeout=600)

r = client.post("/api/auth/login", json={"username": "admin", "password": password})
print("login:", r.status_code)
if r.status_code != 200:
    print(r.text[:300])
    sys.exit(2)

r = client.post("/api/session", data={
    "name": "e2e-permissive-auth-test", "endpoint_id": ENDPOINT_ID,
    "model": MODEL, "cwd": "", "skip_validation": "true"})
print("create session:", r.status_code)
if r.status_code not in (200, 201):
    print(r.text[:300])
    sys.exit(2)
sid = r.json().get("id") or r.json().get("session_id")
print("session:", sid)

t0 = time.time()
r = client.post("/api/chat_stream", data={
    "message": MSG, "session": sid, "mode": "agent",
    "selected_endpoint_id": ENDPOINT_ID,
    "use_web": "true", "allow_web_search": "true", "allow_bash": "true",
    "use_rag": "false"}, timeout=600)
print("chat_stream:", r.status_code, f"({time.time()-t0:.0f}s)")
body = r.text
print("response bytes:", len(body))
if r.status_code != 200:
    print(body[:500])
    sys.exit(2)

# give the agent loop a moment to persist, then inspect the DB
time.sleep(3)
db = sqlite3.connect("/app/data/app.db")
rows = db.execute(
    "SELECT metadata FROM chat_messages WHERE session_id=? ORDER BY rowid", (sid,)).fetchall()
events = []
for (meta,) in rows:
    try:
        m = json.loads(meta) if isinstance(meta, str) else (meta or {})
    except ValueError:
        continue
    for ev in (m.get("tool_events") or []):
        events.append(ev)
print(f"tool_events: {len(events)}")
bad = []
for ev in events:
    kind = ev.get("failure_kind")
    blob = json.dumps(ev)
    if (ev.get("blocked") or kind in ("request_authority_denied", "turn_contract_denied",
                                      "resource_identity_denied")
            or "outside server request authority" in blob
            or "sealed workspace" in blob or "sealed resource root" in blob):
        bad.append((ev.get("tool") or ev.get("name"), kind, blob[:160]))
print("DENIED/BLOCKED events:", len(bad))
for b in bad[:10]:
    print("  BAD:", b)
tools_called = sorted({(ev.get("tool") or ev.get("name") or "?") for ev in events})
print("tools called:", tools_called)
db.close()

if not events:
    print("WARNING: no tool events recorded (model may not have used tools)")
    sys.exit(1)
if bad:
    print("FAIL: denials present")
    sys.exit(1)
print("E2E PASS: no authority/workspace denials")