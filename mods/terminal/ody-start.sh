#!/bin/bash
# ody-start — ttyd entrypoint for the Odysseus terminal pane.
#
# ttyd is launched with `-a` (url-arg), so the pane can ask for a startup
# command via /terminal/?arg=<command>. A shell/SSH command (for example
# `ssh omarchy-3 -t 'herdr'`) is typed into the persistent tmux session
# before the browser attaches, so the user lands in the requested workspace.
#
# Deduplication: the same arg arriving again (page reload, second viewer)
# must not re-run the command. We hash it and remember the last applied hash
# in /tmp. A genuinely new command (different hash) is typed once.
set -u

SESSION=ody
LAST=/tmp/.ody-start-last
CMD="${1:-}"

tmux has-session -t "$SESSION" 2>/dev/null || tmux new-session -d -s "$SESSION"

if [ -n "$CMD" ]; then
  # One line only — tmux send-keys would treat an embedded newline as Enter.
  CMD=$(printf '%s' "$CMD" | tr '\r\n' '  ')
  HASH=$(printf '%s' "$CMD" | md5sum | cut -c1-16)
  PREV=$(cat "$LAST" 2>/dev/null || true)
  if [ "$HASH" != "$PREV" ]; then
    printf '%s\n' "$HASH" > "$LAST"
    # Only type into a shell prompt. If something is already in the
    # foreground (herdr, ssh, btop, ...), open a new tmux window instead of
    # injecting keystrokes into that program's UI.
    FOREGROUND=$(tmux display-message -p -t "$SESSION" '#{pane_current_command}' 2>/dev/null || echo "")
    case "$FOREGROUND" in
      bash|sh|zsh|dash|fish|"") : ;;
      *) tmux new-window -t "$SESSION" >/dev/null 2>&1 || true ;;
    esac
    tmux send-keys -t "$SESSION" -l "$CMD"
    tmux send-keys -t "$SESSION" Enter
  fi
fi

exec tmux attach -t "$SESSION"
