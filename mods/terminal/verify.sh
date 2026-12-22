#!/bin/bash
# Acceptance checks for the Odysseus terminal pane.
set -u
export DOCKER_HOST=unix:///run/docker.sock
B=http://100.117.143.55:7117
J=/tmp/verify-cj.txt
rm -f "$J"

echo "== 1. app via Caddy"
curl -s -o /dev/null -w 'GET /login           -> %{http_code}\n' "$B/login"
ADMIN_PW=$(grep -m1 '^ODYSSEUS_ADMIN_PASSWORD=' /home/game/odysseus/.env 2>/dev/null | cut -d= -f2-)
[ -n "$ADMIN_PW" ] || ADMIN_PW=$(grep -m1 '^ODYSSEUS_ADMIN_PASSWORD=' /home/game/intel/odysseus-patches/compose-work/.env 2>/dev/null | cut -d= -f2-)
LOGIN_BODY=$(python3 -c 'import json,sys; print(json.dumps({"username":"admin","password":sys.argv[1]}))' "$ADMIN_PW")
curl -s -c "$J" -o /dev/null -w 'POST /api/auth/login -> %{http_code}\n' \
  -H 'Content-Type: application/json' -d "$LOGIN_BODY" "$B/api/auth/login"
for u in /api/auth/status /api/models /api/email/accounts /api/auth/users; do
  printf 'GET %-20s -> %s\n' "$u" "$(curl -s -o /dev/null -w '%{http_code}' -b "$J" "$B$u")"
done
echo -n 'GET / (SPA, admin)   -> '; curl -s -o /tmp/idx.html -w '%{http_code}\n' -b "$J" "$B/"
echo "   terminalPane tag: $(grep -c 'terminalPane.js' /tmp/idx.html)  js: $(curl -s -o /dev/null -w '%{http_code}' "$B/static/js/terminalPane.js")"

echo
echo "== 2. /terminal/ auth gate"
echo -n 'anon      -> '; curl -s -o /tmp/ta.out -w '%{http_code} ' "$B/terminal/"; head -c 40 /tmp/ta.out; echo
echo -n 'admin     -> '; curl -s -o /dev/null -w '%{http_code}\n' -b "$J" "$B/terminal/"
echo -n 'ws anon   -> '; curl -s -o /dev/null -w '%{http_code}\n' -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Protocol: tty' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' "$B/terminal/ws"
echo -n 'ws admin  -> '; curl -s -o /dev/null -w '%{http_code}\n' -b "$J" -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Protocol: tty' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' -H "Origin: $B" "$B/terminal/ws"
echo -n 'logged-out cookie -> '; curl -s -o /dev/null -w '%{http_code}\n' -b 'odysseus_session=deadbeef' "$B/terminal/"

echo
echo "== 3. ttyd container / ssh mounts"
docker ps --format '{{.Names}}\t{{.Status}}\t{{.Ports}}' | grep -E 'edge|terminal|odysseus-odysseus' 
echo -n 'ssh nixos hostname  -> '; docker exec -u ubuntu odysseus-terminal-1 ssh -o BatchMode=yes nixos hostname
echo 'herdr via omarchy-3 ->'; docker exec -u ubuntu odysseus-terminal-1 ssh -o BatchMode=yes omarchy-3 'herdr session list' | head -3

echo
echo "== 5. from nixos"
docker exec -u ubuntu odysseus-terminal-1 ssh nixos 'echo -n "login="; curl -s -o /dev/null -w %{http_code} http://100.117.143.55:7117/login; echo; echo -n "terminal-anon="; curl -s -o /dev/null -w %{http_code} http://100.117.143.55:7117/terminal/; echo'

echo
echo "== 6. host listeners"
ss -ltn | grep -E ':(7117|7018|7681)\b' || echo '(none)'
echo 'ufw route rules for the edge:'
docker run --rm --privileged --net=host --pid=host -v /:/host alpine nsenter -t 1 -m -u -i -n -p sh -c \
  'ufw status numbered 2>/dev/null | grep -E "7117|8080" '
