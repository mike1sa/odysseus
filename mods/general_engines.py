#!/usr/bin/env python3
"""Point the default SearXNG general-engine allowlist at working engines.

This instance's google/ddg keys are rate-limited/suspended and its brave engine
returns cloaked `http:///go/v1/...` links. google cse + bing return clean URLs.
Override at runtime with SEARXNG_GENERAL_ENGINES. Idempotent.
"""
import os, shutil, sys

P = "/app/services/search/providers.py"
OLD = '_GENERAL_ENGINES = os.environ.get("SEARXNG_GENERAL_ENGINES", "google,brave,duckduckgo")'
NEW = '_GENERAL_ENGINES = os.environ.get("SEARXNG_GENERAL_ENGINES", "google cse,bing,duckduckgo")'

s = open(P, encoding="utf-8").read()
if NEW in s:
    print("skip (already patched):", P)
    sys.exit(0)
if OLD not in s:
    print("FAIL anchor missing in", P)
    sys.exit(1)
if not os.path.exists(P + ".bak-dr"):
    shutil.copy2(P, P + ".bak-dr")
open(P, "w", encoding="utf-8").write(s.replace(OLD, NEW, 1))
print("patched:", P)
