#!/usr/bin/env python3
"""Expose container SSH config/key dirs to the bwrap-confined agent bash tool."""
p='/app/src/agent_tools/subprocess_tools.py'
s=open(p).read()
anchor = "    from src.tool_execution import _agent_subprocess_env\n    clean_env = _agent_subprocess_env() if env is None else dict(env)\n    return containment.agent_spec("
if "SSH bridge readonly extras" in s:
    print("chat_ssh_bridge: already patched")
else:
    if anchor not in s:
        raise SystemExit("chat_ssh_bridge: anchor not found")
    repl = ("    from src.tool_execution import _agent_subprocess_env\n"
            "    clean_env = _agent_subprocess_env() if env is None else dict(env)\n"
            "    # SSH bridge readonly extras: let the confined agent bash use the SSH fleet\n"
            "    for _ssh_dir in ('/app/.ssh-host', '/app/.ssh'):\n"
            "        if os.path.isdir(_ssh_dir) and _ssh_dir not in readonly:\n"
            "            readonly.append(_ssh_dir)\n"
            "    return containment.agent_spec(")
    s=s.replace(anchor, repl, 1)
    open(p,'w').write(s)
    print("chat_ssh_bridge: patched")
