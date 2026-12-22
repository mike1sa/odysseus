#!/bin/sh
# apply.sh — reapply the Odysseus permissive tool-authority patch.
# Run from the real host (or anywhere with the docker socket):
#   sh /home/game/intel/odysseus-patches/apply.sh
# Idempotent. Backs up originals inside the container before overwriting.
set -e
export DOCKER_HOST=${DOCKER_HOST:-unix:///run/docker.sock}
C=odysseus-odysseus-1
D=/home/game/intel/odysseus-patches

echo "== copying patched files into $C:/app =="
docker cp "$D/patched/authority.py"        $C:/app/src/agent_runtime/authority.py
docker cp "$D/patched/turn_contract.py"    $C:/app/src/turn_contract.py
docker cp "$D/patched/resource_binding.py" $C:/app/src/agent_runtime/resource_binding.py
docker exec $C sh -c '
  chown odysseus:odysseus /app/src/agent_runtime/authority.py /app/src/turn_contract.py /app/src/agent_runtime/resource_binding.py
  for f in src/agent_runtime/authority.py src/turn_contract.py src/agent_runtime/resource_binding.py; do
    [ -f /app/$f.bak-apply ] || cp -p /app/$f /app/$f.bak-apply
  done
  rm -rf /app/src/__pycache__ /app/src/agent_runtime/__pycache__
  grep -q "^ODYSSEUS_TOOL_AUTHORITY=" /app/.env || printf "\n# Permissive tool authority (trusted-model mode)\nODYSSEUS_TOOL_AUTHORITY=permissive\n" >> /app/.env
  chown odysseus:odysseus /app/.env
'

echo "== applying deep-research tuning patch (rounds/time/concurrency + cloaked-URL filter) =="
docker cp "$D/deep_research_tuning.py" $C:/tmp/drt.py
docker cp "$D/fix_autorounds.py"     $C:/tmp/fa.py
docker cp "$D/tune_settings.py"      $C:/tmp/ts.py
docker cp "$D/fetch_politeness.py"   $C:/tmp/fp.py
docker cp "$D/wikimedia_ua.py"       $C:/tmp/wu.py
docker exec $C python3 /tmp/drt.py || echo "WARN: drt.py anchors changed"
docker exec $C python3 /tmp/fa.py || echo "WARN: fa.py anchors changed"
docker exec $C python3 /tmp/ts.py
docker cp "$D/deep_research_depth.py" $C:/tmp/drd.py
docker exec $C python3 /tmp/drd.py || echo "WARN: drd.py anchors changed"
docker exec $C python3 /tmp/fp.py || echo "WARN: fp.py anchors changed"
docker exec $C python3 /tmp/wu.py || echo "WARN: wu.py anchors changed"
docker exec $C sh -c 'chown odysseus:odysseus /app/data/settings.json'
docker exec $C sh -c 'python3 -m py_compile /app/services/search/providers.py /app/services/search/content.py /app/src/research_handler.py /app/src/deep_research.py /app/src/research_navigator.py /app/routes/research/research_routes.py /app/src/settings.py' \
  || echo "WARN: py_compile failed after tuning patch"

echo "== chat bash SSH bridge (bwrap readonly extras + sshm) =="
docker cp "$D/chat_ssh_bridge.py" $C:/tmp/csb.py
docker exec $C python3 /tmp/csb.py || echo "WARN: chat_ssh_bridge patch failed"
docker exec $C sh -c 'python3 -m py_compile /app/src/agent_tools/subprocess_tools.py' || echo "WARN: py_compile subprocess_tools failed"
# bwrap ssh wrapper (skip /etc/ssh system config whose symlink fails userns ownership check)
docker exec $C sh -c 'cat > /usr/local/bin/ssh <<"EOS"
#!/bin/sh
case " $* " in
  *" -F "*) exec /usr/bin/ssh "$@" ;;
  *) exec /usr/bin/ssh -F /app/.ssh/config "$@" ;;
esac
EOS
chmod 755 /usr/local/bin/ssh'
if [ -f "$D/bin/sshm" ]; then
  docker cp "$D/bin/sshm" $C:/usr/local/bin/sshm
  docker exec $C chmod +x /usr/local/bin/sshm
fi

echo "== terminal pane overlay (native floating window) =="
docker cp "$D/patched/terminalPane.js" $C:/app/static/js/terminalPane.js
docker exec $C sh -c '
  chown odysseus:odysseus /app/static/js/terminalPane.js
  if ! grep -q terminalPane.js /app/static/index.html; then
    [ -f /app/static/index.html.bak-terminal ] || cp -p /app/static/index.html /app/static/index.html.bak-terminal
    sed -i "s#</body>#<script src=\"/static/js/terminalPane.js\" defer></script>\n</body>#" /app/static/index.html
  fi
  chown odysseus:odysseus /app/static/index.html
  grep -c terminalPane.js /app/static/index.html'

echo "== open_terminal tool + terminal UI-action wiring =="
docker cp "$D/terminal_panel.py" $C:/tmp/terminal_panel.py
docker exec $C python3 /tmp/terminal_panel.py || echo "WARN: terminal_panel.py failed"
docker exec $C sh -c 'chown -R odysseus:odysseus /app/static/js/chatStream.js /app/src/tool_parsing.py /app/src/tool_schemas.py /app/src/tool_index.py /app/src/ai_interaction.py /app/data/settings.json 2>/dev/null || true'
docker exec $C sh -c 'python3 -m py_compile /app/src/tool_parsing.py /app/src/tool_schemas.py /app/src/tool_index.py /app/src/ai_interaction.py' \
  || echo "WARN: py_compile failed after terminal_panel patch"

# ttyd url-arg startup support lives in the terminal image (/usr/local/bin/ody-start).
# Rebuild that one service only when the image predates the wrapper.
if ! docker exec odysseus-terminal-1 sh -c 'test -x /usr/local/bin/ody-start' 2>/dev/null; then
  echo "== rebuilding terminal image (ody-start wrapper) =="
  sh "$D/terminal/compose-up.sh" up -d --build terminal || echo "WARN: terminal rebuild failed"
fi

# ttyd is a same-origin iframe target; the Caddy edge proxies it. Report status.
docker ps --filter name=odysseus-edge-1 --format '  edge: {{.Status}}' || true
docker ps --filter name=odysseus-terminal-1 --format '  terminal: {{.Status}}' || true

echo "== restarting $C =="
docker restart $C
sleep 20
docker ps --filter name=$C --format '{{.Status}}'
docker logs --tail 3 $C 2>&1 | cut -c1-160

# Gate smoke test: the edge must never serve /terminal/ to an anonymous client.
# Runs after the restart above, once the app is back, otherwise it would 502.
for i in 1 2 3 4 5 6; do
  TERM_GATE=$(curl -s -o /dev/null -w '%{http_code}' http://100.117.143.55:7117/terminal/ || echo 000)
  [ "$TERM_GATE" = "401" ] || [ "$TERM_GATE" = "403" ] && break
  sleep 5
done
echo "  terminal gate (anonymous) -> $TERM_GATE (expect 401/403)"

echo "== running authority test =="
docker cp "$D/tests_ody_auth_test.py" $C:/tmp/ody_auth_test.py
docker exec $C python3 /tmp/ody_auth_test.py | tail -3

echo "== host-side (one-time, already applied 2026-12-20) =="
echo "  /home/game/odysseus/.env: ODYSSEUS_TOOL_AUTHORITY=permissive"
echo "  /home/game/odysseus/docker-compose.yml: environment entry"
echo "    - ODYSSEUS_TOOL_AUTHORITY=\${ODYSSEUS_TOOL_AUTHORITY:-permissive}"
echo "  (needed so 'docker compose up' recreations inject the var; container"
echo "   restarts rely on /app/.env via the app's load_dotenv)"
echo "APPLY DONE"