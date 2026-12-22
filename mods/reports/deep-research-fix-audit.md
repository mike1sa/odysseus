# Deep-research quality fix — independent audit (2026-12-22)

Auditor: B70 reviewer (read-only). Scope: `/home/game/intel/reports/deep-research-quality-fix.md`
claims vs live container `odysseus-odysseus-1`, `/app/data`, and patched code.

## Verdict: PASS (with 3 nits)

### 1. Health & settings — PASS
- `docker ps`: odysseus-odysseus-1 **healthy**, searxng **healthy**; all stack containers up.
- `curl /login` → **200**; `/terminal/` anon → **401**.
- Live settings (read from container `/app/data/settings.json`): `research_auto_rounds=20`,
  `research_urls_per_round=5`, `research_synthesis_window=40`, `research_browser_fallback=False`,
  `research_max_time_seconds=900`, `research_run_timeout_seconds=1800`, `search_result_count=10`
  — all match claims.
- `bash -n apply.sh` → syntax OK; `deep_research_depth.py` wired at apply.sh:34.
- Idempotency verified by code inspection (not re-run): marker-skip guard
  (`deep_research_depth.py:609` `skip (already patched)`), one-time `.bak-depth` backups
  (`:615`, `:637`), settings diff-then-write (`:630-643`).

### 2. Job stats from files — PASS
Parsed `/app/data/deep_research/rp-*.json` directly:

| job | rounds | queries | urls | findings | prim+offic | dur | report | check |
|---|---|---|---|---|---|---|---|---|
| rp-7e8da4f48360 | 12 | 38 | 124 | 75 | 24 (9 off + 15 prim) | 1040.9 s | 50,617 ch / 111 cites | ✓ all match |
| rp-5cbf7ae067f0 | 8 | 23 | 95 | 62 | 6 | 717.8 s | 42,515 ch | ✓ |
| rp-40a00f4fbf1a | 4 | 16 | 83 | 41 | 10 | 391.8 s | 37,383 ch | ✓ |

`browser_reads=0` in all three. Old Cuba runs **untouched**: rp-78eafc2b24bd
(2/6/17/10, 1 official, 25,874 ch, category `howto`, mtime Dec 22 05:20, 89,639 B) and
rp-31d1fdce9a35 (7/13/21/10, 2 official, 23,454 ch, mtime 05:27, 87,380 B) — exactly the
report's pre-fix evidence table. New runs correctly classified `comparison` (old was `howto`).

### 3. SearXNG supply — PASS
- App container env: `SEARXNG_GENERAL_ENGINES=yandex,mwmbl`, `SEARXNG_FALLBACK_ENGINES=yandex,mwmbl`,
  `SEARXNG_INSTANCE=http://searxng:8080`.
- Live queries via app→searxng with `engines=yandex,mwmbl`: relevant, diverse, non-cloaked —
  infant-mortality query → indexmundi.com, academia.edu, ourworldindata.org, ideas.repec.org;
  Henry Reeve → telesurenglish.net, morningstaronline.co.uk, globalresearch.ca;
  MINSAP/Law 717 → cubaplatform.org, devex.com. Bing fallback also sane (WHO, World Bank, UNICEF).
- Fallback code confirmed: `services/search/providers.py:194` `_FALLBACK_ENGINES`, used at `:331-334`.

### 4. Code review — PASS
- `src/tools/research.py:126-129`: chat path no longer pins `max_rounds=2/max_time=120`.
- `routes/research/research_routes.py:636-656`: Auto reads `research_auto_rounds` (default 20),
  clamped 1-50; chat jobs get the same default; `max_time` derived **live per request** from
  `research_max_time_seconds` (clamped 60-1800) — settings changes need no restart.
- Evidence gate is a **pre-stop gate only** (`deep_research.py:1737-1760`): `round_num >= max_rounds`
  returns "" immediately, so short jobs still complete on the round cap. Floors:
  `min_rounds=max(3,min(max_rounds,6))` (`research_handler.py:1087`),
  `min_useful_findings=max(6,min(15,max_rounds*2))` (`deep_research.py:412`). The 4-round job
  finished cleanly — no lock-up risk.
- Early stop at 2-3 rounds still possible via `_saturated_stop` (2 consecutive rounds adding
  ≤ floor findings; floor `max(1, min_useful//8)`, `:1815`) — intended.
- `synthesis_window=40` default (`:386`), `max_urls_per_round=5` (`:377`), fetch timeout 20 s
  (`:1339`), browser rejection (`:924`, `_browser_available` `:1497-1515`, default off),
  dictionary filter (`:1105-1110`), navigator primary-source scoring (`research_navigator.py:115-120`),
  `_CATEGORY_SIGNALS` (`:260`) — all present as claimed.

### 5. Regression risk — PASS
- UI rounds clamped 1-50 (`research_routes.py:643`).
- Patch touches only research files (deep_research.py, research_utils.py, research_handler.py,
  research_routes.py, tools/research.py, tool_schemas.py, settings.py, providers.py,
  research_navigator.py, settings.json). Authority / terminal / SSH patch sections of apply.sh
  untouched (file mtimes Dec 19-21, unchanged).
- `research_utils.py:41-42` low-quality phrases added as claimed.

## Issues (prioritized)

1. **P1 — "Auto 20" does not reach 20 rounds at the default 900 s soft cap.** Measured pace
   1040.9 s / 12 rounds ≈ 87 s/round → 20 rounds ≈ 1,735 s > 900. The report itself recommends
   raising `research_max_time_seconds` to 1800, but the live setting is still 900, so Auto jobs
   realistically deliver ~11-13 rounds (consistent with the 12-round result). Follow-up: bump the
   setting (or the `want` dict at `deep_research_depth.py:626-633`) to 1800; note the hard cap
   `research_run_timeout_seconds=1800` then just fits a full 20-round run.
2. **P2 (nit) — context path drift:** `/home/game/odysseus/data` does not exist on this host;
   data lives at the compose `APP_DATA_DIR` mount (verified inside the container). Doc-only issue.
3. **P3 (nit) — `odysseus-tutabridge-1` reports unhealthy** in `docker ps`. Pre-existing, unrelated
   to this fix, but worth a look.

## Follow-ups
- Raise `research_max_time_seconds` 900 → 1800 (one-line settings change; read live).
- Optional: widen yandex/mwmbl supply or add a paid search key to lift the secondary-heavy mix
  (79/95 secondary in the 8-round run — acknowledged in the report's "Remaining limits").
