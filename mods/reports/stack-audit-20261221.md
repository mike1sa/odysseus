# Odysseus Stack Audit — 2026-12-21 22:30 (read-only)

Auditor: b70 reviewer. No files modified except this report (+ two helper scripts under intel/scripts/).
Note: the app container was recreated twice during the audit (~22:20, ~22:25) by the active build agent; all app-side checks were re-verified after the final restart.

## Verdict: PASS

## Findings (ranked by severity)

| # | Severity | Item | Evidence | Recommended fix |
|---|----------|------|----------|-----------------|
| 1 | LOW | tutabridge-1 unhealthy — no saved session; login attempt failed | `docker logs --tail 5 odysseus-tutabridge-1`: 5× "Waiting for a saved session; run tutabridge init" (22:01→22:21Z). Failed login 'Not authenticated' at 21:56 (per change log). `TUTA_TOTP_SECRET` present in tuta.env → 2FA/TOTP step is the likely blocker. Fallback: `/app/data/agent_workspace/tuta-cli` exists (.env, package.json, node_modules, `tuta` wrapper) but **no session.json** — viable, session not yet established. | Run `docker exec -it odysseus-tutabridge-1 tutabridge init`, supply TOTP code; or establish tuta-cli session once, then copy session.json into the bridge volume. |
| 2 | LOW | tutabridge-plain-1 has no healthcheck and empty logs | `docker ps`: Up 3h, no "(healthy)" tag; `docker logs --tail 3` empty. | Add a healthcheck or confirm quiet-by-design; cosmetic. |
| 3 | INFO | Stale WAL sidecar backup | `/app/data/app.db-shm-pre-valtask-20261221` (Dec 21 19:12) alongside live `app.db-wal` (22:20). Harmless. | Delete the stale `-pre-valtask` sidecars once the valtask change is proven stable. |
| 4 | INFO | Login API is cookie-based, no token field | POST /api/auth/login → `{"ok":true,"username":"admin"}`; subsequent calls need the session cookie (Bearer token returns `{"error":"Not authenticated"}`). | Document for automation scripts; not a defect. |
| 5 | INFO | searxng engine warnings | `SearxEngineTooManyRequests` (google cse), `SearxEngineCaptchaException` (duckduckgo) at 22:01. Routine; container healthy. | None; fallback chain covers it. |

## All good

- **Containers**: 9/9 up (odysseus healthy, searxng healthy, tutabridge-1 unhealthy-by-design until login). No exited/stopped containers; no leftover test containers; networks = defaults only (bedrock_default, bridge, host, none, odysseus_default, searxng-stack_default).
- **Health endpoints**: `/login` 200; `/` 302; edge `100.117.143.55:7117`: login 200 (`{"ok":true}`), `/api/models` 200 with cookie, `/terminal/` anon **401**, authed **200**.
- **bwrap SSH bridge**: ran `/home/game/intel/scripts/audit_bwrap_test.py` (`_owned_spec` + `containment._bwrap_prefix`, user odysseus) inside app container, **twice** (pre- and post-restart): rc 0 — `ssh nixos hostname`→nixos, `ssh omarchy-3 hostname`→omarchy, `sshm nixos hostname`→nixos. Wrapper `/usr/local/bin/ssh` forces `-F /app/.ssh/config`; sshm binary present (11.5 MB, +x).
- **Listeners**: no new 0.0.0.0 exposure beyond sshd:22. Expected: 100.117.143.55:7117 (edge), 127.0.0.1:{7018,8081,8091,8100,8080,8000,7810}, tailscale0 {8000,5252,53794,9292,8787}. ttyd (7681) and tutabridge (1025/1143) internal-only, reached via edge proxy.
- **UFW**: `/etc/ufw/user.rules` mtime 2026-12-21 11:50. Rules match intent: tcp/22 from tailscale0 + 172.16.0.0/12 (docker), tcp/7117 from tailscale0, forward tailscale0→docker bridge for 7000/8080, plus 8080 from 192.168.1.0/24 and pre-existing llamaswap entries. (`ufw status` not runnable as non-root; rules read from file.)
- **sshd key-only**: `/etc/ssh/sshd_config.d/50-tailnet-bridge.conf`: `PasswordAuthentication no`, `KbdInteractiveAuthentication no` (also in 99-archlinux.conf). (`sshd -T` unusable in audit sandbox: "no hostkeys available".)
- **Host ~/.ssh**: mounted **ro** into app + terminal containers (`docker inspect`: `/home/game/.ssh -> /app/.ssh-host ro=true`). Host perms: dir 700, `authorized_keys` 600, **`authorized_keys.bak-20261221` exists** (600).
- **Secrets**: `/home/game/intel/secrets/tuta.env` + `.bak` both 600; contains TUTA_EMAIL (@tuta.com), TUTA_PASSWORD, TUTA_TOTP_SECRET (values not echoed).
- **Persistence**: `apply.sh` (111 lines) covers authority patch, deep-research tuning, chat SSH bridge + subprocess_tools py_compile, ssh wrapper, sshm, terminalPane.js overlay + index.html injection, terminal_panel wiring, terminal image rebuild gate, restart, and anonymous-/terminal/ 401 smoke gate. `terminalPane.js` present in container (9224 B, referenced once in index.html). Live vs synced copies: `diff` → **COMPOSE_IDENTICAL**, **ENV_IDENTICAL**.
- **Validator cron**: task `52501060-23bb-4e23-8044-88ff316d6c4e` "Validator 8689 down-alert", cron `*/5 * * * *`, active, last_run 22:20:01, run_count 62. Last 6 task_runs (by started_at, 21:25→22:20) **all success**, errors empty. Session afef1794…: assistant replies after 19:15 all "Validator 8689 is healthy — active_ongoing… No alert email needed" → **no alert emails sent while healthy**. (One pre-existing failure note Dec 20 23:55 "Model request failed", since recovered.) notification_logs shows task notifications succeeding.
- **Model config**: settings.json `default_endpoint_id=4bc2dc93`, `default_model=qwen4-abliterated-exl3-4.0`; DB endpoint 4bc2dc93 = "xe-serve (local Qwen4)" @ `http://172.18.0.1:8000/v1`, `pinned_models=["qwen4-abliterated-exl3-4.0"]` — matches. `/api/models` via edge (admin cookie) returns that model, endpoint_id 4bc2dc93.
- **Data/disk**: `/home/game/odysseus/data` = 2.7–2.8 GB; app.db 15.7 MB WAL-mode with pre-valtask backup present.
- **Logs**: edge errors were transient 502s during app restarts; terminal serving `/terminal/` from edge IP; chromadb/ntfy/searxng quiet-normal.

Artifacts: this report; helper scripts `intel/scripts/audit_bwrap_test.py`, `audit_db*.py` (read-only DB queries via `file:…?mode=ro`).