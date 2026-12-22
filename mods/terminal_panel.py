#!/usr/bin/env python3
"""terminal_panel.py — idempotent patches for the native terminal panel + tool.

Runs INSIDE the odysseus container (called by apply.sh). Patches:
  * src/tool_parsing.py   — open_terminal alias + content serializer
  * src/tool_schemas.py   — open_terminal schema, ui_control fields, serializer
  * src/tool_index.py     — model-facing description
  * src/ai_interaction.py — open_terminal UI action + payload
  * static/js/chatStream.js — dispatch the open_terminal UI event
  * data/settings.json    — research/task/utility model slots default to the
                            pinned local model when empty

Every anchor is checked; a missing anchor prints a WARN and leaves the file
untouched so a future upstream refactor is visible instead of silent.
"""
import json
import os
import shutil
import sys

APP = "/app"
MARK = "open_terminal"

RESULTS = []


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def write(path, text):
    tmp = path + ".tmp-terminal"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    shutil.copymode(path, tmp)
    os.replace(tmp, path)


def patch(path, anchors, label):
    """anchors: list of (old, new). Applied only if new not already present."""
    full = os.path.join(APP, path)
    try:
        text = read(full)
    except OSError as exc:
        RESULTS.append(f"WARN {label}: cannot read {path}: {exc}")
        return
    orig = text
    for old, new in anchors:
        if new in text:
            continue
        if old not in text:
            RESULTS.append(f"WARN {label}: anchor not found in {path}")
            continue
        text = text.replace(old, new, 1)
    if text != orig:
        write(full, text)
        RESULTS.append(f"patched {path}")
    else:
        RESULTS.append(f"ok (already) {path}")


# ── tool_parsing.py ───────────────────────────────────────────────────────
PARSING_ALIAS_OLD = '''    "ui_control": "ui_control",
    "ui": "ui_control",
    "control": "ui_control",'''
PARSING_ALIAS_NEW = '''    "ui_control": "ui_control",
    "ui": "ui_control",
    "control": "ui_control",
    "open_terminal": "ui_control",
    "terminal": "ui_control",
    "open_console": "ui_control",'''

PARSING_SER_OLD = '''    elif tool_type == "ui_control":
        action = args.get("action", "")
        name_arg = args.get("name", "")
        value = args.get("value", "")
        if action == "open_panel":
            content = f"open_panel {name_arg or value}"
        elif action == "toggle":
            content = f"toggle {name_arg} {value}"
        else:
            content = action'''
PARSING_SER_NEW = '''    elif tool_type == "ui_control":
        action = args.get("action", "")
        name_arg = args.get("name", "")
        value = args.get("value", "")
        if action == "open_terminal":
            content = json.dumps({
                "action": "open_terminal",
                "host": args.get("host", ""),
                "command": args.get("command", ""),
                "title": args.get("title", ""),
            })
        elif action == "open_panel":
            content = f"open_panel {name_arg or value}"
        elif action == "toggle":
            content = f"toggle {name_arg} {value}"
        else:
            content = action'''

# ── tool_schemas.py ───────────────────────────────────────────────────────
SCHEMA_UI_FIELDS_OLD = '''                    "value": {"type": "string", "description": "Value: on/off for toggle, agent/chat for set_mode, model name for switch_model, theme name for set_theme, or folder for open_email_reply"},'''
SCHEMA_UI_FIELDS_NEW = '''                    "value": {"type": "string", "description": "Value: on/off for toggle, agent/chat for set_mode, model name for switch_model, theme name for set_theme, or folder for open_email_reply"},
                    "host": {"type": "string", "description": "For open_terminal: SSH alias to connect to (e.g. omarchy-3, nixos). Omit for a local terminal in the terminal container."},
                    "command": {"type": "string", "description": "For open_terminal: command to type into the opened terminal before you see it (e.g. \\"herdr\\" or \\"pi\\"). When host is set this runs there over ssh; one line only."},
                    "title": {"type": "string", "description": "For open_terminal: window title (optional)."},'''

SCHEMA_ENUM_OLD = '''"enum": ["toggle", "open_panel", "open_email_reply", "set_mode", "switch_model", "set_theme", "create_theme", "get_theme", "get_toggles"],'''
SCHEMA_ENUM_NEW = '''"enum": ["toggle", "open_panel", "open_terminal", "open_email_reply", "set_mode", "switch_model", "set_theme", "create_theme", "get_theme", "get_toggles"],'''

SCHEMA_UI_DESC_OLD = '''"Control the user interface. Actions: toggle (turn tools on/off), open_panel'''
SCHEMA_UI_DESC_NEW = '''"Control the user interface. Actions: toggle (turn tools on/off), open_terminal (open the native floating terminal window; optional host=SSH alias, command=startup command such as herdr or pi, title), open_panel'''

SCHEMA_NEW_TOOL_OLD = '''    {
        "type": "function",
        "function": {
            "name": "ask_user",'''
SCHEMA_NEW_TOOL_NEW = '''    {
        "type": "function",
        "function": {
            "name": "open_terminal",
            "description": "Open the native floating terminal window. Use when the user asks to open a terminal/console, start a workspace on a remote host, bring up herdr/pi interactively, or says 'use nixos' / 'use omarchy' / 'use legion' to switch to that host (opens an ssh session already connected). Optionally SSH into a fleet host and type a startup command. This only opens the pane and starts the command; it does not manage herdr workspaces itself.",
            "parameters": {
                "type": "object",
                "properties": {
                    "host": {"type": "string", "description": "SSH alias to connect to, e.g. omarchy-3 or nixos. Omit for a local terminal."},
                    "command": {"type": "string", "description": "Startup command typed into the terminal, e.g. \\"herdr\\" or \\"pi\\". One line. If host is set it runs there over ssh."},
                    "title": {"type": "string", "description": "Optional window title."}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "ask_user",'''

SCHEMA_SER_OLD = '''    elif tool_type == "ui_control":
        action = args.get("action", "")
        name = args.get("name", "")
        value = args.get("value", "")
        if action == "toggle":'''
SCHEMA_SER_NEW = '''    elif tool_type == "ui_control":
        action = args.get("action", "")
        name = args.get("name", "")
        value = args.get("value", "")
        if action == "open_terminal":
            content = json.dumps({
                "action": "open_terminal",
                "host": args.get("host", ""),
                "command": args.get("command", ""),
                "title": args.get("title", ""),
            })
        elif action == "toggle":'''

SCHEMA_NORMALIZE_OLD = '''    normalized = _repair_function_arg_aliases(tool_type, dict(args))
    normalized = _normalize_function_args_for_schema(name, tool_type, normalized)
    return tool_type, normalized'''
SCHEMA_NORMALIZE_NEW = '''    normalized = _repair_function_arg_aliases(tool_type, dict(args))
    if name == "open_terminal" and not str(normalized.get("action") or "").strip():
        # The dedicated open_terminal schema has no action field; carry it over
        # to the ui_control contract the executor uses.
        if normalized.get("alias"):
            normalized.pop("alias", None)
        normalized["action"] = "open_terminal"
    normalized = _normalize_function_args_for_schema(name, tool_type, normalized)
    return tool_type, normalized'''

# ── tool_index.py ─────────────────────────────────────────────────────────
INDEX_OLD = '''    "ui_control": "Control the UI and toggle tools on/off.'''
INDEX_NEW = '''    "open_terminal": "Open the native floating terminal window, optionally SSH'd into a fleet host (omarchy-3, nixos, legion, nanas) and running a startup command such as herdr or pi. Use for 'open a terminal', 'start a workspace on omarchy', 'pop up a terminal with herdr', and bare host switches like 'use nixos', 'use omarchy', 'use legion' (opens an already-connected ssh session). The command is typed into the shared tmux session; herdr workspace creation is the command's job, not the tool's. Equivalent to ui_control action=open_terminal.",
    "ui_control": "Control the UI and toggle tools on/off.'''

# ── ai_interaction.py ─────────────────────────────────────────────────────
AI_IMPORT_OLD = "import re\nimport uuid"
AI_IMPORT_NEW = "import re\nimport shlex\nimport uuid"

AI_HELPER_OLD = '''async def do_ui_control(content: str, session_id: Optional[str] = None, owner: Optional[str] = None) -> Dict:
    """Control frontend UI: toggle settings, switch model, change theme.'''
AI_HELPER_NEW = '''_TERM_HOST_RE = re.compile(r"^[A-Za-z0-9._@-]{1,120}$")
_TERM_ALIASES = {
    "omarchy": "omarchy-3", "omarchy3": "omarchy-3", "omarchy-3": "omarchy-3",
    "host": "omarchy-3",
    "nixos": "nixos",
    "legion": "legion", "pop-os": "legion", "popos": "legion",
    "nanas": "nanas",
    "cf33": "cf33",
    "truenas": "truenas", "truenas_admin": "truenas",
    "artix_zima": "artix_zima",
    "driva": "driva",
}


def _terminal_aliases() -> Dict[str, str]:
    """Fleet aliases from the container ssh config, plus friendly spellings."""
    aliases = dict(_TERM_ALIASES)
    try:
        with open("/app/.ssh/config", "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                bits = line.split()
                if len(bits) >= 2 and bits[0].lower() == "host":
                    for name in bits[1:]:
                        if name != "*" and _TERM_HOST_RE.match(name):
                            aliases.setdefault(name.lower(), name)
    except OSError:
        pass
    return aliases


def _resolve_terminal_host(host: str) -> str:
    host = (host or "").strip()
    if not host:
        return ""
    aliases = _terminal_aliases()
    return aliases.get(host.lower(), host)


async def _terminal_reachable(host: str, timeout: int = 6) -> Tuple[bool, str]:
    """Non-interactive ssh probe so the pane never opens onto a dead host."""
    ssh = "/usr/bin/ssh"
    try:
        proc = await asyncio.create_subprocess_exec(
            ssh, "-F", "/app/.ssh/config",
            "-o", "BatchMode=yes", "-o", "ConnectTimeout=4",
            "-o", "StrictHostKeyChecking=accept-new",
            host, "true",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            return False, "ssh timed out"
        if proc.returncode == 0:
            return True, ""
        detail = (err or b"").decode("utf-8", "replace").strip().splitlines()
        return False, (detail[-1] if detail else "ssh failed")[:200]
    except Exception as exc:
        return False, str(exc)[:200]


async def _open_terminal_payload(host: str = "", command: str = "", title: str = "") -> Dict:
    """Build the UI event that opens the native terminal window.

    host:    fleet alias (omarchy/nixos/legion/...). Friendly spellings are
             normalized (omarchy -> omarchy-3) and the host is probed with a
             non-interactive ssh before the pane opens.
    command: startup command typed into the terminal. When host is set it runs
             on that host via `ssh -t`; otherwise in the terminal container.
    """
    host = _resolve_terminal_host(host)
    command = " ".join(str(command or "").split())
    title = str(title or "").strip()[:80]
    if host and not _TERM_HOST_RE.match(host):
        return {"error": f"Invalid host alias '{host}'. Use a fleet alias like omarchy-3 or nixos."}
    if host:
        ok, detail = await _terminal_reachable(host)
        if not ok:
            return {"error": (f"Cannot reach '{host}' over ssh: {detail}. "
                              "The terminal was not opened. Check the host is up and the alias exists in /app/.ssh/config.")}
    if not command and host:
        command = f"ssh {host}"
    elif host and command:
        command = f"ssh -t {host} {shlex.quote(command)}"
    payload = {
        "ui_event": "open_terminal",
        "host": host,
        "command": command,
        "title": title or ("Terminal \u00b7 " + host if host else "Terminal"),
        "results": ("Opening terminal connected to " + host if host else "Opening terminal")
                   + (f" running `{command}`" if command and host else ""),
    }
    return payload


async def do_ui_control(content: str, session_id: Optional[str] = None, owner: Optional[str] = None) -> Dict:
    """Control frontend UI: toggle settings, switch model, change theme.'''

AI_IMPORT_OLD = "import re\nimport uuid"
AI_IMPORT_NEW = "import re\nimport shlex\nimport uuid"

AI_JSON_OLD = '''        if not isinstance(theme_args, dict) or theme_args.get('action') != 'create_theme':
            return {"error": "Structured UI action must be create_theme."}
        lines = ['create_theme']'''
AI_JSON_NEW = '''        if not isinstance(theme_args, dict) or theme_args.get('action') not in ('create_theme', 'open_terminal'):
            return {"error": "Structured UI action must be create_theme or open_terminal."}
        if theme_args.get('action') == 'open_terminal':
            return await _open_terminal_payload(
                theme_args.get('host', ''),
                theme_args.get('command', ''),
                theme_args.get('title', ''),
            )
        lines = ['create_theme']'''

AI_TEXT_OLD = '''    parts = lines[0].strip().split(None, 2)
    action = parts[0].lower()

    if action == "toggle":'''
AI_TEXT_NEW = '''    parts = lines[0].strip().split(None, 2)
    action = parts[0].lower()

    if action == "open_terminal":
        # Text form: open_terminal <host> [| command]
        rest = lines[0].strip()[len("open_terminal"):].strip()
        if "|" in rest:
            host_part, command_part = rest.split("|", 1)
        else:
            host_part, command_part = rest, ""
        return await _open_terminal_payload(host_part.strip(), command_part.strip())

    if action == "toggle":'''

# ── chatStream.js ─────────────────────────────────────────────────────────
STREAM_OLD = '''    } else if (uiEvent === 'open_email_reply' || uiData.ui_event === 'open_email_reply') {'''
STREAM_NEW = '''    } else if (uiEvent === 'open_terminal' || uiData.ui_event === 'open_terminal') {
      try {
        if (window.odyTerminal && window.odyTerminal.open) {
          window.odyTerminal.open({
            host: uiData.host || '',
            command: uiData.command || '',
            title: uiData.title || ''
          });
        }
      } catch (err) { console.warn('open_terminal failed', err); }

    } else if (uiEvent === 'open_email_reply' || uiData.ui_event === 'open_email_reply') {'''


def canonicalize_ai():
    """Collapse any earlier/duplicate helper insertions into one async version."""
    full = os.path.join(APP, "src/ai_interaction.py")
    text = read(full)
    canonical = text.count("_TERM_HOST_RE = re.compile") == 1 and "async def _open_terminal_payload" in text
    if canonical:
        fixed = text.replace("return _open_terminal_payload(", "return await _open_terminal_payload(")
        if fixed != text:
            write(full, fixed)
            RESULTS.append("fixed await calls in ai_interaction")
        else:
            RESULTS.append("ok (already) ai_interaction helper")
        return
    start = text.find("_TERM_HOST_RE = re.compile")
    end = text.find("async def do_ui_control(")
    if start < 0 or end < 0 or end < start:
        RESULTS.append("WARN ai_interaction: canonical repair anchors not found")
        return
    helper = AI_HELPER_NEW.split("async def do_ui_control(", 1)[0].rstrip() + "\n\n\n"
    text = text[:start] + helper + text[end:]
    text = text.replace("return _open_terminal_payload(", "return await _open_terminal_payload(")
    write(full, text)
    RESULTS.append("canonicalized ai_interaction helper (single async version)")


def pin_model_slots():
    settings_path = os.path.join(APP, "data/settings.json")
    try:
        with open(settings_path, "r", encoding="utf-8") as fh:
            settings = json.load(fh)
        ep = str(settings.get("default_endpoint_id") or "").strip()
        model = str(settings.get("default_model") or "").strip()
        if not (ep and model):
            RESULTS.append("WARN settings: default_endpoint_id/default_model empty; left alone")
            return
        changed = []
        for prefix in ("research", "task", "utility"):
            ep_key = prefix + "_endpoint_id"
            model_key = prefix + "_model"
            if not str(settings.get(ep_key) or "").strip():
                settings[ep_key] = ep
                changed.append(ep_key)
            if not str(settings.get(model_key) or "").strip():
                settings[model_key] = model
                changed.append(model_key)
        if changed:
            backup = settings_path + ".bak-terminal"
            if not os.path.exists(backup):
                shutil.copy2(settings_path, backup)
            with open(settings_path, "w", encoding="utf-8") as fh:
                json.dump(settings, fh, indent=2, ensure_ascii=False)
            RESULTS.append("settings pinned research/task/utility: " + ", ".join(changed))
        else:
            RESULTS.append("settings already pinned: %s / %s" % (ep, model))
    except Exception as exc:  # noqa: BLE001
        RESULTS.append(f"WARN settings patch failed: {exc}")


def main():
    patch("src/tool_parsing.py", [
        (PARSING_ALIAS_OLD, PARSING_ALIAS_NEW),
        (PARSING_SER_OLD, PARSING_SER_NEW),
    ], "tool_parsing")

    patch("src/tool_schemas.py", [
        (SCHEMA_UI_FIELDS_OLD, SCHEMA_UI_FIELDS_NEW),
        (SCHEMA_ENUM_OLD, SCHEMA_ENUM_NEW),
        (SCHEMA_UI_DESC_OLD, SCHEMA_UI_DESC_NEW),
        (SCHEMA_NEW_TOOL_OLD, SCHEMA_NEW_TOOL_NEW),
        (SCHEMA_SER_OLD, SCHEMA_SER_NEW),
        (SCHEMA_NORMALIZE_OLD, SCHEMA_NORMALIZE_NEW),
    ], "tool_schemas")

    patch("src/tool_index.py", [(INDEX_OLD, INDEX_NEW)], "tool_index")
    patch("src/ai_interaction.py", [
        (AI_IMPORT_OLD, AI_IMPORT_NEW),
        (AI_HELPER_OLD, AI_HELPER_NEW),
        (AI_JSON_OLD, AI_JSON_NEW),
        (AI_TEXT_OLD, AI_TEXT_NEW),
    ], "ai_interaction")
    patch("static/js/chatStream.js", [(STREAM_OLD, STREAM_NEW)], "chatStream")

    canonicalize_ai()
    pin_model_slots()

    for line in RESULTS:
        print(line)
    if any(line.startswith("WARN") for line in RESULTS):
        sys.exit(0)


if __name__ == "__main__":
    main()
