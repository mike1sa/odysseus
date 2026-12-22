import os, shutil, sys
P = "/app/routes/research/research_routes.py"
OLD = ('        # 0 = auto research capped at 20.\n'
       '        effective_max_rounds = body.max_rounds if body.max_rounds != 0 else 20\n')
NEW = ('        # 0 = auto research; the auto cap is tunable via research_auto_rounds.\n'
       '        if body.max_rounds != 0:\n'
       '            effective_max_rounds = body.max_rounds\n'
       '        else:\n'
       '            from src.settings import get_setting as _get_setting\n'
       '            try:\n'
       '                effective_max_rounds = int(_get_setting("research_auto_rounds", 20) or 20)\n'
       '            except (TypeError, ValueError):\n'
       '                effective_max_rounds = 20\n'
       '            effective_max_rounds = max(1, min(50, effective_max_rounds))\n')
s = open(P).read()
if "tunable via research_auto_rounds" in s:
    print("already patched"); sys.exit(0)
if OLD not in s:
    print("anchor missing"); sys.exit(1)
if not os.path.exists(P + ".bak-dr"):
    shutil.copy2(P, P + ".bak-dr")
open(P, "w").write(s.replace(OLD, NEW, 1))
print("patched auto-rounds block")
