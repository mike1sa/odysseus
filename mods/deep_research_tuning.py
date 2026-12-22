#!/usr/bin/env python3
"""Idempotent tuning patch: deep-research rounds/time ceiling, fetch concurrency,
and dropping unfetchable cloaked SearXNG result URLs.

Run inside the container:
  docker cp deep_research_tuning.py odysseus-odysseus-1:/tmp/drt.py
  docker exec odysseus-odysseus-1 python3 /tmp/drt.py
Safe to run repeatedly; backups written as <file>.bak-dr once.
"""
import os
import shutil
import sys

EDITS = []

# ---------------------------------------------------------------- providers.py
P = "/app/services/search/providers.py"
OLD = '''        def _parse_results(results):
            return [
                {
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "snippet": r.get("content", ""),
                    "provider": "searxng",
                    "engines": r.get("engines", []),
                    "published_date": r.get("publishedDate"),
                    "query": query,
                }
                for r in results[:count]
                if r.get("url")
            ]
'''
NEW = '''        def _valid_result_url(raw_url):
            # Some SearXNG engines (brave especially) return cloaked ad/redirect
            # links with an empty host, e.g. "http:///go/v1/<opaque-token>".
            # They cannot be fetched (the SSRF guard rejects them), so the
            # research loop burns a round on guaranteed failures. Drop them
            # before the model ever sees them.
            try:
                parts = urlparse(str(raw_url or "").strip())
            except ValueError:
                return False
            return parts.scheme in ("http", "https") and bool(parts.netloc)

        def _parse_results(results):
            cleaned = [r for r in results if _valid_result_url(r.get("url"))]
            _dropped = len(results) - len(cleaned)
            if _dropped:
                logger.info(
                    "SearXNG: dropped %d unfetchable/cloaked result(s) for %r",
                    _dropped, query,
                )
            return [
                {
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "snippet": r.get("content", ""),
                    "provider": "searxng",
                    "engines": r.get("engines", []),
                    "published_date": r.get("publishedDate"),
                    "query": query,
                }
                for r in cleaned[:count]
            ]
'''
EDITS.append((P, OLD, NEW, "_valid_result_url"))

# ------------------------------------------------------------ research_handler.py
P = "/app/src/research_handler.py"
OLD = "                min_rounds=max(2, max_rounds - 2),\n"
NEW = ("                # Adaptive stop: for a fast local model the LLM's _should_stop\n"
       "                # is the real terminator. Pinning min_rounds to max_rounds - 2\n"
       "                # made any high round cap impossible to finish inside max_time.\n"
       "                min_rounds=max(2, min(max_rounds, 3)),\n")
EDITS.append((P, OLD, NEW, "min(max_rounds, 3)"))

# --------------------------------------------------------- research_routes.py
P = "/app/routes/research/research_routes.py"
OLD = ('        # max_rounds=0 means "Auto" — let the AI decide when to stop, capped at 20.\n'
       "        max_rounds: int = Field(default=0, ge=0, le=20)\n")
NEW = ('        # max_rounds=0 means "Auto" — let the AI decide when to stop, capped at\n'
       "        # research_auto_rounds (default 20). Explicit values may go up to 50.\n"
       "        max_rounds: int = Field(default=0, ge=0, le=50)\n")
EDITS.append((P, OLD, NEW, "le=50"))

OLD = ("        # 0 = auto research capped at 20.\n"
       "        effective_max_rounds = body.max_rounds if body.max_rounds != 0 else 20\n")
NEW = ("        # 0 = auto research; the auto cap is tunable via research_auto_rounds.\n"
       "        if body.max_rounds != 0:\n"
       "            effective_max_rounds = body.max_rounds\n"
       "        else:\n"
       "            from src.settings import get_setting as _get_setting\n"
       "            try:\n"
       "                effective_max_rounds = int(_get_setting(\"research_auto_rounds\", 20) or 20)\n"
       "            except (TypeError, ValueError):\n"
       "                effective_max_rounds = 20\n"
       "            effective_max_rounds = max(1, min(50, effective_max_rounds))\n")
EDITS.append((P, OLD, NEW, "tunable via research_auto_rounds"))

OLD = ("        if body.origin_chat_id:\n"
       "            delivery.register(session_id, body.origin_chat_id, user, 'research', body.query, effective_max_rounds)\n"
       "        research_handler.start_research(\n")
NEW = ("        if body.origin_chat_id:\n"
       "            delivery.register(session_id, body.origin_chat_id, user, 'research', body.query, effective_max_rounds)\n"
       "        # Soft per-run budget (checked between rounds). The panel does not send\n"
       "        # max_time, so derive it from settings instead of the old 300s default,\n"
       "        # which cut long deep runs off at round 4-6.\n"
       "        if 'max_time' not in body.model_fields_set:\n"
       "            from src.settings import get_setting as _get_setting\n"
       "            try:\n"
       "                _soft_time = int(_get_setting(\"research_max_time_seconds\", 900) or 900)\n"
       "            except (TypeError, ValueError):\n"
       "                _soft_time = 900\n"
       "            body.max_time = max(60, min(1800, _soft_time))\n"
       "        research_handler.start_research(\n")
EDITS.append((P, OLD, NEW, "research_max_time_seconds"))

# ------------------------------------------------------------------ panel.js
P = "/app/static/js/research/panel.js"
OLD = "  for (let i = 1; i <= 20; i++) {\n"
NEW = "  for (let i = 1; i <= 50; i++) {\n"
EDITS.append((P, OLD, NEW, "i <= 50"))

# ----------------------------------------------------------------- settings.py
P = "/app/src/settings.py"
OLD = '    "research_run_timeout_seconds": 1800,\n'
NEW = ('    "research_run_timeout_seconds": 1800,\n'
       '    # Soft per-run budget checked between rounds (the panel default).\n'
       '    "research_max_time_seconds": 900,\n'
       '    # Round cap applied when the UI is set to "Auto" (0).\n'
       '    "research_auto_rounds": 20,\n')
EDITS.append((P, OLD, NEW, "research_auto_rounds"))


def main():
    failed = 0
    for path, old, new, marker in EDITS:
        try:
            with open(path, encoding="utf-8") as f:
                src = f.read()
        except OSError as e:
            print("MISSING FILE:", path, e)
            failed += 1
            continue
        if marker in src:
            print("skip (already patched):", path)
            continue
        if old not in src:
            print("FAIL anchor missing:", path, "->", marker)
            failed += 1
            continue
        if not os.path.exists(path + ".bak-dr"):
            shutil.copy2(path, path + ".bak-dr")
        with open(path, "w", encoding="utf-8") as f:
            f.write(src.replace(old, new, 1))
        print("patched:", path, "->", marker)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
