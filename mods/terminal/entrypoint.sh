#!/bin/bash
# Prepare a container-local, writable ~/.ssh built from the read-only host keys.
#
# Why not mount the host ~/.ssh directly: it is mounted read-only, and the host
# ssh config enables ControlMaster with ControlPath ~/.ssh/cm-%r@%h:%p, so ssh
# would try to create sockets in a read-only directory and fail. We copy the
# config, rewrite ControlPath to a container-local directory, and symlink the
# key material. Host keys are never modified.
set -e

SRC=/app/.ssh-host
DST=/home/ubuntu/.ssh
mkdir -p "$DST" /home/ubuntu/.tmux
chmod 700 "$DST"

if [ -f "$SRC/config" ]; then
  sed -e 's#ControlPath .*#ControlPath /home/ubuntu/.ssh/cm-%r@%h:%p#' \
      -e 's#ControlPersist .*#ControlPersist 10m#' \
      "$SRC/config" > "$DST/config"
  chmod 600 "$DST/config"
fi

# Link key + trust material (works for id_* / *.pub / known_hosts*).
for f in "$SRC"/*; do
  base=$(basename "$f")
  case "$base" in
    config|config.bak*|cm-*|known_hosts*|authorized_keys*) continue ;;
  esac
  [ -e "$DST/$base" ] || ln -s "$f" "$DST/$base" 2>/dev/null || true
done
[ -f "$SRC/known_hosts" ] && { [ -e "$DST/known_hosts" ] || cp "$SRC/known_hosts" "$DST/known_hosts"; }

# Shell banner for interactive sessions.
if ! grep -q ody-motd /home/ubuntu/.bashrc 2>/dev/null; then
  cat >> /home/ubuntu/.bashrc <<'RC'
[ -n "$PS1" ] && { [ -f /tmp/.ody-motd-shown ] || { ody-motd; touch /tmp/.ody-motd-shown; }; }
RC
fi

# tmux inside a container has no pam/utmp; this keeps it quiet and 256-color.
cat > /home/ubuntu/.tmux.conf <<'TMUX'
set -g default-terminal "screen-256color"
set -g history-limit 50000
set -g mouse on
set -g status-style "bg=#161b22,fg=#8b949e"
set -g status-left "#[fg=#3fb950]ody "
set -g base-index 1
TMUX

cat >> "$DST/config" <<'SSHCFG'

Host *
    StrictHostKeyChecking accept-new
    UserKnownHostsFile /home/ubuntu/.ssh/known_hosts
SSHCFG

exec tini -- "$@"
