#!/usr/bin/env python3
"""Honest UA for Wikimedia hosts.

Wikimedia returns 429 ("we suspect this request is automated") when a datacenter
IP claims a desktop-browser UA but presents a Python TLS fingerprint. Their
policy requires a descriptive bot UA. Spoofed Chrome UA stays for every other
host (some publishers gate on browser UAs). Idempotent.
"""
import os, shutil, sys

P = "/app/services/search/content.py"
MARK = "_user_agent_for"

HELPER = '''
# Wikimedia's robot policy (https://w.wiki/4wJS) requires a descriptive UA;
# a spoofed Chrome UA from a datacenter IP is flagged as automation (HTTP 429).
_WEB_FETCH_BOT_UA = os.environ.get(
    "WEB_FETCH_BOT_UA",
    "OdysseusResearchBot/1.0 (self-hosted research agent; "
    "+https://github.com/odysseus-dev/odysseus)",
)
_WIKIMEDIA_DOMAINS = (
    "wikipedia.org", "wikimedia.org", "wikidata.org", "wiktionary.org",
    "wikisource.org", "wikibooks.org", "wikinews.org", "wikiquote.org",
    "wikivoyage.org", "wikiversity.org", "wikimediafoundation.org",
)


def _user_agent_for(url: str) -> str:
    """Pick the outbound UA: honest bot UA for Wikimedia, browser UA elsewhere."""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return WEB_FETCH_USER_AGENT
    if any(host == d or host.endswith("." + d) for d in _WIKIMEDIA_DOMAINS):
        return _WEB_FETCH_BOT_UA
    return WEB_FETCH_USER_AGENT
'''

OLD_HDR = '''        headers = {
            "User-Agent": WEB_FETCH_USER_AGENT,
'''
NEW_HDR = '''        headers = {
            "User-Agent": _user_agent_for(url),
'''

def main():
    s = open(P, encoding="utf-8").read()
    if MARK in s and "_user_agent_for(url)" in s:
        print("skip (already patched):", P)
        return
    if OLD_HDR not in s:
        print("FAIL anchor (headers) missing"); sys.exit(1)
    if "_WEB_FETCH_BOT_UA" not in s:
        anchor = "_politeness_wait"
        idx = s.find("\ndef _politeness_wait")
        if idx < 0:
            print("FAIL anchor (_politeness_wait) missing"); sys.exit(1)
        s = s[:idx] + "\n" + HELPER + s[idx:]
    s = s.replace(OLD_HDR, NEW_HDR, 1)
    if not os.path.exists(P + ".bak-dr"):
        shutil.copy2(P, P + ".bak-dr")
    open(P, "w", encoding="utf-8").write(s)
    print("patched:", P)

if __name__ == "__main__":
    main()
