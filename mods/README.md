# Odysseus modifications (ody-mods)

This directory packages the customizations applied to the self-hosted **Odysseus** deployment at
`/home/game/odysseus` on `omarchy-3`. It is a patch tree, not a replacement for the upstream source:
`apply.sh` copies and patches the running container after any image update or recreate.

**Full description:** [`ODYSSEUS_MODS.md`](ODYSSEUS_MODS.md) — architecture, every patch, container
topology, operations, rollback, and verification.

## Quick start

```bash
# After any `docker compose up -d --force-recreate` or image update:
bash /home/game/intel/odysseus-patches/apply.sh

# Compose wrapper (correct project name/dir every time):
/home/game/intel/odysseus-patches/terminal/compose-up.sh up -d
```

Canonical host path for this tree: `/home/game/intel/odysseus-patches/`.
The `mods/` copy in this branch contains the same scripts and docs, minus runtime state, secrets,
and the `sshm` binary (install `sshm` from its upstream project or copy `/usr/bin/sshm` to
`mods/bin/sshm`).

## Contents

| Path | Purpose |
|---|---|
| `ODYSSEUS_MODS.md` | Full engineering changelog of all modifications |
| `apply.sh` | Idempotent post-recreate patch script |
| `deep_research_depth.py` | Deep-research search/rounds/concurrency/evidence fixes |
| `terminal_panel.py`, `patched/terminalPane.js` | Native floating terminal + `open_terminal` tool |
| `terminal/` | ttyd/Caddy terminal stack, startup script, tests |
| `chat_ssh_bridge.py` | Exposes SSH config to bwrap-confined agent bash |
| `authority.patch`, `turn_contract.patch`, `resource_binding.patch`, `patched/` | Permissive tool authority |
| `compose-work/docker-compose.yml` | Deployment compose topology (no secrets) |
| `reports/` | Audit and implementation reports |

No credentials, API keys, or admin passwords are stored in this branch.
