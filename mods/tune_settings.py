import json, shutil, sys, os
P = "/app/data/settings.json"
if not os.path.exists(P + ".bak-dr"):
    shutil.copy2(P, P + ".bak-dr")
d = json.load(open(P))
want = {
    "research_extraction_concurrency": 8,
    "research_max_time_seconds": 900,
    "research_auto_rounds": 20,
    "search_result_count": 8,
}
for k, v in want.items():
    old = d.get(k, "<unset>")
    d[k] = v
    print(f"{k}: {old} -> {v}")
json.dump(d, open(P, "w"), indent=2, ensure_ascii=False)
print("settings.json written")
