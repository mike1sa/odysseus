#!/bin/sh
# Canonical way to drive the LIVE odysseus compose project.
#
# Two non-obvious details:
#  * the compose file lives in intel/odysseus-patches/compose-work, but the
#    project directory is /home/game/odysseus — that is where ./data, ./logs,
#    ./config and ./scripts resolve from (the running containers prove it).
#  * that directory's .env is not readable from every shell/sandbox, so pass
#    the identical synced copy explicitly with --env-file.
set -e
export DOCKER_HOST=${DOCKER_HOST:-unix:///run/docker.sock}
COMPOSE=/home/game/intel/odysseus-patches/compose-work/docker-compose.yml
cd /home/game/intel/odysseus-patches/compose-work
exec docker compose -p odysseus \
  --project-directory /home/game/odysseus \
  --env-file /home/game/intel/odysseus-patches/compose-work/.env \
  -f "$COMPOSE" "$@"
