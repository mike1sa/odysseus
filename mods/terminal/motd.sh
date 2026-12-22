#!/bin/sh
cat <<'EOF'

  Odysseus terminal  ·  tmux session "ody" (persists across browser reconnects)

  hosts   ssh nixos            jobs@100.93.186.19
          ssh omarchy-3        game@100.117.143.55
          ssh legion | inwmo | truenas | ...
  agents  herdr status         herdr session list
          herdr session attach <name>
          ctrl+b d detach        (session keeps running)

  docker  DOCKER_HOST is not mounted here; use the host over ssh.
EOF
