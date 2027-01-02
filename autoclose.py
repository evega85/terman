#!/usr/bin/env python3
"""TerMan's auto-close, run every minute by terman-autoclose.timer. Closes Claude and agy chats that are hidden AND that the
agent itself calls idle, after the time set in TerMan, or sooner (longest idle first) when the PC is short on memory.
Never: on screen, working, background job, question waiting, unsent text, a wake-up scheduled, pinned, plain terminals.
Closed chats are in TerMan's Reopen list, and under Sleeping on the phone. While trial_until is ahead it only reports."""
import json, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core

SOON = 120        # seconds idle before low memory may close it
PROJECTS = Path.home() / ".claude/projects"


def wakes(sid, now):
    """Does this chat have a wake-up or repeating check ahead? They die with the chat. Unknown counts as yes."""
    files = list(PROJECTS.glob(f"*/{sid}.jsonl")) if sid else []
    if not files:
        return True
    asked, jobs, wake = {}, {}, 0
    for f in files:
        for line in open(f, errors="replace"):
            if not any(w in line for w in ("Cron", "ScheduleWakeup", "nextFireAt", "scheduledFor", *asked)):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            res = d.get("toolUseResult")
            res = res if isinstance(res, dict) else {}
            if "scheduledFor" in res:
                wake = (res["scheduledFor"] or 0) / 1000
            if "nextFireAt" in res and res.get("id"):
                at = res["nextFireAt"] / 1000
                jobs[res["id"]] = at + (res.get("maxAgeMs") or 30 * 864e5) / 1000 if res.get("recurring") else at
            content = (d.get("message") or {}).get("content")
            for c in content if isinstance(content, list) else []:
                if c.get("type") == "tool_use" and c.get("name") == "CronDelete":
                    asked[c["id"]] = c["input"].get("id")
                elif c.get("type") == "tool_use" and c.get("name") == "ScheduleWakeup" and c["input"].get("stop"):
                    wake = 0
                elif c.get("type") == "tool_result" and c.get("tool_use_id") in asked and not c.get("is_error"):
                    jobs.pop(asked[c["tool_use_id"]], None)
    return any(t > now - 120 for t in [wake, *jobs.values()])      # a little late is still ahead


def may_close(t):
    return t["kind"] == "chat" and not t["shown"] and t["state"] == "idle" and not t["unsent"] and not t["keep"]


def key(t):
    return f"{t['name']} {t['pid']} {t['start']}"


def choose(ts, hidden, s, free, now):
    """[(chat, why)] to close now. hidden: {key: when first seen hidden}. Low memory ones come one at a time by the caller."""
    idle = sorted(((now - max(t["since"], t["used"], hidden.get(key(t), now)), t) for t in ts if may_close(t)), key=lambda x: -x[0])
    due = [(t, "idle") for age, t in idle if s["idle_min"] and age >= s["idle_min"] * 60]
    if s["low_mem"] and free < s["low_gb"] * 1e9:
        due += [(t, "memory") for age, t in idle if age >= SOON and t not in [d for d, _ in due]]
    return [(t, why) for t, why in due if t.get("agent") in ("agy", "hermes") or not wakes(t["sid"], now)]      # agy keeps no such list; Hermes wakes up in its own service


def free_memory():
    used, total = core.system_memory()
    return total - used


def tell(title, body):
    core.run("notify-send", "-a", "TerMan", "-i", str(core.HERE / "terman.svg"), title, body)


def main():
    now, s = time.time(), core.settings()
    old = core.load("auto.json", {})
    trial = s["trial_until"] > now
    ts = core.terminals(plain=False) if s["idle_min"] or s["low_mem"] else []
    hidden = {key(t): old.get("hidden", {}).get(key(t), now) for t in ts if not t["shown"]}
    told = {k: v for k, v in old.get("told", {}).items() if k in hidden}
    closed, would = [], []
    free = free_memory()
    for t, why in choose(ts, hidden, s, free, now):
        if why == "memory" and not trial and free_memory() > (s["low_gb"] + 1) * 1e9:
            break
        if trial:
            if told.get(key(t)) != why:
                told[key(t)] = why
                would.append((t, why))
            continue
        # look again right before closing: it may have been shown or used meanwhile
        fresh = next((x for x in core.terminals(plain=False) if key(x) == key(t)), None)
        if fresh and may_close(fresh) and fresh["since"] == t["since"] and core.close(fresh, asleep=True):
            closed.append((t, why))
            hidden.pop(key(t), None)
    core.save("auto.json", {"hidden": hidden, "told": told})
    for done, word in ((closed, "Closed"), (would, "Would have closed")):
        if not done:
            continue
        with open(core.STATE / "autoclose.log", "a") as f:
            for t, why in done:
                f.write(f"{time.strftime('%b %-d, %-I:%M %p')}: {word.lower()} “{t['title']}” ({'low memory' if why == 'memory' else 'idle'}, {t['mem'] / 1e6:.0f} MB)\n")
        names = ", ".join(t["title"] for t, _ in done[:4]) + (f" and {len(done) - 4} more" if len(done) > 4 else "")
        tell(f"{word} {len(done)} idle chat{'s' if len(done) > 1 else ''}, {sum(t['mem'] for t, _ in done) / 1e9:.1f} GB",
             names + (". Trial only, nothing was closed." if done is would else ". Reopen in TerMan."))


if __name__ == "__main__":
    main()
