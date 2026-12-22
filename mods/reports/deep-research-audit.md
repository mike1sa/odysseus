# Odysseus deep-research audit + web-fetch throttling — 2026-12-21

Container `odysseus-odysseus-1` (app 0.20.19, `/app/src`, `/app/data`); SearXNG sidecar
`odysseus-searxng-1`; model endpoint `http://172.18.0.1:8000/v1/chat/completions` /
`qwen4-abliterated-exl3-4.0`. All findings verified live in the running container.

## Verdict

The "web_fetch denials" were **not** request-authority denials and only marginally
rate limiting. Three independent causes, ranked by damage:

1. **~50 % of every SearXNG result page was an unfetchable Brave ad link.**
   The bundled `brave` engine now returns cloaked redirects with an **empty host**
   (`http:///go/v1/<200-char token>`). The research loop picked 3 of those per round,
   `web_fetch` rejected them as non-public URLs (SSRF guard), then `browser_read`
   retried the same junk and failed too. In the stored job `rp-72486323cbad.json`:
   **20 fetch OK, 12 fetch error, 13 browser_read error**; 10 of the trace URLs were
   `http:///go/v1/...`. Live probe: 40–46 results per query, **17–20 cloaked**.
2. **Wikipedia 429 was a UA/TLS-fingerprint mismatch, not volume.** The fetcher sends a
   spoofed Chrome UA from a datacenter IP through Python's TLS stack. Proof from one
   minute, same IP, same URL: `curl` + Chrome UA → **200**, `httpx` + Chrome UA → **429**,
   `httpx` + `curl/8.5.0` UA → **200**, `httpx` + honest bot UA → **200** (3/3 pages).
   There was also no retry and no per-host spacing (`content.py:331` raised
   `RateLimitError` on the first 429), so 3 Wikipedia pages in one round all died.
3. **Hard caps made "more rounds" impossible regardless:** API `max_rounds` ≤ 20,
   UI dropdown only 1–20, panel never sends `max_time` (server default 300 s), and
   `min_rounds=max(2, max_rounds-2)` forced ~18 rounds whenever a high cap was chosen,
   guaranteeing a timeout instead of a finish.

Publisher walls remain (Medium/NPR 403, Yahoo 429) — those are IP-reputation blocks,
not app misconfiguration.

## Code map (pre-patch line numbers)

| Concern | Location |
|---|---|
| Engine loop, rounds, extraction semaphore | `src/deep_research.py:350-383`, `:501`, `:1138-1230` |
| `max_rounds` validation / auto default | `routes/research/research_routes.py:538`, `:634` |
| `min_rounds = max(2, max_rounds-2)` | `src/research_handler.py:1084` |
| Research settings defaults | `src/settings.py:111-129` |
| SearXNG provider parse / general engines | `services/search/providers.py:187-188`, `:250-265` |
| Fetch entry (no retry, no spacing) | `services/search/content.py:288-345` |
| UA constant | `src/constants.py:140` |
| SSRF-pinned transport (source of "Blocked non-public URL") | `src/outbound_fetch.py:98-122`, `:221` |
| Batch web_fetch concurrency | `src/agent_tools/web_tools.py:444` (`_MAX_BATCH_CONCURRENCY = 4`) |

Research already searches all queries of a round in parallel (`asyncio.gather`) and
fetches with `Semaphore(extraction_concurrency)`; searches were never the bottleneck
(SearXNG: 0.4–0.8 s/query, 8 concurrent in 2.1 s wall).

## Changes applied (all idempotent, in `/home/game/intel/odysseus-patches/`)

| Before | After | Where |
|---|---|---|
| rounds ceiling 20 (API `le=20`, UI 1–20) | **50** | `research_routes.py`, `static/js/research/panel.js` |
| auto (0) = hard 20 | setting `research_auto_rounds` (20) | `research_routes.py` |
| no `max_time` from panel → 300 s | setting `research_max_time_seconds` = **900** | `research_routes.py`, `settings.py` |
| `min_rounds = max_rounds-2` (forced long runs) | `min(3, max_rounds)` — LLM decides stop | `research_handler.py` |
| `research_extraction_concurrency` 3 | **8** (clamped ≤12) | `data/settings.json` |
| `search_result_count` 5 | **8** | `data/settings.json` |
| cloaked `http:///go/v1/...` results passed to model | dropped at parse time (logged) | `services/search/providers.py` |
| first 429 = failure | per-host ≥1 s spacing + 2 retries honouring `Retry-After` (3/6 s, cap 12 s) | `services/search/content.py` |
| spoofed Chrome UA everywhere | honest `OdysseusResearchBot/1.0` UA for Wikimedia hosts only | `services/search/content.py` |
| general engine list `google,brave,duckduckgo` | `google cse,bing,duckduckgo` | `services/search/providers.py` |
| `brave` engine enabled and returning junk | disabled (SearXNG volume settings) + `bing`/`mojeek` enabled | `/etc/searxng/settings.yml` in `odysseus-searxng-1` |

Env knobs: `WEB_FETCH_HOST_MIN_INTERVAL` (default 1.0 s), `WEB_FETCH_429_RETRIES` (2),
`WEB_FETCH_BOT_UA`, `SEARXNG_GENERAL_ENGINES`.

Persistence: `odysseus-patches/apply.sh` now runs
`deep_research_tuning.py`, `fix_autorounds.py`, `tune_settings.py`, `fetch_politeness.py`,
`wikimedia_ua.py`, `general_engines.py` and `py_compile`s the touched modules before the
restart. **Run `sh /home/game/intel/odysseus-patches/apply.sh` after any container
recreate** (a recreate during this audit picked up a stale `resource_binding.py` and the
container went unhealthy until its owner re-pushed it — the patched files must match the
image version).

## Mass fetch test (same script, in-container, `scripts/fetch_mass_test.py`)

Before (probe tag `before`): **9/18 OK**, all 3 Wikipedia 429, 3/3 cloaked URLs rejected
(`Blocked non-public URL`), Yahoo 429, Medium/NPR 403. (Timings unreliable — a killed
earlier pass had warmed content cache.)

After (tag `after2`, cold cache, concurrency 8): **12/15 OK, wall 10.1 s**

| URL | Before | After |
|---|---|---|
| en.wikipedia.org/wiki/Ethereum | 429 | **OK 55 KB, 2.1 s** |
| en.wikipedia.org/wiki/Deep_research | 429 | **OK 99 KB, 3.9 s** |
| en.wikipedia.org/wiki/SearXNG | 429 | **OK 4 KB, 2.1 s** |
| ethereum-beacon-api.publicnode.com | OK | OK |
| example.com / github raw / github repo / GitHub API / arxiv / bbc / reddit / docs.searxng.org | OK | OK |
| yahoo.com/news | 429 | 429 after 2 retries (~10 s) — IP-blocked |
| medium.com article | 403 | 403 — publisher wall |
| npr.org | 403 | 403 — publisher wall |
| `http:///go/v1/...` ×3 | blocked | **no longer produced** (filtered; live search returns 0 cloaked) |

SearXNG direct: 10 sequential queries 0.68 s mean / 0.80 s max; 8 concurrent 2.1 s wall;
cloaked results per query 17–20 → after disabling brave + app filter: **0**.

## End-to-end check (in-process, real endpoint)

`ResearchHandler.call_research_service("Which country hosted the 2024 Summer Olympics?")`
with `max_rounds=2`: 2 rounds, 3 queries, 13 URLs analyzed, **119 s**, 15 740-char report,
correct answer with Wikipedia citations, zero `Blocked non-public URL` events. (HTTP API
login was not possible from this sandbox — the admin password lives in the host
`.env`, which is not mounted here; the in-process call exercises the same handler the
`/api/research/start` route uses.)

Comparison with the last stored job: 5 rounds / 33 URLs / 388 s (time-capped at 5 of 20
rounds, 20+26 failed fetches).

## What the user should do now

1. Hard-refresh the web UI (Ctrl-Shift-R) — the Rounds dropdown is cached JS; it now
   offers **1–50**.
2. In Deep Research → Settings: pick Rounds = **20–30** for a normal deep run (50 only for
   exhaustive reports; the LLM still stops when evidence is stable after round 3).
3. Leave Search engine = Default (SearXNG) and the research model as-is; per-run budget is
   now 900 s soft / 1800 s hard, so a 20-round run no longer dies at round 5.
4. Expect fetch concurrency 8, i.e. up to 8 page extractions in parallel per round.

## Remaining limitations

- Medium/Yahoo/NPR/Cloudflare-fronted sites 403/429 from this datacenter IP; the browser
  fallback (`PrivateBrowserTool`) also refuses them ("producer cannot guarantee stable
  binding"). Only a residential proxy or the Playwright MCP path would change that.
- SearXNG's `google cse` engine intermittently reports "Suspended: too many requests" and
  `duckduckgo` "CAPTCHA"; when that happens results skew to Bing/Mojeek relevance (an
  ambiguous query like "odysseus" drifts to Greek mythology). Not fixable app-side.
- The SearXNG engine edit lives in the `odysseus_searxng-data` volume. The template
  `/home/game/odysseus/config/searxng/settings.yml` is read-only from this sandbox; to
  survive a *volume* reset, add the `engines:` block there too:
  `- name: brave` / `disabled: true`.
- `max_urls_per_round` is still 3 per query (not a setting); raise in
  `src/deep_research.py:352` if deeper URL coverage is wanted.
