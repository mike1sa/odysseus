<p align="center">
  <img src="assets/branding/odysseus-wordmark.png" alt="Odysseus" width="238">
</p>

<p align="center">
  A self-hosted AI workspace for chat, agents, research, documents, email, notes, calendar, and local model workflows.
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> ·
  <a href="website/setup.md">Setup Guide</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="ROADMAP.md">Roadmap</a>
</p>

<p align="center">
  <a href="https://repology.org/project/odysseus-ai/versions"><img src="https://repology.org/badge/vertical-allrepos/odysseus-ai.svg" alt="Packaging status"></a>
</p>

<p align="center">
  <img src="assets/branding/odysseus-browser.jpg" alt="Odysseus interface">
</p>

---

## Customizations in this fork (`ody-mods`)

This fork adds a self-hosted deployment patch tree for a tailnet-only install on `omarchy-3`.
The full engineering changelog lives in [`mods/ODYSSEUS_MODS.md`](mods/ODYSSEUS_MODS.md), and the
re-applicable scripts are under [`mods/`](mods/). Summary of changes:

- **Deployment topology** — Odysseus runs at `/home/game/odysseus` behind a same-origin Caddy edge
  bound to the Tailscale interface (`100.117.143.55:7117`), with sidecars for SearXNG, ChromaDB,
  ntfy, TutaBridge, ttyd and the local model forwarder. UFW keeps services tailnet/docker-only.
- **Permissive tool authority** — `ODYSSEUS_TOOL_AUTHORITY=permissive` plus patches to
  `authority.py`, `turn_contract.py` and `resource_binding.py` so the trusted local model can use
  every offered tool instead of being denied per-message. Strict default behavior is preserved when
  the env var is unset.
- **Deep-research quality fixes** — SearXNG fallback engines (`yandex,mwmbl`), rounds raised to
  1–50 with Auto = 20, extraction concurrency 8, 5 URLs per query, synthesis window 40, soft time
  budget 1700 s and hard timeout 2400 s, stronger evidence/source-quality gates, primary-source
  scoring, category classification fixes, and browser fallback disabled when unavailable. Chat jobs
  are no longer capped at 2 rounds/120 s.
- **Native floating terminal** — ttyd sidecar served same-origin at `/terminal/` behind Caddy
  `forward_auth` using the existing admin session cookie; native modal UI with drag/resize,
  minimize-to-dock, maximize and icon-rail button; default 92vw × 86vh window, 11.5px Fira Code
  with A−/A+ controls, and green/amber/ice hacker/rice themes with scanlines. tmux persists sessions
  and `ody-start.sh` runs a startup command from the `?arg=` URL.
- **`open_terminal` chat tool** — the agent can open the terminal already SSH'd into the fleet via
  phrases like “use nixos”, “use omarchy”, “use legion”, the last two also accepting a startup
  program such as herdr/btop. Host aliases are resolved through `/app/.ssh/config` and probed before
  opening.
- **Sandbox SSH bridge** — the app's bubblewrap-confined bash tool now sees `/app/.ssh` and
  `/app/.ssh-host` read-only, has a container `ssh` wrapper that supplies the fleet config, and
  includes the `sshm` host manager. Host `sshd` is enabled key-only, with tailnet/docker-only UFW
  rules.
- **TutaBridge sidecar** — pinned TutaBridge RC image plus a plain IMAP/SMTP socat front on the
  private Docker network only (no host ports), wired to a non-default `Tuta` account once login
  credentials and the TOTP seed are supplied. Sidecar is installed but unhealthy until `init`.
- **Validator 8689 monitoring** — scheduled `*/5` task with primary + fallback beacon APIs and email
  alerts only on failure, status change or missing attestations (balance alerts removed);
  auto-approved in scheduled runs.
- **Model configuration** — local `xe-serve` endpoint pinned to `qwen4-abliterated-exl3-4.0`,
  applied to default plus research/task/utility model slots.
- **Operations** — idempotent `mods/apply.sh` re-applies all container patches after any image
  update or `docker compose --force-recreate`; canonical compose wrapper uses project `odysseus`
  and host directory `/home/game/odysseus`.

---

## Quick Start

> `dev` is the default branch and gets the newest changes first. Use [`main`](https://github.com/odysseus-dev/odysseus/tree/main) if you want the more curated branch.

```bash
git clone https://github.com/odysseus-dev/odysseus.git
cd odysseus
cp .env.example .env
# Set ODYSSEUS_ADMIN_PASSWORD in .env before first boot.
docker compose up -d --build
```

Open `http://localhost:7011` when the containers are healthy. Set `ODYSSEUS_ADMIN_PASSWORD` before first boot when using the standalone dependency image. See the [container startup guide](docs/container-startup.md) for credential retrieval, upgrade preparation and failure recovery.

The compose files pull the official multi-arch image `ghcr.io/odysseus-dev/odysseus` (published by CI on every push to `main` and `dev`) and only build locally if the pull fails — so this also works on hosts without a build toolchain, e.g. as a [Portainer](https://www.portainer.io/) stack.

**Production deployments:** pin the immutable tag instead of `:latest`. `:latest` and bare `:X.Y.Z` tags move on every push to `main`, but `:X.Y.Z-<sha>` (e.g. `1.0.2-7c8070f`) always refers to one specific build:

```bash
ODYSSEUS_IMAGE=ghcr.io/odysseus-dev/odysseus:1.0.2-7c8070f docker compose up -d
```

Native installs, GPU notes, Windows/macOS instructions, HTTPS, and configuration live in the [setup guide](website/setup.md).

## Features

- **Chat + Agents** — local/API models, tools, MCP, files, shell, skills, and memory.
- **Cookbook** — hardware-aware model recommendations, downloads, and serving.
- **Deep Research** — multi-step web research with source reading and report generation.
- **Compare** — blind side-by-side model testing and synthesis.
- **Documents** — writing-first editor with AI edits, suggestions, Markdown, HTML, CSV, and syntax highlighting.
- **Email** — IMAP/SMTP inbox with triage, tags, summaries, reminders, and reply drafts.
- **Notes, Tasks + Calendar** — reminders, todos, scheduled agent tasks, and CalDAV sync.
- **Extras** — gallery/image editor, themes, uploads, web search, presets, sessions, and 2FA.

## Demo

A full hover-to-play tour lives on the [Odysseus landing page](https://odysseus-dev.github.io/odysseus/). Its source lives under [`website/`](website/).

## Contributing

Help is welcome. The best entry points are fresh-install testing, provider setup bugs, mobile/editor polish, docs, and small focused refactors. See [CONTRIBUTING.md](CONTRIBUTING.md) and [ROADMAP.md](ROADMAP.md).

## Security

Odysseus is a self-hosted workspace with powerful local tools. Keep auth enabled, keep private data out of Git, and do not expose raw model/service ports publicly.

- Keep `AUTH_ENABLED=true` for any network-accessible deployment.
- Keep `LOCALHOST_BYPASS=false` outside local development.

Deployment details are in the [setup guide](website/setup.md#security-notes).

## Community & Growth

<p align="center">
  <a href="https://trendshift.io/repositories/43167">
      <a href="https://trendshift.io/repositories/43167?utm_source=trendshift-badge&amp;utm_medium=badge&amp;utm_campaign=badge-trendshift-43167" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/43167/monthly" alt="odysseus-dev%2Fodysseus | Trendshift" width="230"/></a>
  </a>
</p>

<p align="center">
  <a href="https://star-history.dera.page/#odysseus-dev/odysseus&type=date&legend=top-left">
    <picture>
      <source
        media="(prefers-color-scheme: dark)"
        srcset="https://star-history.dera.page/svg?repos=odysseus-dev/odysseus&type=date&theme=dark&legend=top-left"
      />
      <source
        media="(prefers-color-scheme: light)"
        srcset="https://star-history.dera.page/svg?repos=odysseus-dev/odysseus&type=date&legend=top-left"
      />
      <img
        src="https://star-history.dera.page/svg?repos=odysseus-dev/odysseus&type=date&legend=top-left"
        alt="Odysseus GitHub star history"
        width="100%"
      />
    </picture>
  </a>
</p>

## License

AGPL-3.0-or-later -- see [LICENSE](LICENSE) and [ACKNOWLEDGMENTS.md](ACKNOWLEDGMENTS.md).
