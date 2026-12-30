#!/usr/bin/env python3
"""Install (or 'off' to remove) the marks of agent-mark.sh for Claude Code, agy, OpenCode and Hermes. Safe to run again."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
here = Path(__file__).resolve().parent
script, off, home = f"{here}/agent-mark.sh", sys.argv[1:] == ["off"], Path.home()

def write(path, data):
    if off and not path.exists(): return
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if path.exists():
        if json.loads(path.read_text()) == data: return
        shutil.copy2(path, f"{path}.before-{time.strftime('%F-%H%M%S')}")
    tmp = Path(f"{path}.new"); tmp.write_text(text); tmp.chmod(0o600); tmp.replace(path)

# Claude Code: drop our old entries, then add them; every other hook stays as it is
path = home / ".claude/settings.json"
data = json.loads(path.read_text()) if path.exists() else {}
hooks = data.setdefault("hooks", {})
for name in list(hooks):
    hooks[name] = [g for g in hooks[name] if not any("agent-mark.sh" in h.get("command", "") for h in g.get("hooks", []))]
    if not hooks[name]: del hooks[name]
if not off:
    for name, matcher, event in [("SessionStart", None, "SessionStart"), ("UserPromptSubmit", None, "UserPromptSubmit"),
            ("PreToolUse", "AskUserQuestion|ExitPlanMode", "PreToolUse"), ("PermissionRequest", None, "PermissionRequest"),
            ("Notification", "permission_prompt|agent_needs_input|elicitation_dialog", "Notification"), ("Notification", "idle_prompt", "Idle"),
            ("PostToolUse", None, "PostToolUse"), ("Stop", None, "Stop"), ("StopFailure", None, "StopFailure"), ("SessionEnd", None, "SessionEnd")]:
        hooks.setdefault(name, []).append({**({"matcher": matcher} if matcher else {}),
            "hooks": [{"type": "command", "command": f'"{script}" claude {event}', "timeout": 5}]})
write(path, data)

# agy
path = home / ".gemini/config/hooks.json"
data = json.loads(path.read_text()) if path.exists() else {}
data.pop("agent-mark", None)
if not off:
    data["agent-mark"] = {e: [{"type": "command", "command": f'"{script}" agy {e}', "timeout": 5}] for e in ("PreInvocation", "Stop")}
write(path, data)

# OpenCode, if it is there: a link to our plugin folder
path = home / ".config/opencode/plugins/terman-marks"
if path.is_symlink(): path.unlink()
if not off and path.parent.parent.is_dir() and not path.exists():
    path.parent.mkdir(exist_ok=True); path.symlink_to(here / "opencode")

# Hermes Agent, if it is there: a link in the profile that plain `hermes` opens. Hermes loads plugins when its gateway starts
root = home / ".hermes"
if (root / "config.yaml").exists() and shutil.which("hermes"):
    active = root / "active_profile"
    name = active.read_text().strip() if active.exists() else ""
    if name not in ("", "default"): root = root / "profiles" / name
    path = root / "plugins/terman-marks"
    run = lambda what: subprocess.run(["hermes", "plugins", what, "terman-marks"], env={**os.environ, "HERMES_HOME": str(root)}, capture_output=True, text=True)
    if off and path.is_symlink(): run("disable"); path.unlink()
    if not off and not path.exists():
        path.parent.mkdir(exist_ok=True); path.symlink_to(here / "hermes")
    if not off and (done := run("enable")).returncode: print("Hermes did not take the marks:", (done.stderr or done.stdout).strip())

# tmux: the running server now; tmux.conf covers later starts
fmt = next(l for l in (here / "../tmux.conf").read_text().splitlines() if l.startswith("set -g set-titles-string")).split("'")[1]
for args in (["-gu", "set-titles"], ["-gu", "set-titles-string"]) if off else (["-g", "set-titles", "on"], ["-g", "set-titles-string", fmt]):
    subprocess.run(["tmux", "set-option", *args], stderr=subprocess.DEVNULL)
print("Marks removed." if off else "Marks are on for new chats.")
