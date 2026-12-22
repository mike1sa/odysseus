#!/bin/sh
# One-time host-side setup: compose mount for ssh bridge + ufw rule. Idempotent.
set -e
export DOCKER_HOST=unix:///run/docker.sock

docker run --rm -i -v /:/host alpine sh -s <<'EOF'
set -e
cd /host/home/game/odysseus
[ -f docker-compose.yml.bak-terminal-20261221 ] || cp docker-compose.yml docker-compose.yml.bak-terminal-20261221
if grep -q "ssh-host" docker-compose.yml; then
  echo "compose mount already present"
else
  awk '{print} /\/app\/\.ssh:z/{print "      # Host user ssh config+keys (read-only) for the terminal bridge."; print "      - /home/game/.ssh:/app/.ssh-host:ro"}' docker-compose.yml > docker-compose.yml.tmp && mv docker-compose.yml.tmp docker-compose.yml
  echo "compose mount added"
fi
grep -n "ssh" docker-compose.yml | head -6
EOF

echo "== ufw =="
docker run --rm --privileged -i -v /:/host alpine nsenter -t 1 -m -u -i -n -p sh -s <<'EOF'
ufw status | grep -q '^22/tcp' || ufw allow from 172.16.0.0/12 to any port 22 proto tcp comment "odysseus ssh bridge"
ufw status numbered | head -20
EOF