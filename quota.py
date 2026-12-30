"""How much of each agent's plan is left: Claude Code, Codex, agy. No window, and it never reads a sign-in.
Codex notes its limits in its own chat files. Claude and agy are asked through their own programs (claude /usage, agy usage), which costs no quota.
TERMAN_QUOTA=off (the tests) or "quota": false in settings.json turns it off."""
import json, os, shutil, sys, time
from datetime import datetime
from pathlib import Path

import core

EVERY = 600       # seconds between two looks
CLAUDE, CODEX = Path.home() / ".claude.json", Path.home() / ".codex/sessions"
ASK_CLAUDE = ("claude", "-p", "/usage", "--output-format", "json", "--no-session-persistence", "--strict-mcp-config", "--settings", '{"disableAllHooks": true}')
ASK_AGY = ("agy", "usage", "--output-format", "json")


def when(text):
    """Seconds since 1970 from 2026-01-31T12:00:00Z, 0 if there is none."""
    try:
        return datetime.fromisoformat(text).timestamp()
    except (TypeError, ValueError):
        return 0


def part(name, left, resets):
    return dict(name=name, left=min(max(float(left), 0), 100), resets=resets or 0)


def claude(d):
    """From ~/.claude.json, where Claude Code keeps the last figures it got. (parts, when it got them)"""
    d = d.get("cachedUsageUtilization") or {}
    u, out = d.get("utilization") or {}, []
    for key, name in (("five_hour", "5 hours"), ("seven_day", "Week")):
        w = u.get(key) or {}
        used = w.get("utilization_precise", w.get("utilization"))
        if used is not None:
            out.append(part(name, 100 - used, when(w.get("resets_at"))))
    return out, d.get("fetchedAtMs", 0) / 1000


def codex(lines):
    """The newest limits in the lines of one Codex chat file."""
    for l in reversed(lines):
        if '"rate_limits"' not in l:
            continue
        try:
            d = json.loads(l)
            limits, out = d["payload"]["rate_limits"], []
            for key in ("primary", "secondary"):
                w = limits.get(key)
                if w:
                    hours = w["window_minutes"] / 60
                    out.append(part("Week" if hours == 168 else f"{hours:g} hours", 100 - w["used_percent"], w.get("resets_at")))
            if out:
                return out, when(d.get("timestamp"))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return [], 0


def agy(d):
    out = []
    for g in d["command"]["data"]["groups"]:
        for b in g["buckets"]:
            span = {"weekly": "Week", "5h": "5 hours"}.get(b.get("window"), b["name"])
            out.append({**part(span, 100 * b["remaining_fraction"], when(b.get("reset_time"))), "group": g["name"]})
    return out


def tail(path, size=400_000):
    with open(path, "rb") as f:
        f.seek(max(path.stat().st_size - size, 0))
        return f.read().decode(errors="replace").splitlines()


def ask(*cmd):
    core.STATE.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDECODE", "TMUX"))}
    r = core.subprocess.run(cmd, capture_output=True, text=True, timeout=60, env=env, cwd=core.STATE, stdin=core.subprocess.DEVNULL)
    return json.loads(r.stdout)


def look(old, now):
    """{agent: {at, parts}} for the agents on this computer. One that does not answer keeps its old figures, with their old time."""
    out = {}
    for name in ("claude", "codex", "agy"):
        if not shutil.which(name):
            continue
        got = ([], 0)
        try:
            if name == "claude":
                got = claude(json.loads(CLAUDE.read_text()))
                if now - got[1] > EVERY / 2:
                    ask(*ASK_CLAUDE)       # it writes the new figures into the same file
                    got = claude(json.loads(CLAUDE.read_text()))
            elif name == "codex":
                for f in sorted(CODEX.glob("*/*/*/*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)[:5]:
                    got = codex(tail(f))
                    if got[0]:
                        break
            else:
                got = agy(ask(*ASK_AGY)), now
        except (OSError, ValueError, KeyError, TypeError, AttributeError, core.subprocess.SubprocessError) as e:
            print(f"terman: no quota from {name}: {e!r}", file=sys.stderr)
        if got[0]:
            out[name] = dict(at=got[1], parts=got[0])
        elif name in old:
            out[name] = old[name]
    return out


def on():
    return os.environ.get("TERMAN_QUOTA") != "off" and core.load("settings.json", {}).get("quota", True)


def get():
    """The saved figures, looked up again when they are older than EVERY."""
    saved, now = core.load("quota.json", {}), time.time()
    if now - saved.get("looked", 0) > EVERY:
        saved = dict(looked=now, agents=look(saved.get("agents", {}), now))
        core.save("quota.json", saved)
    return saved["agents"]


def current(p, now):
    """A window whose reset time has passed is full again."""
    return {**p, "left": 100.0, "resets": 0} if 0 < p["resets"] <= now else p


def tightest(name, parts, now):
    """The part that runs out first. For agy only Gemini's own, the one its chats use by default."""
    parts = [current(p, now) for p in parts]
    return min([p for p in parts if name != "agy" or "Gemini" in p.get("group", "")] or parts, key=lambda p: p["left"])


def clock(t, now):
    return core.clock(t) if abs(t - now) < 72000 else time.strftime("%a ", time.localtime(t)) + core.clock(t) if abs(t - now) < 6 * 86400 else time.strftime("%b %-d", time.localtime(t))


if __name__ == "__main__":
    print(json.dumps(look({}, time.time()), indent=1))
