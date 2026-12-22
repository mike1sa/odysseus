# Odysseus SSH/herdr bridge — COMPLETE (2026-12-21)

Finished by parent after original agent (ody-terminal-bridge) exhausted its context mid-fix.

## What works (verified from inside container as user `odysseus`)
- `ssh nixos hostname` → `nixos` (rc=0)
- `ssh omarchy-3 hostname` → `omarchy` (rc=0)
- `ssh omarchy-3 "herdr status"` / `"herdr session list"` → live session table (default running)
- `ssh nixos "herdr session list"` → works (default stopped there)
- From nixos → host SSH also works (`ssh game@100.117.143.55`)

## How it's wired
- Mounts (compose): `/home/game/.ssh -> /app/.ssh-host (ro)`, `/home/game/odysseus/data/ssh -> /app/.ssh (rw)`
- Container ssh config `/app/.ssh/config`: fleet aliases mirrored from host (omarchy-3→game@100.117.143.55, nixos→jobs@100.93.186.19, legion, nanas, cf33, truenas, artix_zima, driva), `StrictHostKeyChecking accept-new`, IdentityFile `/app/.ssh-host/id_ed25519`
- openssh-client present in image; herdr CLI on host at /usr/bin/herdr (v0.9.1)

## Host changes made to finish it
1. **sshd was NEVER running on this host** (root cause of all earlier port-22 failures, incl. from nixos). Enabled: `systemctl enable --now sshd`.
   - Hardened first: `/etc/ssh/sshd_config.d/50-tailnet-bridge.conf` → PasswordAuthentication no, KbdInteractiveAuthentication no, PermitRootLogin no, PubkeyAuthentication yes. Verified via `sshd -T`.
2. UFW: `allow from 172.16.0.0/12 to any port 22 proto tcp` (docker subnets) + `allow in on tailscale0 to any port 22 proto tcp` (v4+v6). Default-deny keeps it off LAN/WAN.
3. `/home/game/.ssh/authorized_keys`: appended host's own pubkey (container uses that key). Backup: authorized_keys.bak-20261221.

## Compose reconciliation
- LIVE project file: `/home/game/intel/odysseus-patches/compose-work/docker-compose.yml` (container labels point there; use `docker compose -p odysseus ...` from that dir)
- Synced identical copy to `/home/game/odysseus/docker-compose.yml` (backup .bak-pre-sync-20261221); .env identical in both. Includes tutabridge + tutabridge-plain services.
- After ANY recreate: `bash /home/game/intel/odysseus-patches/apply.sh` (patches re-based on Dec-20 image by validator agent).

## Usage in Odysseus chat
- "use bash: ssh nixos 'herdr session list'"
- "ssh omarchy-3 and show herdr status and the last output of each agent pane"
- "ssh nixos, start a pi session on X" (non-interactive; interactive attach needs the terminal pane — see terminal-pane-plan.md)

## herdr commands (v0.9.1)
- `herdr status`, `herdr session list|attach|stop`, `herdr agent read|attach`, `herdr pane read`
- remote: `herdr --remote nixos [--session name]`

## Rollback
- `sudo systemctl disable --now sshd`; remove 50-tailnet-bridge.conf; `sudo ufw delete allow in on tailscale0 to any port 22 proto tcp` + the 172.16/12 rule; restore authorized_keys backup; remove compose mount lines.

## Limitations
- Non-interactive only until the ttyd pane lands (task #9).
- ControlMaster sockets in host ~/.ssh are ro-mounted → don't reuse; container ssh makes fresh connections (fine).