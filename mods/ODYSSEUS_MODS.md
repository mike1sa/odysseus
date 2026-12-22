# Odysseus — self-hosted modifications and operational changelog

Last consolidated: **2026-12-22**. Scope: everything this install changes relative to upstream
Odysseus. Written from the patch tree, compose file, and the audit/build reports in
`/home/game/intel/reports/`. No secret values are reproduced here (passwords, API keys, TOTP
seeds, app passwords are referred to by variable/file name only).

---

## 1. Fork, upstream, and deployment shape

| Item | Value |
|---|---|
| Upstream | `https://github.com/odysseus-dev/odysseus` (branch `dev`) |
| Personal fork | `https://github.com/mike1sa/odysseus` (branch `dev`, local clone `/home/game/intel/odysseus-fork`) |
| Deployment directory | `/home/game/odysseus` (`./data`, `./logs`, `./config`, `./scripts`) |
| Compose project | `odysseus`; canonical file `/home/game/intel/odysseus-patches/compose-work/docker-compose.yml` |
| Synced copy | `/home/game/odysseus/docker-compose.yml` (must stay byte-identical to the canonical file) |
| Public entry point | `http://100.117.143.55:7117` — Tailscale address only, Caddy `edge` |
| App container | `odysseus-odysseus-1`, published only on `127.0.0.1:7018` for debugging |
| Image | `ghcr.io/odysseus-dev/odysseus:latest`; app version seen in audits: **0.20.19** (image built 2026-12-20) |
| Patch authority | `/home/game/intel/odysseus-patches/apply.sh` |

Container stack (all on `odysseus_default` unless noted):

| Service | Role |
|---|---|
| `odysseus` | Main app (FastAPI + agent runtime), healthy |
| `edge` | Caddy 2-alpine; owns 7117, gates `/terminal*`, proxies the rest to `odysseus:7000` |
| `terminal` | ttyd 7681 + tmux, internal only (`expose`, never published) |
| `tutabridge` | Tuta mail bridge, internal only, no host ports |
| `tutabridge-plain` | socat plaintext front for the bridge, internal only |
| `searxng` | Pinned `2026.10.24-ef0ec03da`, loopback 8081 |
| `chromadb` | Pinned `1.5.9`, loopback 8100 |
| `ntfy` | Pinned `v2.32.0`, loopback 8091 |
| `xe-forward` | Host-side forwarder exposing the local xe-serve endpoint to the compose network (outside the Odysseus compose file) |

Exposure rules: only `100.117.143.55:7117` (edge) and host `sshd:22` (tailnet + Docker subnets)
are reachable from outside the host. ttyd 7681, Tuta ports 1025/1143, and the app's 7000 are
container-internal; the app's host publish is loopback-only.

---

## 2. Permissive tool authority (trusted-model mode)

**Problem.** With the local model, offered tools were intermittently denied with
`request_authority_denied` and "sealed workspace" errors: the lexical request-authority layer
re-derived tool grants from the user's phrasing, not from what the router had offered. Chat
turns that worked in one wording failed in another; scheduled tasks paused on `web_fetch`.

**Change.** A single env switch, `ODYSSEUS_TOOL_AUTHORITY=permissive`, read at call time:

| File | Behaviour |
|---|---|
| `src/agent_runtime/authority.py` | `_permissive_tool_authority()`; `RequestAuthority.permits()` returns true after user/server policy (`restricted`) denials; `create_request_authority()` grants every known native tool plus `ask_user`/`update_plan`; with no bound workspace it seals the persistent agent workspace (`ODYSSEUS_WORKSPACE_DEFAULT` wins) instead of nothing |
| `src/turn_contract.py` | `TurnContract.permits()` returns true in permissive mode, so offered tools are not re-vetoed |
| `src/agent_runtime/resource_binding.py` | `/workspace` alias resolves against the single sealed root when no named workspace exists (previously `ValueError`) |

**Defaults preserved.** Strict behaviour is unchanged when the variable is unset or set to
anything else. `restricted` policy denials still deny. Unknown tool names stay denied. The
patched files are re-based copies of the image's own files, not blind replacements.

Enablement has two layers, both needed:

- container `/app/.env`: appended by `apply.sh`;
- host `/home/game/odysseus/.env`: `ODYSSEUS_TOOL_AUTHORITY=permissive`;
- compose `odysseus.environment`: `ODYSSEUS_TOOL_AUTHORITY=${ODYSSEUS_TOOL_AUTHORITY:-permissive}`,
  so a `docker compose up` recreate injects it.

**Test.** `apply.sh` copies `tests_ody_auth_test.py` into the container and runs it. Expected
last lines: `ALL CHECKS PASSED`. The same test asserts strict mode still denies. Re-run manually:

```sh
docker cp /home/game/intel/odysseus-patches/tests_ody_auth_test.py \
  odysseus-odysseus-1:/tmp/ody_auth_test.py
docker exec odysseus-odysseus-1 python3 /tmp/ody_auth_test.py | tail -3
```

Scheduled-task auto-approval is additionally enabled in app settings
(`TOOL_APPROVAL_AUTO_APPROVE=True`) so the 5-minute validator cron never pauses on
`send_email`/`web_fetch`.

---

## 3. Deep research tuning

Goal: stop thin 2-round Cuba reports caused by broken search supply, a 2-round chat cap, a
2-finding stop gate, and a 10-finding synthesis window.

### Search supply

- `services/search/providers.py`: `SEARXNG_GENERAL_ENGINES=yandex,mwmbl` and
  `SEARXNG_FALLBACK_ENGINES=yandex,mwmbl` in compose. When the pinned set returns zero usable
  results, the app retries the known-working set **before** dropping the engine pin (the old
  fallback to "all engines" hit bing's generic country pages for every query).
- Cloaked `http:///go/v1/...` Brave redirects are dropped at parse time.
- `services/search/content.py`: per-host ≥1 s spacing + 2 retries honouring `Retry-After`
  (3/6 s, cap 12 s); honest `OdysseusResearchBot/1.0` UA for Wikimedia hosts while the browser
  UA stays for everyone else.
- Env knobs: `SEARXNG_GENERAL_ENGINES`, `SEARXNG_FALLBACK_ENGINES`,
  `WEB_FETCH_HOST_MIN_INTERVAL` (1.0), `WEB_FETCH_429_RETRIES` (2), `WEB_FETCH_BOT_UA`.

### Depth and stopping

| Knob | Value | Where |
|---|---|---|
| Rounds ceiling | 1–50 (API + UI) | `routes/research/research_routes.py`, `static/js/research/panel.js` |
| Auto rounds | 20, tunable `research_auto_rounds` | route reads setting live |
| Chat cap removed | no more `max_rounds=2, max_time=120` | `src/tools/research.py` |
| URLs per round | 3 → **5** | `src/deep_research.py` |
| Synthesis window | 10 → **40** findings | `src/deep_research.py` |
| Planned actions/round | 4/3 → **6/5** | `src/deep_research.py` |
| Fetch timeout | 10 s → **20 s** | `src/deep_research.py` |
| Extraction concurrency | **8** (clamped ≤12) | `data/settings.json` |
| Search results per query | **10** | `data/settings.json` |
| Soft / hard job time | **1700 s / 2400 s** | `research_max_time_seconds`, `research_run_timeout_seconds` |
| Browser fallback | **off** (`research_browser_fallback=false`), browser actions not planned | `src/deep_research.py` |

Stop gate (`src/deep_research.py`): a pre-stop evidence floor before the LLM is asked:

- `min_rounds = max(3, min(max_rounds, 6))`;
- `min_useful_findings = max(6, min(15, max_rounds * 2))`;
- at least `min_useful_findings + 4` analyzed sources, ≥2 primary/official, best source ≥60/100;
- deterministic saturation stop after 2 consecutive rounds adding ≤ floor findings;
- stop-verdict LLM call runs at most once per job and gets `report[:6000]`, not the full 40–50k
  report; a circuit breaker prevents the 70-second empty verdict from consuming every round.

Other fixes: dictionary results only for genuine short definition lookups; a page that "does not
answer the research goal" no longer counts as useful; primary-source wording is judged on
host/path/title only (score 78 → 70) so LinkedIn/Nintendo pages cannot satisfy the gate; report
category requires a matching question signal (the Cuba survey was misclassified `howto`, which
prepended a "Quick Guide" step list).

### Measured effect (same model/endpoint, real jobs)

| Job | Rounds | Queries | URLs | Findings | Official+primary | Duration | Report |
|---|---:|---:|---:|---:|---:|---:|---|
| old Cuba chat `rp-78eafc2b24bd` | 2 | 6 | 17 | 10 | 1 | 145 s | 25,874 ch, 46 cites, category `howto` |
| old panel `rp-31d1fdce9a35` | 7 | 13 | 21 | 10 | 2 | 244 s | 23,454 ch |
| new Auto/20 `rp-7e8da4f48360` | **12** | **38** | **124** | **75** | **24** | 1041 s | **50,617 ch, 111 cites** |
| new 8-round `rp-5cbf7ae067f0` | 8 | 23 | 95 | 62 | 6 | 718 s | 42,515 ch, 68 cites |
| new 4-round `rp-40a00f4fbf1a` | 4 | 16 | 83 | 41 | 10 | 392 s | 37,383 ch, 98 cites |

Pace is ~87 s/round, so the 1700 s soft cap is what lets an Auto/20 run reach 12–13 rounds and
finish; the 2400 s hard cap is the backstop. `apply.sh` runs `deep_research_depth.py` last, so
these values override the earlier 900/1800 settings written by `tune_settings.py`.

---

## 4. Terminal stack

### Sidecar and edge

- `terminal/Dockerfile`: `tsl0922/ttyd:latest` (Ubuntu 24.04) + tmux, openssh-client, vim-tiny,
  curl, iproute2; uid/gid 1000 matches host `game`; image `ody-terminal:local`.
- ttyd flags: `-W` (writable), `-b /terminal`, `-p 7681`, `-O` (reject foreign-origin WS),
  `-a` (accept `?arg=<startup command>`), `-m 4`, font 11.5, scrollback 10000, rice green theme.
- `edge/Caddyfile`: same-origin on `:8080`; `handle /terminal*` uses
  `forward_auth odysseus:7000 { uri /api/auth/users }` and proxies to `terminal:7681`; all other
  paths proxy to `odysseus:7000`. Anonymous `/terminal/` returns **401**.
- UFW needs one *route* rule, `tailscale0 → <compose bridge> port 8080/tcp`; the old INPUT rule
  matches the pre-DNAT port 7000, so without this rule 7117 times out from the tailnet even though
  the host is reachable.
- tmux session `ody`; browser reconnect reattaches; a container recreate kills tmux (home volume
  keeps history, known_hosts, `.tmux.conf`).
- `terminal/ody-start.sh`: ensures the session, types the `?arg=` command once (md5-deduped in
  `/tmp/.ody-start-last`), opens a new tmux window if a foreground program is already running,
  then attaches. No backend endpoint and no Docker socket needed.
- `terminal/entrypoint.sh`: builds writable `~/.ssh` from the read-only host mount, rewrites
  `ControlPath`, symlinks keys, adds `StrictHostKeyChecking accept-new`, writes `.tmux.conf`,
  installs the MOTD; `exec tini -- "$@"`.

### Native floating panel

`patched/terminalPane.js` (external, CSP-safe, no inline JS) replaces the early drawer:

- native `.modal` / `.modal-content` / `.modal-header` chrome, shared z-order, drag,
  edge-resize, minimize-to-dock, maximize/restore;
- icon-rail button between Tasks and Theme; `Ctrl+Shift+\``; mobile `>_ terminal` button;
- default `min(92vw,1700px) × 86vh`, `max-height:88vh`, min 360×240; measured 1325×774 at
  1440×900; maximized 100vw × 100vh minus 8px; mobile `innerWidth-12 × innerHeight-12`;
- xterm 11.5px, line-height 1.1; A−/A+ in 0.5px steps (8–20), persisted in localStorage;
  fit on open, iframe load, maximize, restore, font/theme change, resize and `ResizeObserver`;
- rice themes green (default `#05080a` / `#00ff9c`), amber (`#0b0903` / `#ffb000`), ice; `◉`
  cycles them and persists; 1px scanlines every 3px + vignette in the iframe, pointer-events off;
- geometry key `winsize-ody-term-modal-v2` so old small sizes do not return.

### `open_terminal` tool

- New `open_terminal` schema; `ui_control` gains `action=open_terminal` plus `host`, `command`,
  `title`. `tool_parsing.py` aliases `open_terminal` / `terminal` / `open_console` to `ui_control`.
- `ai_interaction.py` resolves aliases (`omarchy`, `omarchy3`, `host` → `omarchy-3`;
  `pop-os`, `popos` → `legion`; plus every `Host` in `/app/.ssh/config`), probes the host with
  non-interactive `ssh … true` (4 s connect / 6 s total), then emits a UI event with
  `ssh -t <host> <command>`.
- `chatStream.js` calls `window.odyTerminal.open({host, command, title})`.
- Example phrases: `open a terminal`, `use nixos`, `use omarchy`, `use legion`,
  `start a new workspace herdr on omarchy`, `open a terminal on nixos and run btop`.

---

## 5. SSH bridge from chat and terminal

Purpose: let the bwrap-confined agent `bash` tool and the terminal pane reach the host SSH fleet
without exposing keys writable or adding a network path.

| Piece | Detail |
|---|---|
| Host sshd | enabled 2026-12-21; `/etc/ssh/sshd_config.d/50-tailnet-bridge.conf`: `PasswordAuthentication no`, `KbdInteractiveAuthentication no`, `PermitRootLogin no`, `PubkeyAuthentication yes` |
| UFW | allow tcp/22 from `172.16.0.0/12` (Docker) and `in on tailscale0` (v4+v6); default-deny elsewhere |
| Host keys | `/home/game/.ssh` mounted **read-only** at `/app/.ssh-host` in both app and terminal containers |
| Authorized key | host's own public key appended to `~/.ssh/authorized_keys` (backup `authorized_keys.bak-20261221`) |
| Container config | `/app/.ssh/config` (rw data volume): fleet aliases `omarchy-3`→`game@100.117.143.55`, `nixos`→`jobs@100.93.186.19`, `legion`, `nanas`, `cf33`, `truenas`, `artix_zima`, `driva`; `StrictHostKeyChecking accept-new`; `IdentityFile /app/.ssh-host/id_ed25519` |
| bwrap extras | `chat_ssh_bridge.py` appends `/app/.ssh-host` and `/app/.ssh` to the sandbox's read-only binds in `src/agent_tools/subprocess_tools.py` |
| Wrapper | `/usr/local/bin/ssh` forces `-F /app/.ssh/config` unless `-F` was given explicitly (the system `/etc/ssh` config symlink fails the userns ownership check) |
| Control binary | `bin/sshm` (~11.5 MB static Go binary) copied to `/usr/local/bin/sshm`; same config, convenient for scripts |
| Terminal | own `~/.ssh` copy with rewritten ControlPath, keys symlinked, known_hosts copied; ssh as uid 1000 |

Usage in chat: `use bash: ssh nixos 'herdr session list'`, or the tool form
`ui_control action=open_terminal host=omarchy command=herdr`. `herdr` is host v0.9.1
(`herdr status|session list|attach|stop`, `herdr --remote nixos`). The bridge is non-interactive
from bash; interactive attach belongs in the terminal pane. Known limitation: host
`ControlMaster` sockets are intentionally not reused.

---

## 6. TutaBridge mail sidecar

| Item | Detail |
|---|---|
| Image | `ghcr.io/spartanz51/tutabridge:0.2.0-rc.5` (pinned; newest published is an rc) |
| Container | `odysseus-tutabridge-1`, `restart: unless-stopped`, `cap_drop: ALL`, `no-new-privileges` |
| Data | `odysseus_tutabridge-data:/data` — session, GPG key, SQLCipher cache, TLS cert |
| Listeners | IMAP 1143 / SMTP 1025, implicit TLS with a self-signed `SAN=localhost` cert |
| Front | `tutabridge-plain` (`alpine/socat`), plain IMAP/SMTP on the compose network, re-encrypts to `tutabridge:1143/1025` with `verify=0` |
| Host ports | none; no UFW change; reachable only on `odysseus_default` |
| Credentials | `/home/game/intel/secrets/tuta.env` (0600), Compose `env_file`; never consumed by the image itself |
| Bootstrap | `python3 /home/game/intel/scripts/tutabridge_bootstrap.py` — drives `init` over a pty, generates TOTP from the base32 seed, waits for health, saves the bridge password (0600), creates the Odysseus account, sends one self-addressed test, polls IMAP |

Why socat: Odysseus verifies mail TLS strictly, but the bridge cert is self-signed for
`localhost`. With `imap_starttls=false` / `smtp_security=none` Odysseus can use the plain front.
Use `tutabridge-plain:1143` / `:1025`, never `tutabridge:1143`.

Account: name **`Tuta`**, owner `admin`, enabled, **not default** (Gmail remains default). Chat
tools accept `account: "Tuta"`; calls without an account keep using Gmail.

**Status (2026-12-22):** installed and running, but `tutabridge-1` is **unhealthy by design**
until a saved session exists (`Waiting for a saved session; run tutabridge init`). The credential
file is populated (address, password slot, TOTP seed), but a login has not succeeded; the TOTP
step is the likely blocker. Do not retry repeatedly — Tuta rate-limits. Run the bootstrap once
with a fresh code, or establish `tuta-cli` once and copy its `session.json` into the bridge volume.

Risks: Tuta's moving minimum-client-version gate can break the pinned image
(`Tuta rejects this version` → pull/update); password or 2FA changes invalidate the session;
plaintext IMAP/SMTP credentials cross the private `odysseus_default` network; the `/data`
volume is equivalent to full mailbox access; the image is an RC.

---

## 7. Validator 8689 monitoring task

| Field | Value |
|---|---|
| Task id | `52501060-23bb-4e23-8044-88ff316d6c4e` |
| Name | Validator 8689 down-alert |
| Type / schedule | `llm`, cron `*/5 * * * *`, active, output to session, `email_results=1` |
| Primary API | `https://ethereum-beacon-api.publicnode.com/eth/v1/beacon/states/finalized/validators/8689` (2 retries) |
| Fallback 1 | same host `/states/head/validators/8689` (tested 200) |
| Fallback 2 | `https://www.beaconcha.in/api/v1/validator/8689` (currently 401 without a free API key) |
| Alert conditions | all sources failed; status ≠ `active_ongoing`; validator offline or missing attestations |
| Explicitly ignored | balance changes — no balance alerts |
| Recipients | user Gmail (`mikeseanmccaffrey@gmail.com`) + Leslie (`lesliedoak@gmail.com`) |
| Approval | auto-approve under permissive authority + `TOOL_APPROVAL_AUTO_APPROVE`; no pause on `send_email`/`web_fetch` |
| Subject | `ALERT: Validator 8689 issue` |

Healthy runs produce one short session line and no email. Evidence: 19:12 manual run and 19:15
cron run succeeded with no approval pause; a 19:13 test used the same SMTP path
(`POST /api/email/send` → `{"success":true,"queued":true}`), sent only to the user's own Gmail.
Last audit: 6/6 runs from 21:25–22:20 succeeded, run_count 62.

Retired sources: Ankr `rpc.ankr.com/eth_beacon` (404), drpc (404), several staking-provider
beacon hosts (DNS/TLS failures). publicnode-only redundancy is a single-provider risk; adding a
beaconcha.in key would give a second provider.

---

## 8. Model configuration

| Slot | Value |
|---|---|
| Endpoint id | `4bc2dc93` — "xe-serve (local Qwen4)" at `http://172.18.0.1:8000/v1` from the container (`127.0.0.1:8000` on the host) |
| Pinned model | `qwen4-abliterated-exl3-4.0` (262,144 ctx, 16k max output) |
| Odysseus slots | `default_*`, `research_*`, `task_*`, `utility_*` all endpoint `4bc2dc93` / the pinned model; empty slots are filled from `default` by `terminal_panel.py` |
| pi provider | `b70-qwen4`, base URL `http://127.0.0.1:8000/v1`, OpenAI-completions API, same model id |
| Engine | xe-serve v0.17.1 on Intel Arc Pro B70, EXL3 4.17 + Glimpse dflash-k7, int8 KV, 4 concurrent, ngram residency NVMe |

`/api/models` via the edge returns the pinned model and endpoint when called with an admin
cookie. Model API keys live in the app/DB and `models.json`; they are deliberately not listed.

---

## 9. Operations

### Apply patches after any recreate or image update

```sh
bash /home/game/intel/odysseus-patches/apply.sh
```

The script is idempotent: copies the three authority files, appends
`ODYSSEUS_TOOL_AUTHORITY=permissive` to `/app/.env` if missing, runs the deep-research tuning
scripts, patches the bwrap SSH extras, installs the `ssh` wrapper and `sshm`, copies
`terminalPane.js` and injects its `<script>` once, runs `terminal_panel.py`, rebuilds the terminal
image only if `ody-start` is missing, restarts the app, checks that anonymous `/terminal/` is
401/403, and runs the authority test. Backups inside the container use `.bak-apply`,
`.bak-depth`, `.bak-dr`, `.bak-terminal` suffixes; settings get `.bak-dr`, `.bak-depth`,
`.bak-terminal`.

### Compose operations (use the wrapper, never plain `docker compose` in `compose-work/`)

```sh
/home/game/intel/odysseus-patches/terminal/compose-up.sh ps
/home/game/intel/odysseus-patches/terminal/compose-up.sh up -d
/home/game/intel/odysseus-patches/terminal/compose-up.sh up -d --force-recreate odysseus
/home/game/intel/odysseus-patches/terminal/compose-up.sh build terminal
```

It expands to `docker compose -p odysseus --project-directory /home/game/odysseus
--env-file …/compose-work/.env -f …/compose-work/docker-compose.yml`. Running plain compose from
`compose-work/` would recreate the app with empty `./data` mounts. Keep the canonical compose file
and `/home/game/odysseus/docker-compose.yml` identical (`diff -q`); the same applies to `.env`.

### Health and smoke checks

```sh
curl -s -o /dev/null -w '%{http_code}\n' http://100.117.143.55:7117/login          # 200
curl -s -o /dev/null -w '%{http_code}\n' http://100.117.143.55:7117/terminal/      # 401 anon
docker ps --filter name=odysseus- --format '{{.Names}}\t{{.Status}}'
docker exec odysseus-odysseus-1 python3 /tmp/ody_auth_test.py | tail -3           # ALL CHECKS PASSED
docker exec -u ubuntu odysseus-terminal-1 ssh -o BatchMode=yes nixos hostname     # nixos
docker exec odysseus-odysseus-1 sh -c "python3 -m py_compile /app/src/deep_research.py"
```

`terminal/verify.sh` runs the full 7-check acceptance suite (login, models, email accounts,
`/terminal/` gate, WS upgrade, fleet SSH, listeners). The login step reads `ODYSSEUS_ADMIN_PASSWORD`
from `/home/game/odysseus/.env` (no cleartext password in the script).

### Backups and rollback

- Compose: `/home/game/odysseus/docker-compose.yml.bak-terminal-20261221`,
  `.bak-pre-sync-20261221`; `.env` has matching backups.
- UI: `/app/static/index.html.bak-terminal`; settings `/app/data/settings.json.bak-terminal`.
- DB: `/app/data/app.db-pre-valtask-20261221` plus WAL/SHM sidecars.
- Patched source: `/app/...bak-apply`, `.bak-depth`, `.bak-dr`; originals in
  `odysseus-patches/originals/`.
- Rollback authority: delete the env line and restore `patched/*.py` originals, then restart;
  or redeploy the image and do not run `apply.sh`.
- Rollback terminal: stop/remove `edge` and `terminal`, restore the app's compose ports line,
  remove the `ssh`/`sshm` wrapper and `terminalPane.js` tag; the old drawer version is described
  in `reports/terminal-pane-build.md`.
- Rollback Tuta: stop/remove both services, delete their compose blocks and volume.

### Known limitations / gotchas

1. **Patches are version-bound.** The three authority files are re-based on the running image.
   After an image update, `apply.sh` may copy stale files and crash the app
   (`ImportError: current_capability_scope`). Re-base `patched/*.py` on the new image before
   applying; DB backup first.
2. `apply.sh` restarts the app, so a run costs ~20–30 s of downtime; terminal and edge stay up.
3. A container recreate kills the tmux session (browser reconnect persistence only).
4. `open_terminal` startup commands are typed into the shared `ody` pane; if another command is
   running, the new one queues (deliberate: never kills user work).
5. Auto/20 research realistically lands at ~12–13 rounds under the 1700 s soft cap; 50 rounds is
   only for exhaustive jobs.
6. `tutabridge-1` stays unhealthy until a Tuta session exists; `tutabridge-plain` has no
   healthcheck.
7. Beaconcha.in fallback needs an API key; publicnode is currently the only working provider.
8. `verify.sh` contains a credential (see above). `terminal-pane-build.md` also records test
   login details; sanitize before publishing this tree.
9. The app has no Docker socket; host operations from the agent must go over SSH.
10. Sandbox caveat: the build sandbox sees `/home/game/intel` but not `/home/game/odysseus` and
    has no Docker socket. Compose/DB facts above come from the reports and the canonical files;
    the copy of this document at `/home/game/odysseus/ODYSSEUS_MODS.md` must be placed from the
    host if that path is not writable in the sandbox.

---

## 10. File inventory and quick reference

| Component | Files | Verify |
|---|---|---|
| Patch driver | `intel/odysseus-patches/apply.sh` | `bash -n apply.sh`; run and check final `APPLY DONE` |
| Authority | `patched/authority.py`, `patched/turn_contract.py`, `patched/resource_binding.py`, `authority.patch`, `turn_contract.patch`, `resource_binding.patch` | `tests_ody_auth_test.py` → `ALL CHECKS PASSED` |
| Research depth | `deep_research_depth.py`, `deep_research_tuning.py`, `fetch_politeness.py`, `wikimedia_ua.py`, `general_engines.py`, `fix_autorounds.py`, `tune_settings.py` | `docker exec … python3 /tmp/drd.py`; inspect `settings.json` keys |
| Terminal image | `terminal/Dockerfile`, `entrypoint.sh`, `ody-start.sh`, `motd.sh`, `Caddyfile`, `compose-up.sh` | `docker exec odysseus-terminal-1 test -x /usr/local/bin/ody-start`; `compose-up.sh ps` |
| Terminal UI | `patched/terminalPane.js` | `grep -c terminalPane.js /app/static/index.html` = 1; browser check scripts |
| Terminal tool | `terminal_panel.py` (patches `tool_schemas.py`, `tool_parsing.py`, `tool_index.py`, `ai_interaction.py`, `chatStream.js`, settings) | `python3 -m py_compile` on those files; ask `open_terminal` |
| SSH bridge | `chat_ssh_bridge.py`, `bin/sshm`, host `50-tailnet-bridge.conf`, UFW rules, `/app/.ssh/config` | `ssh nixos hostname`, `sshm nixos hostname` |
| Tuta | compose services, `scripts/tutabridge_bootstrap.py`, `secrets/tuta.env` | `docker port odysseus-tutabridge-1` empty; account test in Settings→Email |
| Validator | DB task + `scripts/val_task_update.json`; report | Task runs every 5 min, last 6 all success |
| Compose | `compose-work/docker-compose.yml`, `compose-work/.env`, synced copies | `diff -q` canonical vs `/home/game/odysseus/…` |
| Docs | `reports/terminal-bridge.md`, `terminal-pane-build.md`, `native-terminal-panel.md`, `deep-research-audit.md`, `deep-research-quality-fix.md`, `deep-research-fix-audit.md`, `validator-alerts-audit.md`, `tutabridge-install.md`, `stack-audit-20261221.md` | cross-check claims against live container |

Always run `apply.sh` after a recreate, keep the two compose copies identical, and back up
`app.db` before touching authority files on a new image.
