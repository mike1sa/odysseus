# Native floating terminal panel + `open_terminal` tool

Date: 2026-12-21
Scope: Odysseus terminal pane, chat tool surface, default model slots, rice skin.

## Verdict

Done. The terminal is now a **native Odysseus tool window** (same `.modal` /
`.modal-content` / `.modal-header` chrome as Library, Gallery, Calendar, …) with
drag, edge-resize, minimize-to-dock and the shared z-order stack. It is opened
from a real icon-rail button, from the chat `open_terminal` tool (also exposed as
`ui_control action=open_terminal`), and from the existing Ctrl+Shift+` hotkey.
The agent can pop it open already **SSH'd into a fleet host** and run a startup
command, so "start a new workspace herdr on omarchy" lands the user in herdr.
Default/research/task/utility model slots are pinned to the local B70 abliterated
model. A hacker/rice skin (green phosphor / amber / ice) is applied to both the
window chrome and the xterm inside the ttyd iframe.

## How the user invokes it (exact phrases)

In chat (agent mode):

- `open a terminal`
- `use nixos`  → panel opens already SSH'd into `nixos`
- `use omarchy` → alias-normalised to `omarchy-3`, opens with `ssh omarchy-3`
- `use legion` → opens with `ssh legion`
- `start a new workspace herdr on omarchy` → `ssh -t omarchy-3 herdr`
- `use omarchy herdr` → same as above
- `open a terminal on nixos and run btop` → `ssh -t nixos btop`
- `open a local terminal with pi` → local pane, runs `pi`

Manual: icon-rail terminal button (between Tasks and Theme), Ctrl+Shift+`,
or the mobile `>_ terminal` button under 768px.

Alias normalisation: `omarchy`, `omarchy3`, `host` → `omarchy-3`; `pop-os`,
`popos` → `legion`; plus every `Host` name in `/app/.ssh/config`
(`nixos`, `nanas`, `cf33`, `truenas`, `artix_zima`, `driva`).

The tool **probes the host with a non-interactive `ssh … true`** (4s connect
timeout, 6s total) before opening. An unreachable host returns an error and no
dead pane is shown.

## What changed (files)

Patches live in `/home/game/intel/odysseus-patches` and are re-appliable with
`bash apply.sh`.

| File | Change |
|---|---|
| `patched/terminalPane.js` | Rewritten: native modal window, rail button, windowDrag/windowResize/modalManager wiring, rice chrome + iframe CSS injection + theme toggle, `window.odyTerminal.open/close/setTheme`. |
| `terminal/ody-start.sh` (new) | ttyd entrypoint: ensures tmux session `ody`, types the `?arg=` startup command once (md5-deduped), attaches. |
| `terminal/Dockerfile` | Installs `ody-start` into the image. |
| `terminal/browser-check-native.mjs`, `browser-check-rice.mjs` (new) | Headless checks for panel/xterm/CSP/rice. |
| `compose-work/docker-compose.yml` | ttyd: `-a` (url-arg), command `/usr/local/bin/ody-start`, `fontFamily`, rice `theme={…}`. |
| `terminal_panel.py` (new) | Idempotent container patches for the backend tool + settings slots. |
| `apply.sh` | Copies terminalPane + runs `terminal_panel.py`, compiles, rebuilds terminal image only if `ody-start` is missing. |
| `/app/src/tool_schemas.py` | New `open_terminal` function schema; `ui_control` gains `open_terminal` action + `host`/`command`/`title` fields; serializer. |
| `/app/src/tool_parsing.py` | `open_terminal`/`terminal`/`open_console` aliases → `ui_control`; serializer. |
| `/app/src/tool_index.py` | Model-facing description ("use nixos/omarchy/legion"). |
| `/app/src/ai_interaction.py` | `_open_terminal_payload()` (alias resolution, ssh probe, `ssh -t host cmd`), text + JSON action handling. |
| `/app/static/js/chatStream.js` | `open_terminal` UI event → `window.odyTerminal.open({host,command,title})`. |
| `/app/data/settings.json` | `research_*`, `task_*`, `utility_*` endpoint/model filled from default (local B70 abliterated). |

UI event payload emitted by the tool:

```json
{"ui_event":"open_terminal","host":"omarchy-3",
 "command":"ssh -t omarchy-3 herdr","title":"Terminal · omarchy-3",
 "results":"Opening terminal connected to omarchy-3 running `ssh -t omarchy-3 herdr`"}
```

Startup-command mechanism (chosen for robustness): ttyd runs with `-a`, so the
panel loads `/terminal/?arg=<command>`. `ody-start` hashes the command, and only
when it differs from the last applied hash does it `tmux send-keys` it into the
persistent `ody` session, then attaches. No backend endpoint, no docker socket
inside the app, survives app recreates.

## Rice skin

- **xterm**: near-black `#05080a`, phosphor green `#00ff9c` (ttyd `-t theme=…`
  for first paint; the overlay re-applies the same palette via `frame.contentWindow.term.options.theme`).
  ANSI palette tuned per skin. Font: Fira Code via `@font-face` from
  `/static/fonts/FiraCode-*.woff2` (same-origin, CSP-safe), fallback JetBrains
  Mono / Cascadia / ui-monospace.
- **CRT effect**: injected same-origin stylesheet in the iframe — 1px scanlines
  every 3px at 55% multiply, radial vignette; `pointer-events:none`, no animation,
  so readability and scroll performance are unaffected.
- **Chrome**: dark gradient header, accent-coloured glowing title
  (`~/ssh — tailnet@omarchy`), 1px accent border + outer glow, dark content
  background, native rounded corners.
- **Theme toggle**: `◉` button in the header cycles green → amber → ice and
  persists in `localStorage['ody.terminal.theme']`.
- Screenshots: `reports/native-terminal-panel-green.png` (default phosphor) and
  `reports/native-terminal-panel.png` (amber after toggle).

## Test evidence (2026-12-21)

- App healthy, `/login` 200; `/terminal/` anonymous **401** (admin gate intact).
- Fresh recreate test: `compose-up.sh up -d --force-recreate odysseus` then
  `apply.sh` → all files patched again, login 200, gate 401, schema present.
- In-process tool path:
  - `function_call_to_tool_block("open_terminal",'{"host":"omarchy"}')` →
    `ToolBlock(ui_control, {"action":"open_terminal","host":"omarchy",…})`.
  - `do_ui_control('{"action":"open_terminal","host":"nixos"}')` →
    `command="ssh nixos"`.
  - `do_ui_control("open_terminal omarchy | herdr")` →
    `command="ssh -t omarchy-3 herdr"`.
  - `host="does-not-exist-zz"` → error `Cannot reach … ssh: Could not resolve
    hostname`, no UI event.
- Headless Chromium (`browser-check-native.mjs`): rail button present,
  legacy floating `>_` absent, native modal + header + close + minimize,
  `cursor:move` drag handle, iframe src `/terminal/?arg=ssh%20-t%20omarchy-3%20herdr`,
  xterm rendered, **0 CSP violations**, 0 console errors.
- Minimize → dock chip → rail restore → close: all observed true.
- Startup command end-to-end: after opening with `ssh -t omarchy-3 herdr`,
  `tmux capture-pane -t ody` inside `odysseus-terminal-1` shows the running
  herdr tab bar/panes on omarchy. Local `echo …` startup also verified.
- Rice check (`browser-check-rice.mjs`): xterm theme bg `#05080a`, font
  `'Fira Code Ody','Fira Code',…`, scanline stylesheet present, chrome accent
  `#00ff9c`, toggle → amber changes both xterm bg (`#0b0903`) and chrome accent
  (`#ffb000`), localStorage persisted, 0 CSP violations.
- Model slots: `default_*` and `research_*`/`task_*`/`utility_*` all
  `4bc2dc93` / `qwen4-abliterated-exl3-4.0`; newest sessions already inherit it.

## Limitations / honest gaps

- The startup command is typed into the **shared** tmux session. If another
  command is still running in that pane, the new command queues behind it (seen
  in testing with a `sleep`). This is deliberate (never kills a user's work);
  the user can Ctrl-C. A fresh workspace means a new pane/window inside herdr,
  which the command itself handles.
- A host probe adds up to ~6s before opening; that is the price of failing
  cleanly instead of showing a dead SSH pane.
- Tool selection is the model's job. The tool and description are available and
  the parser accepts a bare `open_terminal` call, but on a heavily routed turn
  the turn-contract layer may still choose `bash`/ssh instead of
  `open_terminal`. The `ui_control` path is the always-allowed fallback
  (`ui_control action=open_terminal host=omarchy`).
- `terminalPane.js` is served with the app's static cache headers; a hard reload
  may be needed right after an apply in an already-open tab.
- The rice ANSI palette for amber/ice is applied by JS after the iframe boots;
  for a fraction of a second the ttyd green default is visible. Green (the
  default) has no such flash because it matches the CLI theme.

## Rollback

1. `git`-less rollback: the previous pane is preserved as the original snippet in
   the earlier report (`terminal-pane-build.md`); simplest is to restore
   `docker-compose.yml` terminal command to `tmux new -A -s ody` and remove
   `-a`, then `compose-up.sh up -d terminal`.
2. Restore `/app/static/js/terminalPane.js` (drawer version) or delete it and
   remove the `<script>` tag; `apply.sh` re-adds it.
3. Backend: remove the `open_terminal` schema/alias/dispatch blocks, or simply
   stop running `terminal_panel.py` in `apply.sh` and recreate the app from the
   upstream image (patches live only in the container).
4. Settings backup: `/app/data/settings.json.bak-terminal`.

---

# Follow-up: much larger window, maximize, denser text (2026-12-21 22:5x)

Trigger: user reported the pane was a quarter of the screen and the text too big.

## Root cause of "quarter screen"
The panel authored `width:min(64vw,1100px); height:64vh` and the app's base
`.modal-content` also caps `max-height:85vh`. At 1440×900 that measured exactly
922×576 (64%×64%), and on larger displays 64vh still reads as a small window.
No hidden max-width was involved; the nominal size was just too small.

## Changes (all in `patched/terminalPane.js` + ttyd CLI)
- Desktop default: `width:min(92vw,1700px); height:86vh; max-height:88vh`
  (overrides the app's 85vh cap), min 360×240. Measured at 1440×900:
  **1325×774 = 92% × 86%**, centred with a ~58px / 63px margin, floating.
- Mobile / narrow (`max-width:900px`): near-full viewport. The app's viewport
  meta makes `vh` unreliable, so JS pins the window in pixels:
  `innerWidth-12 × innerHeight-12` (measured 378×802 = 97% × 95% at 390×844).
- **Maximize / restore** button `⤢`/`⤡` in the native header. Adds
  `.ody-term-maximized` → window is `100vw × 100vh` minus 8px on every side
  (measured 1424×884 = 99% × 98%); restore returns to the large floating size.
  Header, drag, resize, minimize and close stay available.
- **Text density**: xterm font **11.5px**, `lineHeight 1.1`, `letterSpacing 0`
  (ttyd `-t fontSize=11.5` for first paint, re-applied by JS). At 1440×900 the
  default pane now fits **185 cols × 45 rows** (was ~111×29); maximized
  **199×52**. Fira Code kept via the injected `@font-face`.
- **A− / A+** buttons in the header (step 0.5px, 8–20px), persisted in
  `localStorage['ody.terminal.fontSize']`.
- **Refit**: xterm `fit()` is called on open, on iframe load, on maximize,
  on restore, on font/theme change, on edge-resize (ResizeObserver on
  `.modal-body`) and on window resize. No clipped rows or dead padding.
- Resize persistence moved to `winsize-ody-term-modal-v2` so the old small
  geometry stored by earlier sessions cannot come back.
- Restore-from-minimize now keeps the host/title (`~/ssh — tailnet@omarchy`).

## Verification (headless Chromium, 1440×900)
| State | Box | % viewport | xterm |
|---|---|---|---|
| default | 1325×774 | 92% × 86% | 11.5px, 185×45 |
| maximized | 1424×884 | 99% × 98% | 199×52 |
| restored | 1325×774 | 92% × 86% | — |
| after A− ×2 | — | — | 10.5px, 216×51 |

Drag moved the window 100×80px; edge-resize/fit observer active; minimize →
dock chip (1) → rail restore → visible true; **0 CSP violations, 0 console
errors**. Startup command path unchanged (`ssh -t omarchy-3 herdr` still lands
in herdr). `/login` 200, `/terminal/` anon 401 after `apply.sh`.

Screenshot: `/home/game/intel/reports/native-terminal-panel-large.png`
(default 92%×86% green-phosphor pane with the dense herdr layout).

## Hard refresh
Hard-refresh the Odysseus tab once so the new `terminalPane.js` is used:
**Ctrl+Shift+R** (macOS: Cmd+Shift+R), or DevTools → Network → “Disable cache”
then reload. After that the terminal opens at 92%×86% with 11.5px text.
