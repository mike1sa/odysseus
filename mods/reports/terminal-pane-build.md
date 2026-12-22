# Live terminal pane in Odysseus — build report

Date: 2026-12-21 · Status: **DONE, all 7 acceptance checks pass**
Plan: `reports/terminal-pane-plan.md` (option b′: ttyd sidecar + same-origin Caddy edge)

---

## 0. Verdict

A real interactive PTY now lives behind `http://100.117.143.55:7117/terminal/`.
It is gated by the **Odysseus admin session cookie** (`forward_auth` against
`/api/auth/users`, 200 = grant), runs `tmux new -A -s ody` inside a ttyd
container, has the host SSH fleet available (`ssh nixos`, `ssh omarchy-3 …`,
`herdr`), and is surfaced in the UI by a 90-line external JS overlay injected by
`apply.sh` (bottom-right `>_` button + right-hand drawer, `Ctrl+Shift+\``).

Host-visible change: **zero new ports, zero new addresses**. `edge` (Caddy) now
owns `100.117.143.55:7117`; `odysseus` moved to `127.0.0.1:7018`. Every existing
client URL (MCP servers, bookmarks, pi integration) keeps working unchanged.

Survives `docker compose up -d --force-recreate` + `apply.sh` — tested.

---

## 1. What was built

```
intel/odysseus-patches/terminal/
  Dockerfile        ttyd:latest (Ubuntu 24.04) + tmux, openssh-client, vim, iproute2
  entrypoint.sh     builds a writable ~/.ssh from the read-only host keys, .tmux.conf, banner
  motd.sh           fleet/herdr cheat-sheet shown once per session
  Caddyfile         edge: forward_auth on /terminal*, proxy the rest to :7000
  compose-up.sh     canonical compose invocation (see §7, path trap)
  verify.sh         the 7 acceptance checks in one script
  ws-test.mjs       raw websocket PTY probe (types a command, asserts output)
  browser-check.mjs headless-Chromium CDP probe of the real overlay + iframe
intel/odysseus-patches/patched/terminalPane.js    UI overlay (external, CSP-safe)
intel/odysseus-patches/apply.sh                   + terminal overlay block + gate smoke test
intel/odysseus-patches/compose-work/docker-compose.yml           (+ terminal, edge, volume, port move)
/home/game/odysseus/docker-compose.yml            (synced copy of the above)
```

Container image: `ody-terminal:local` (built from the Dockerfile; ~90 MB).

### Compose diff

```diff
@@ odysseus service
     ports:
-      - "${APP_BIND:-127.0.0.1}:${APP_PORT:-7011}:7000"
+      # Fronted by the `edge` Caddy service below, which owns the tailnet
+      # address/port (APP_BIND:APP_PORT). Loopback-only publish for debugging.
+      - "127.0.0.1:${APP_INTERNAL_PORT:-7018}:7000"
@@ new services (before the top-level volumes:)
+  terminal:
+    build: {context: /home/game/intel/odysseus-patches/terminal}
+    image: ody-terminal:local
+    restart: unless-stopped
+    command: [ttyd, -W, -b, /terminal, -p, "7681", -O,
+              -t, fontSize=13, -t, scrollback=10000, -m, "4",
+              tmux, new, -A, -s, ody]
+    volumes:
+      - /home/game/.ssh:/app/.ssh-host:ro
+      - ody-terminal-home:/home/ubuntu
+    expose: ["7681"]
+    security_opt: [no-new-privileges:true]
+  edge:
+    image: docker.io/library/caddy:2-alpine
+    restart: unless-stopped
+    ports: ["${APP_BIND:-127.0.0.1}:${APP_PORT:-7011}:8080"]
+    volumes:
+      - /home/game/intel/odysseus-patches/terminal/Caddyfile:/etc/caddy/Caddyfile:ro
+    depends_on: [odysseus, terminal]
+    security_opt: [no-new-privileges:true]
@@ volumes
+  ody-terminal-home:
```

`config --hash` proved that **only** `odysseus` needed recreating: every other
service's hash was unchanged (`chromadb 914f77…`, `searxng 441a81…`,
`ntfy f1a3b4…`, `tutabridge*` identical before/after).

### Caddyfile (final)

```caddy
{
	admin off
	auto_https off
}
:8080 {
	encode gzip
	handle /terminal* {
		forward_auth odysseus:7000 {
			uri /api/auth/users          # 2xx = admin session, else deny
		}
		reverse_proxy terminal:7681
	}
	handle {
		reverse_proxy odysseus:7000
	}
}
```

### Frontend overlay

`patched/terminalPane.js` — plain ES5 script, **no inline code** (the app CSP is
`script-src 'self' 'nonce-…'`, so an external same-origin file is the only
allowed form; the drawer CSS goes in a `<style>` element, allowed by
`style-src 'unsafe-inline'`). It appends a `>_` button and a
`min(62vw,1000px)` right drawer whose `<iframe src="/terminal/">` is created
**once** so the ttyd websocket/tmux attach survives closing the drawer.
`Ctrl+Shift+\`` toggles it too.

### apply.sh addition (idempotent)

```sh
echo "== terminal pane overlay =="
docker cp "$D/patched/terminalPane.js" $C:/app/static/js/terminalPane.js
docker exec $C sh -c '
  chown odysseus:odysseus /app/static/js/terminalPane.js
  if ! grep -q terminalPane.js /app/static/index.html; then
    [ -f /app/static/index.html.bak-terminal ] || cp -p /app/static/index.html /app/static/index.html.bak-terminal
    sed -i "s#</body>#<script src=\"/static/js/terminalPane.js\" defer></script>\n</body>#" /app/static/index.html
  fi
  chown odysseus:odysseus /app/static/index.html
  grep -c terminalPane.js /app/static/index.html'
# (after the restart) gate smoke test: anonymous /terminal/ must be 401/403
```

It patches **whatever `index.html` the current image ships**, so image updates
keep working; re-running prints `1`, never adds a second tag.

---

## 2. Acceptance test outputs (real, post-`--force-recreate` + apply.sh)

### 1. App reachable, login + core features unaffected (via Caddy)

```
GET /login           -> 200
POST /api/auth/login -> 200
GET /api/auth/status     -> 200
GET /api/models          -> 200
GET /api/email/accounts  -> 200
GET /api/auth/users      -> 200
GET / (SPA, admin)   -> 200
   terminalPane tag: 1  js: 200
```

### 2. `/terminal/` gate

```
anon      -> 401 {"error":"Not authenticated"}
admin     -> 200
ws anon   -> 401
ws admin  -> 101
logged-out cookie -> 401
```

Interactive shell through the edge (raw WebSocket, subprotocol `tty`,
`Cookie: odysseus_session=…`), probe types `echo VIA_CADDY_$((3+4))`:

```
UPGRADE 101 accept-ok= true
ubuntu@99c4e5e6ef6e$ echo VIA_CADDY_$((3+4)); hostname; ssh nixos hostname
VIA_CADDY_7
99c4e5e6ef6e
nixos
--- matched: true ---
```

### 3. Fleet SSH + herdr inside the pane, tmux persistence

```
ssh nixos hostname  -> nixos
herdr via omarchy-3 ->
name                 status   directory                       socket
default              running  /home/game/.config/herdr        /home/game/.config/herdr/herdr.sock
```

Persistence (disconnect the websocket, reconnect, same session):

```
cmd: tmux new-window -d -n keep "echo PERSIST_$((6*7)); sleep 900"
  ody 1:bash* 2:keep      (attached)
# ---- websocket closed, 3 s later, new connection ----
cmd: tmux list-windows …; tmux capture-pane -p -t keep | grep PERSIST
  bash keep PERSIST_42
  ody: 2 windows … (attached)
```

### 4. UI entry point, in a real browser (headless Chromium 155 via CDP)

```
url              : http://100.117.143.55:7117/
button present   : true
drawer hidden    : true
csp meta/script  : true        # <script src="/static/js/terminalPane.js" defer>
clicking button  : clicked
drawer open      : true
iframe src       : /terminal/
iframe body len  : 727659
xterm rendered   : true        # iframe DOM really contains .xterm
keydown shortcut : true
csp/console logs : []          # zero CSP violations, zero console errors
```

### 5. Tailnet path (from nixos)

```
from nixos: login=200   terminal-anon=401
```

### 6. Ports / firewall

```
LISTEN 100.117.143.55:7117        (edge, tailnet only)
LISTEN 127.0.0.1:7018             (odysseus, loopback only)
terminal: expose 7681 only        (never published)
```

UFW: **one new rule was strictly necessary** (see §5):

```
[10] 7117/tcp on tailscale0                     ALLOW IN   (pre-existing)
[14] 8080/tcp on br-d8b99e596888 ALLOW FWD  on tailscale0  # odysseus terminal edge via tailnet
     (added with: ufw route allow in on tailscale0 out on br-d8b99e596888 \
                   to any port 8080 proto tcp comment 'odysseus terminal edge via tailnet')
```

### 7. Survives full recreate

`compose-up.sh up -d --force-recreate` (all 8 services) then `sh apply.sh`:

```
== terminal pane overlay ==
1
edge: Up 43 seconds
terminal: Up 49 seconds
== restarting odysseus-odysseus-1 ==
Up 20 seconds (healthy)
  terminal gate (anonymous) -> 401 (expect 401/403)
ALL CHECKS PASSED
APPLY DONE
```

Post-recreate re-verification (WS + browser) repeated: `AFTER_RECREATE_10`
matched, button/xterm present, 0 CSP errors.

---

## 3. How to open it

* **UI**: log in at `http://100.117.143.55:7117/`, click the `>_` button at the
  bottom right (or `Ctrl+Shift+\``) → right-hand drawer with an xterm.
  `⟳` reconnects, `×` closes (the tmux session keeps running).
* **Direct URL**: `http://100.117.143.55:7117/terminal/` (same session cookie;
  anonymous gets 401 JSON).
* Inside: `ssh nixos`, `ssh omarchy-3`, `herdr session list`,
  `herdr session attach <name>`; `Ctrl+b d` detaches tmux, closing the browser
  only detaches the ttyd client.

---

## 4. Deviations from the plan (and why)

1. **Files live in `intel/odysseus-patches/terminal/`, not `/home/game/terminal`.**
   `/home/game` outside `intel/` is a tmpfs in this build sandbox; `intel/` is
   the real host tree and is already the patch repository. Compose/Dockerfile
   reference the absolute `intel` path, so this is cosmetic.
2. **App user is `ubuntu` (uid 1000), not `dev`.** The ttyd base image is Ubuntu
   24.04 and already ships uid 1000 as `ubuntu`; `useradd -u 1000` failed. Home
   is `/home/ubuntu`, persisted in the `ody-terminal-home` volume.
3. **`/home/game/.ssh` is mounted read-only (`/app/.ssh-host`), not rw.**
   The container entrypoint copies the config, rewrites
   `ControlPath` to `/home/ubuntu/.ssh/cm-%r@%h:%p`, symlinks the keys and adds
   `StrictHostKeyChecking accept-new`. This solves the plan's ControlMaster
   problem **without** writing sockets into the host's `~/.ssh`.
4. **`/api/auth/users` answers 401 (not 403) for anonymous callers.** Irrelevant
   for `forward_auth` (any non-2xx denies); verified both codes deny and the
   admin cookie grants 200.
5. **ttyd requires the `tty` websocket subprotocol.** A bare upgrade returns 101
   but never delivers PTY data — this cost the one real debugging cycle. The
   browser client does it automatically; `ws-test.mjs` sends it explicitly.
6. **The plan's firewall assumption was wrong — one UFW rule was needed.**
   Reason: the existing `7117/tcp on tailscale0 ALLOW IN` rule lives in the
   INPUT chain, but Docker DNATs the published port to the container before
   FORWARD, where the old accept rule matched `--dport 7000` (the previous
   container port). With the edge, the post-DNAT port is 8080, so tailnet SYNs
   were dropped and nothing replied (symptom: ping ok, port 22 open, 7117
   timeout from nixos; tcpdump showed the SYN arriving with no SYN-ACK). Fixed
   with a UFW *route* rule for 8080 on the compose bridge. This rule is
   persistent (in `/etc/ufw/user.rules`).
7. **tmux persistence is per container, not per recreate.** The plan claimed
   panes survive container recreation; they do not — a recreate kills the tmux
   server. What survives a recreate is the home volume (shell history,
   known_hosts, `.tmux.conf`). Browser reconnect persistence works exactly as
   specified (proved above).

---

## 5. Operational notes

* **The canonical compose invocation matters.** The compose *file* is in
  `compose-work/`, but the *project directory* is `/home/game/odysseus`
  (`./data`, `./logs`, `./config`, `./scripts` resolve there — the running
  containers' mounts prove it, and `compose-work/data` does not exist). Also,
  `/home/game/odysseus/.env` is not readable from every shell, so pass the
  identical copy explicitly:

  ```sh
  intel/odysseus-patches/terminal/compose-up.sh up -d          # wrapper around:
  docker compose -p odysseus --project-directory /home/game/odysseus \
    --env-file /home/game/intel/odysseus-patches/compose-work/.env \
    -f /home/game/intel/odysseus-patches/compose-work/docker-compose.yml up -d
  ```

  Running plain `docker compose` from `compose-work/` would recreate odysseus
  with **empty** `./data` mounts. Never do that.
* After editing the Dockerfile: `compose-up.sh build terminal && compose-up.sh up -d terminal`.
* After any odysseus recreate/update: `sh intel/odysseus-patches/apply.sh`
  (re-injects the overlay, runs the gate smoke test, restarts the app).
* Known pre-existing issue, untouched: `odysseus-tutabridge-1` reports
  `unhealthy` (“Waiting for configuration; run tutabridge init”). Unrelated to
  this work; `tutabridge-plain` is up.

---

## 6. Rollback

```sh
# 1. UI (no image rebuild needed)
docker exec odysseus-odysseus-1 sh -c \
  'sed -i "/terminalPane.js/d" /app/static/index.html; rm -f /app/static/js/terminalPane.js'

# 2. containers
intel/odysseus-patches/terminal/compose-up.sh stop edge terminal
intel/odysseus-patches/terminal/compose-up.sh rm -f edge terminal

# 3. compose: restore the odysseus ports line
#      - "${APP_BIND:-127.0.0.1}:${APP_PORT:-7011}:7000"
#    delete the terminal/edge services and the ody-terminal-home volume entry,
#    sync the copy to /home/game/odysseus/docker-compose.yml, then:
intel/odysseus-patches/terminal/compose-up.sh up -d

# 4. firewall
#    (host) ufw route delete allow in on tailscale0 out on br-d8b99e596888 \
#             to any port 8080 proto tcp

# 5. optional cleanup of shell state
docker volume rm odysseus_ody-terminal-home
```

Backups: `/app/static/index.html.bak-terminal` (in the container),
`/home/game/odysseus/docker-compose.yml.bak-terminal-20261221` (host).

The old apply.sh overlay removal is just step 1; the authority patches stay as
they were (untouched by this work).
