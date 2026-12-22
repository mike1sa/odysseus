"""E2E turn 2: exercise web tools and bash (sealed-workspace class) in fresh sessions."""
import json, os, sqlite3, sys, time
import httpx

BASE = "http://127.0.0.1:7000"
password = os.environ.get("ODYSSEUS_ADMIN_PASSWORD", "")
client = httpx.Client(base_url=BASE, timeout=600)
r = client.post("/api/auth/login", json={"username": "admin", "password": password})
assert r.status_code == 200, f"login {r.status_code}"

def turn(msg_text, tag):
    r = client.post("/api/session", data={"name": f"e2e-{tag}", "endpoint_id": "4bc2dc93",
                                          "model": "qwen4-exl3-4.17", "cwd": "",
                                          "skip_validation": "true"})
    assert r.status_code == 200, f"session {r.status_code}: {r.text[:200]}"
    sid = r.json().get("id") or r.json().get("session_id")
    t0 = time.time()
    r = client.post("/api/chat_stream", data={
        "message": msg_text, "session": sid, "mode": "agent",
        "selected_endpoint_id": "4bc2dc93", "use_web": "true",
        "allow_web_search": "true", "allow_bash": "true", "use_rag": "false"}, timeout=600)
    print(f"[{tag}] chat_stream {r.status_code} ({time.time()-t0:.0f}s)")
    if r.status_code != 200:
        print(r.text[:300]); return sid, None
    time.sleep(3)
    db = sqlite3.connect("/app/data/app.db")
    rows = db.execute("SELECT metadata FROM chat_messages WHERE session_id=? ORDER BY rowid", (sid,)).fetchall()
    db.close()
    events = []
    for (meta,) in rows:
        try:
            m = json.loads(meta) if isinstance(meta, str) else (meta or {})
        except ValueError:
            continue
        events.extend(m.get("tool_events") or [])
    bad = 0
    for ev in events:
        blob = json.dumps(ev)
        denied = (ev.get("blocked") or ev.get("failure_kind") in
                  ("request_authority_denied", "turn_contract_denied", "resource_identity_denied")
                  or "outside server request authority" in blob
                  or "sealed workspace" in blob or "sealed resource root" in blob)
        bad += denied
        print(f"  [{'DENIED' if denied else 'ok'}] {ev.get('tool')} exit={ev.get('exit_code')} "
              f"kind={ev.get('failure_kind')} desc={str(ev.get('desc'))[:80]}")
    print(f"[{tag}] events={len(events)} denied={bad} session={sid}")
    return sid, bad

_, b1 = turn("What is the weather in Berlin today? Search the web and tell me.", "web")
_, b2 = turn("Use the bash tool to run exactly: echo hello-from-e2e && pwd. Report the output.", "bash")
total_bad = (b1 or 0) + (b2 or 0)
print("RESULT:", "FAIL" if total_bad else "PASS no denials")
sys.exit(1 if total_bad else 0)