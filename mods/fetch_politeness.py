#!/usr/bin/env python3
"""Per-host politeness + HTTP 429 retry for the webpage fetcher.

Wikipedia/Yahoo reply 429 (robot policy) when a research round fetches several
of their pages at once; the fetcher had no spacing and no retry, so the whole
round burned on guaranteed failures. This adds ~1s per-host spacing and a
short Retry-After-aware retry. Idempotent.
"""
import os
import shutil
import sys

P = "/app/services/search/content.py"


def patch(src, old, new, marker):
    if marker in src:
        return src, False
    if old not in src:
        print("FAIL anchor missing in", P, "->", marker)
        sys.exit(1)
    return src.replace(old, new, 1), True


def main():
    src = open(P, encoding="utf-8").read()
    changed = False

    src, c = patch(
        src,
        "import logging\nfrom datetime import datetime, timedelta\n",
        "import logging\nimport threading\nimport time\nfrom datetime import datetime, timedelta\n",
        "import threading",
    )
    changed |= c

    src, c = patch(
        src,
        'logger = logging.getLogger(__name__)\n',
        '''logger = logging.getLogger(__name__)

# --- per-host politeness (anti-429 for Wikipedia, Yahoo, agency sites) -------
_WEB_FETCH_HOST_MIN_INTERVAL = float(os.environ.get("WEB_FETCH_HOST_MIN_INTERVAL", "1.0"))
_WEB_FETCH_429_RETRIES = int(os.environ.get("WEB_FETCH_429_RETRIES", "2"))
_HOST_LAST_FETCH: dict = {}
_HOST_LAST_LOCK = threading.Lock()


def _politeness_wait(url: str) -> None:
    """Space requests to the same host at least _WEB_FETCH_HOST_MIN_INTERVAL apart.

    Research fetches a round's URLs concurrently; without spacing, three
    Wikipedia pages in one round trip Wikimedia's rate limit and all three
    429. Spacing is per host, so unrelated sites still fetch in parallel.
    """
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return
    if not host or _WEB_FETCH_HOST_MIN_INTERVAL <= 0:
        return
    while True:
        with _HOST_LAST_LOCK:
            now = time.monotonic()
            wait = _WEB_FETCH_HOST_MIN_INTERVAL - (now - _HOST_LAST_FETCH.get(host, 0.0))
            if wait <= 0:
                _HOST_LAST_FETCH[host] = now
                return
        time.sleep(min(wait, _WEB_FETCH_HOST_MIN_INTERVAL))
''',
        "_politeness_wait",
    )
    changed |= c

    src, c = patch(
        src,
        '''        response = _get_public_url(url, headers=headers, timeout=timeout,
                                   max_bytes=effective_cap)

        if response.status_code == 429:
            raise RateLimitError(f"Rate limit hit for {url} (attempt {retry_attempt})")

        response.raise_for_status()
''',
        '''        _throttle_attempt = 0
        while True:
            _politeness_wait(url)
            response = _get_public_url(url, headers=headers, timeout=timeout,
                                       max_bytes=effective_cap)
            if response.status_code != 429:
                break
            if _throttle_attempt >= _WEB_FETCH_429_RETRIES:
                raise RateLimitError(
                    f"Rate limit hit for {url} (attempt {retry_attempt}, "
                    f"{_throttle_attempt} retries)"
                )
            _retry_after = response.headers.get("retry-after")
            try:
                _delay = float(_retry_after) if _retry_after else 0.0
            except (TypeError, ValueError):
                _delay = 0.0
            _delay = min(max(_delay, 3.0 * (_throttle_attempt + 1)), 12.0)
            logger.warning("HTTP 429 for %s; retrying in %.1fs", url, _delay)
            time.sleep(_delay)
            _throttle_attempt += 1

        response.raise_for_status()
''',
        "_throttle_attempt",
    )
    changed |= c

    if changed:
        if not os.path.exists(P + ".bak-dr"):
            shutil.copy2(P, P + ".bak-dr")
        open(P, "w", encoding="utf-8").write(src)
        print("patched:", P)
    else:
        print("skip (already patched):", P)


if __name__ == "__main__":
    main()
