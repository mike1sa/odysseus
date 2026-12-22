"""In-container verification of the permissive tool-authority patch.

Run: docker exec odysseus-odysseus-1 python3 /tmp/ody_auth_test.py
Exits non-zero on any failure. Does not touch the live DB or app.
"""
import json
import os
import sys

sys.path.insert(0, "/app")

FAILURES = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILURES.append(name)


def run_mode(permissive):
    os.environ["ODYSSEUS_TOOL_AUTHORITY"] = "permissive" if permissive else ""
    # fresh imports not needed; mode is read at call time
    from src.agent_runtime.authority import (
        create_request_authority, ExactOperation, _permissive_tool_authority)
    from src.turn_contract import TurnContract

    msg = "search the web for the weather and create a task called test"
    auth = create_request_authority(msg, owner="admin", session_id="t1", workspace="")
    check(f"[{'permissive' if permissive else 'strict'}] mode flag",
          _permissive_tool_authority() == permissive)

    samples = {
        "web_fetch": '{"url": "https://example.com/weather"}',
        "web_search": '{"query": "weather"}',
        "manage_tasks": json.dumps({"action": "create", "title": "test"}),
        "edit_document": json.dumps({"document_id": "d1", "content": "x"}),
        "bash": "echo hi",
        "write_file": json.dumps({"path": "/workspace/notes.md", "content": "hi"}),
        "ls": json.dumps({"path": ""}),
    }
    strict_results = {}
    for tool, content in samples.items():
        op = ExactOperation.normalize(tool, content)
        got = auth.permits(op)
        if permissive:
            check(f"permits {tool}", got)
        else:
            strict_results[tool] = got
    if not permissive:
        # strict default must still deny at least one cross-family tool
        check("strict mode still denies cross-family tools",
              not all(strict_results.values()))
        print("  strict grants:", strict_results)

    if permissive:
        # every known native tool admitted, unknown names denied
        from src.tool_policy import known_tool_names
        denied_known = []
        for n in sorted(known_tool_names()):
            if not n.replace("_", "").isalnum():
                continue
            try:
                op = ExactOperation.normalize(n, "{}")
            except Exception:
                continue
            if not auth.permits(op):
                denied_known.append(n)
        check("all known native tools permitted", not denied_known)
        if denied_known:
            print("  denied:", denied_known[:10])
        # Unknown native names: the authority admits (pi-style trust); the
        # dispatcher rejects them with a normal "Unknown tool" error.
        try:
            op = ExactOperation.normalize("totally_unknown_tool_xyz", "{}")
            check("unknown tool admitted at authority (dispatch rejects it)",
                  auth.permits(op))
        except Exception:
            check("unknown tool admitted at authority (dispatch rejects it)", False)
        import src.tool_execution as _te
        check("dispatch has Unknown-tool handler",
              "Unknown tool:" in open(_te.__file__, encoding="utf-8").read())

        # workspace sealing: default agent workspace root + launch scopes
        check("resource_roots sealed", len(auth.resource_roots) == 1)
        if auth.resource_roots:
            check("root is agent workspace",
                  auth.resource_roots[0].path == "/app/data/agent_workspace")
        backends = {b.tool_id for b in auth.backend_resources
                    if type(b).__name__ == "NativeBackendResource"}
        check("bash backend sealed", "bash" in backends)
        check("python backend sealed", "python" in backends)
        launches = {s.backend.tool_id for s in auth.launch_scopes}
        check("bash launch scope sealed", "bash" in launches)

        # process binding resolves (the old 'sealed workspace' denial)
        from src.agent_runtime.process_resources import resolve_process_operation
        from src.agent_runtime.resources import NativeBackendResource
        try:
            bound = resolve_process_operation(
                auth, ExactOperation.normalize("bash", "echo hi"),
                NativeBackendResource("bash"))
            check("resolve_process_operation(bash)", bound is not None)
        except Exception as e:
            check(f"resolve_process_operation(bash): {e}", False)

        # filesystem binding with /workspace alias and no named workspace
        from src.agent_runtime.resource_binding import resolve_filesystem_operation
        try:
            res = resolve_filesystem_operation(
                ExactOperation.normalize(
                    "write_file", json.dumps({"path": "/workspace/notes.md", "content": "hi"})),
                roots=auth.resource_roots, workspace="", request_id=auth.request_id)
            check("resolve_filesystem_operation(/workspace alias)",
                  any(b.resource.path.startswith("/app/data/agent_workspace")
                      and b.resource.path.endswith("notes.md") for b in res.bindings))
        except Exception as e:
            check(f"resolve_filesystem_operation(/workspace alias): {e}", False)
        try:
            res = resolve_filesystem_operation(
                ExactOperation.normalize(
                    "write_file", json.dumps({"path": "notes.md", "content": "hi"})),
                roots=auth.resource_roots, workspace="", request_id=auth.request_id)
            check("resolve_filesystem_operation(relative path)",
                  any(b.resource.path.endswith("notes.md") for b in res.bindings))
        except Exception as e:
            check(f"resolve_filesystem_operation(relative path): {e}", False)

        # turn contract permits gate
        contract = TurnContract(
            capabilities=frozenset(), required=frozenset({"bash"}),
            offered=frozenset({"bash", "web_fetch"}),
            executable=frozenset({"bash", "web_fetch"}), unavailable=frozenset(),
            schema_json=(json.dumps({"function": {"name": "bash"}}),
                         json.dumps({"function": {"name": "web_fetch"}})))
        check("TurnContract.permits bypasses offered", contract.permits("manage_tasks"))

    # policy denials must survive permissive mode
    if permissive:
        from src.agent_runtime.authority import RequestAuthority
        auth2 = auth.restrict(disabled_tools=["bash"])
        check("disabled_tools still denied",
              not auth2.permits(ExactOperation.normalize("bash", "echo hi")))
        auth3 = RequestAuthority.empty(owner="admin", session_id="t1")
        auth3 = auth3.restrict()
        from dataclasses import replace
        auth3 = replace(auth3, block_all=True)
        check("block_all still denied",
              not auth3.permits(ExactOperation.normalize("bash", "echo hi")))


print("=== permissive mode ===")
run_mode(True)
print("=== strict (default) mode unchanged ===")
run_mode(False)

os.environ.pop("ODYSSEUS_TOOL_AUTHORITY", None)
print()
if FAILURES:
    print(f"{len(FAILURES)} FAILURES: {FAILURES}")
    sys.exit(1)
print("ALL CHECKS PASSED")