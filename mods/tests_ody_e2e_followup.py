"""Follow-up: directive cross-family turn in an existing session + event audit."""
import json, os, sqlite3, sys, time
import httpx

BASE = "http://127.0.0.1:7000"
SID = sys.argv[1]
MSG = ("Do not ask any questions and do not use ask_user. Execute now, in this order: "
       "1) call web_search with query 'weather Berlin today'; "
       "2) call web_fetch on the first result URL; "
       "3) call manage_tasks to create a task titled 'test' with description 'e2e check'; "
       "4) call write_file to write /workspace/e2e_note.md with content 'hello from e2e'. "
       "Then summarize what you did.")

password = os.environ.get("ODYSSEUS_ADMIN_PASSWORD", "")
client = httpx.Client(base_url=BASE, timeout=600)
r = client.post("/api/auth/login", json={"username": "admin", "password": password})
if r.status_code != 200:
    print("login failed", r.status_code); sys.exit(2)

t0 = time.time()
r = client.post("/api/chat_stream", data={
    "message": MSG, "session": SID, "mode": "agent",
    "selected_endpoint_id": "4bc2dc93",
    "use_web": "true", "allow_web_search": "true", "allow_bash": "true",
    "use_rag": "false"}, timeout=600)
print("chat_stream:", r.status_code, f"({time.time()-t0:.0f}s) bytes={len(r.text)}")
if r.status_code != 200:
    print(r.text[:400]); sys.exit(2)

time.sleep(3)
db = sqlite3.connect("/app/data/app.db")
rows = db.execute("SELECT role, metadata FROM chat_messages WHERE session_id=? ORDER BY rowid", (SID,)).fetchall()
events = []
for role, meta in rows:
    try:
        m = json.loads(meta) if isinstance(meta, str) else (meta or {})
    except ValueError:
        continue
    events.extend(m.get("tool_events") or [])
print(f"total tool_events in session: {len(events)}")
bad = 0
for ev in events:
    blob = json.dumps(ev)
    denied = (ev.get("blocked") or ev.get("failure_kind") in
              ("request_authority_denied", "turn_contract_denied", "resource_identity_denied")
              or "outside server request authority" in blob
              or "sealed workspace" in blob or "sealed resource root" in blob)
    status = "DENIED" if denied else "ok"
    print(f"  {status} {ev.get('tool') or ev.get('name')} "
          f"kind={ev.get('failure_kind')} exit={ev.get('exit_code')}")
    bad += 1 if denied else 0
tools = sorted({ev.get("tool") or ev.get("name") or "?" for ev in events})
print("tools used:", tools)
db.close()
print("RESULT:", "FAIL denials present" if bad else "PASS no denials")
sys.exit(1 if bad else 0)