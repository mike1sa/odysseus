# Odysseus deep research: quality diagnosis and fix (2026-12-22)

## Verdict

The thin Cuba reports were not a model problem and not mainly a round-cap problem.
Two independent failures compounded:

1. **Search supply was broken.** The app pinned SearXNG to
   `google,brave,duckduckgo`. On this network Google 403s, DuckDuckGo CAPTCHAs,
   and Brave returns only cloaked `http:///go/v1/...` links which the existing
   URL filter correctly drops. The code then fell back to "all engines", where
   **bing answered every Cuba query with the same 10 generic country pages**
   (Wikipedia, Britannica, Lonely Planet, tripadvisor, state.gov). 17 URLs and
   10 "findings" were the maximum available evidence, so no amount of extra
   rounds could improve the report.
2. **The depth controls were wired to fail.** Chat-started jobs were hard-capped
   at 2 rounds / 120 s in two places, the stop gate passed at 2 pages, synthesis
   only ever saw the last 10 findings, and the stop-verdict LLM call returned an
   empty string after ~70 s on every round.

Measured after the fix: **12 rounds, 38 queries, 124 URLs, 75 findings, 24
official/primary sources, 50.6k-char report with 111 inline citations** — versus
2 rounds / 17 URLs / 10 findings / 1 official source / 25.9k chars before.

## Evidence (user's two runs, re-read from `/app/data/deep_research/`)

| run | rounds | queries | urls | findings | mix | report |
|---|---|---|---|---|---|---|
| rp-78eafc2b24bd (chat) | 2 | 6 | 17 | 10 | official 1, secondary 15, commercial 1 | 25,874 ch, 46 cites, **category howto** |
| rp-31d1fdce9a35 (panel) | 7 | 13 | 21 | 10 | secondary 18, official 1, primary 1, commercial 1 | 23,454 ch, 25 cites |

`background_tool_jobs` confirms where the 2 came from: rp-78eafc2b24bd has
`rounds=2` (requested cap), created 05:18:06 — exactly `max_rounds=2,
max_time=120` from the chat tool path.

The searxng evidence, run against the live instance:

```
$ curl -sG --data-urlencode "q=Cuba infant mortality rate physician density WHO" \
       --data-urlencode "engines=google,brave,duckduckgo" 127.0.0.1:8081/search?format=json
  unresponsive: [['duckduckgo','CAPTCHA'], ['google','Suspended: access denied']]
  brave  http:///go/v1/AaARQEPmMILAayoPxAFswAhHH5EruRwv68VaH65lgO9...   (x10, all dropped)
$ ... engines=bing (implicit fallback)
  bing   en.m.wikipedia.org/wiki/Cuba
  bing   britannica.com/place/Cuba
  bing   reuters.com/world/cuba/
  ... identical 10 URLs for "Cuba infant mortality", "Cuba medical tourism",
      "Cuba healthcare MINSAP" and "Cuba Henry Reeve brigade statistics"
$ ... engines=yandex,mwmbl
  mwmbl  indexmundi.com/cuba/infant_mortality_rate.html
  yandex academia.edu/...Cuban_infant_mortality...   yandex en.wikipedia.org/wiki/Health_in_Cuba
  mwmbl  ourworldindata.org/grapher/infant-mortality-rate   ...
```

## Changes (all persistent in `odysseus-patches/deep_research_depth.py`, called from `apply.sh`)

Search supply
- `services/search/providers.py:194` — added `_FALLBACK_ENGINES`
  (`SEARXNG_FALLBACK_ENGINES`, default `yandex,mwmbl`). When the pinned engine
  set yields 0 usable results, retry the known-working set **before** dropping
  the engine pin (`:331`). Previously the only retry dropped `engines=`, which
  is what landed on bing's generic entity pages.
- `compose-work/docker-compose.yml:53-54` — pins
  `SEARXNG_GENERAL_ENGINES=yandex,mwmbl` for the app service so the first
  request already succeeds (env is live: verified with `docker exec ... env`).

Rounds / stopping
- `src/tools/research.py:126-129` — chat no longer sends `max_rounds=2,
  max_time=120`.
- `routes/research/research_routes.py:644` — removed the extra
  `effective_max_rounds = 2` for `origin_chat_id` jobs. Verified: a chat job
  started with no explicit rounds now stores `rounds=20` in
  `background_tool_jobs` (probe rp-75099131e33a; cancelled immediately).
- `src/research_handler.py:1087` — `min_rounds=max(3, min(max_rounds, 6))`
  (was `min(max_rounds, 3)`), and new settings wired through:
  `research_urls_per_round` (5) and `research_synthesis_window` (40).
- `src/deep_research.py:412` — `min_useful_findings = max(6, min(15, max_rounds*2))`.
- `deep_research.py:1737` — the pre-stop gate now requires the round floor,
  15 useful findings, 19 analyzed sources, ≥2 primary/official, and a ≥60
  source score. Before it passed with 2 findings and 1 official page.
- `deep_research.py:189` — STOP_PROMPT lists explicit NO conditions and the
  minimum depth; `_should_stop` passes `report[:6000]` (`:1833`) instead of the
  full 40-50k-char report.
- `deep_research.py:1825/1862/1870` — stop-verdict circuit breaker + deterministic
  `_saturated_stop` fallback (2 consecutive rounds adding ≤ floor findings).
  The verdict call now runs at most once per job: it returned an empty string
  after ~70 s every round regardless of `thinking_mode="off"`, so the loop used
  to end only on the wall clock.

Evidence retention / breadth
- `deep_research.py:377` — `max_urls_per_round` 3 → 5; `:386` synthesis window
  10 → 40 (later rounds used to be invisible to the report writer).
- `deep_research.py:857` — planned actions 4/3 → 6/5 per round.
- `deep_research.py:1339` — fetch timeout 10 s → 20 s (ordinary news sites were
  timing out and being counted as failed sources).
- `deep_research.py:1107` — dictionary results are filtered unless the question
  is a genuine short definition lookup; the old `"what is"` check matched any
  long question, letting dictionary.com pages burn extraction slots.
- `research_utils.py:41` — "does not answer the research goal/question" now
  counts as low quality, so a useless page no longer inflates `useful_findings`
  and trips the stop gate.
- `research_navigator.py:119` — "primary-source wording" is judged on
  host/path/title only (score 78 → 70). Summary prose used to label
  nintendo.com / linkedin.com pages "primary 78", satisfying the gate.

Browser and category
- `deep_research.py:924/1497` — browser actions are rejected and the browser
  fallback is off by default (`research_browser_fallback=False`). Every
  `browser_read` in both Cuba runs failed with "configured producer cannot
  guarantee stable binding"; two of run 2's seven rounds were spent on
  already-visited browser URLs.
- `deep_research.py` `_CATEGORY_SIGNALS` — a specialised report format now
  requires a matching signal in the question. The Cuba survey had been
  misclassified **howto**, which prepended a "Quick Guide" step list and is why
  the old report read like padded instructions.

Settings applied to `/app/data/settings.json`:
`research_urls_per_round=5`, `research_synthesis_window=40`,
`research_browser_fallback=false`, `research_auto_rounds=20`,
`research_max_time_seconds=900`, `search_result_count=10`.

## Verification (real jobs through the app API, same model/endpoint)

| job | rounds | queries | urls | findings | official+primary | duration | report |
|---|---|---|---|---|---|---|---|
| old rp-78eafc2b24bd | 2 | 6 | 17 | 10 | 1 | 145 s | 25.9k ch |
| old rp-31d1fdce9a35 | 7 | 13 | 21 | 10 | 2 | 244 s | 23.5k ch |
| new rp-7e8da4f48360 (Auto/20, 900 s) | **12** | **38** | **124** | **75** | **24** | 1041 s | **50.6k ch, 111 cites** |
| new rp-5cbf7ae067f0 (8 rounds) | 8 | 23 | 95 | 62 | 6 | 718 s | 42.5k ch, 68 cites |
| new rp-40a00f4fbf1a (4 rounds) | 4 | 16 | 83 | 41 | 10 | 392 s | 37.4k ch, 98 cites |

Real log lines from the 12-round run:

```
=== Research Round 1 ===
Round 1 research actions: [6 actions: 4 web_search + 2 web_fetch]
SearXNG JSON API returned 10 results for: Cuba health system structure MINSAP financing ...
Round 1: extracted 12 findings
...
Round 10: extracted 7 findings
Time limit reached after 11 rounds
Research complete: 12 rounds, 75 findings, 124 URLs, 1040.9s
  Duration: 1040.9s  Rounds: 12  Queries: 38  URLs: 124
```

New report shape (rp-7e8da4f48360):

```
# Cuba's Healthcare System and Medical Sector
## Executive Summary
Cuba runs one of the most unusual health economies ... 124 sources, 75 useful
findings, a best-source score of 90/100, with a mix of 9 official, 15 primary,
6 commercial and 94 secondary sources ...
**Structure** ... MINSAP ... Law 717 ... Article 72 of the 2019 Constitution ...
**Outcomes** ... infant mortality rising from 4.9 (2020) to 9.9 per 1,000 live
births (2025), maternal mortality 44.1 per 100,000 ...
```

The old report opened with `## Quick Guide / 1. Map the domestic system: ...`
and had no named official sources beyond state.gov.

Post-change service checks: `apply.sh` → `ALL CHECKS PASSED`; `GET /login` 200;
`/terminal/` anonymous 401 (internal gate), 302 redirect externally.

## What to pick in the UI

- **Rounds: Auto** now means 20 rounds (settings `research_auto_rounds`). Chat
  requests use the same default; previously chat silently used 2.
- For a quick but substantive pass choose **8-10** rounds. For maximum depth
  leave **Auto/20**.
- `research_max_time_seconds=900` (15 min) is a soft cap checked between
  rounds. A 20-round run on a broad topic needs more wall time: raise it to
  `1800` in `/home/game/odysseus/data/settings.json` (or Settings → research)
  if you want the full 20 rounds. The hard cap `research_run_timeout_seconds`
  is already 1800.
- Format Auto is safe again: a how-to template is only applied when the
  question actually asks for steps.

## Remaining limits

- **Primary-source mix is still secondary-heavy** (79/95 secondary in the
  8-round run). The working engines are yandex + mwmbl; mwmbl has a small
  index and yandex rate-limits under sustained load. Google/DDG/Brave remain
  blocked from this IP, so a paid search API (Brave/Serper/Tavily keys exist in
  settings but are empty) is the only way to get a large, high-quality index.
- **Browser reads remain unavailable** in this deployment ("producer cannot
  guarantee stable binding"), so JS-heavy official pages are out of reach.
  That is why `browser_reads=0` in every run, now explicitly rather than
  silently burning rounds.
- **The stop-verdict LLM call is unreliable on this engine** (empty reply,
  ~70 s). The circuit breaker makes it a one-time cost per job; termination is
  then driven by the evidence floor, saturation check, round cap, or time cap.
- Fetch failures are still common on paywalled/403 sites (Reuters, Britannica,
  Tripadvisor). They are logged in `navigation_trace` with `status=error`, and
  the longer 20 s timeout reduces, but does not eliminate, them.
