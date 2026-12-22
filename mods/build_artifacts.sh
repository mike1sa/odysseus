#!/bin/sh
# Build the patch artifact set in /home/game/intel/odysseus-patches/
set -e
export DOCKER_HOST=unix:///run/docker.sock
C=odysseus-odysseus-1
D=/home/game/intel/odysseus-patches
mkdir -p "$D/patched" "$D/originals"

# patched files (local copies already edited)
cp "$D/work/src_agent_runtime_authority.py" "$D/patched/authority.py"
cp "$D/work/src_turn_contract.py" "$D/patched/turn_contract.py"
cp "$D/work/src_agent_runtime_resource_binding.py" "$D/patched/resource_binding.py"

# originals from container .bak files
docker cp $C:/app/src/agent_runtime/authority.py.bak-20261220 "$D/originals/authority.py"
docker cp $C:/app/src/turn_contract.py.bak-20261220 "$D/originals/turn_contract.py"
docker cp $C:/app/src/agent_runtime/resource_binding.py.bak-20261220 "$D/originals/resource_binding.py"

# unified diffs
cd "$D"
diff -u originals/authority.py patched/authority.py > authority.patch || true
diff -u originals/turn_contract.py patched/turn_contract.py > turn_contract.patch || true
diff -u originals/resource_binding.py patched/resource_binding.py > resource_binding.patch || true
wc -l *.patch

# tests
cp work/ody_auth_test.py tests_ody_auth_test.py
cp work/ody_e2e_test.py tests_ody_e2e_test.py
cp work/ody_e2e_followup.py tests_ody_e2e_followup.py
cp work/ody_e2e_web_bash.py tests_ody_e2e_web_bash.py
echo DONE