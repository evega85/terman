# auto-close rules, with made-up chats and transcripts; nothing real is touched
import json, os, sys, tempfile, time
from pathlib import Path
W = Path(tempfile.mkdtemp()); os.environ["TERMAN_STATE"] = str(W / "state")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, autoclose as a
a.PROJECTS = W; (W / "p").mkdir(); now = time.time(); bad = 0
def ok(c, what):
    global bad
    bad += not c; print("ok  " if c else "FAIL", what)
def script(sid, *lines): (W / "p" / f"{sid}.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
def chat(name, idle_min=180, **k):
    if not (W / "p" / f"{name}.jsonl").exists(): script(name, {"type": "user"})
    return {**dict(name=name, title=name, kind="chat", pid=1, start="1", shown=False, state="idle", unsent="", keep=False, sid=name, since=now - idle_min * 60, used=0, mem=5e8), **k}
S = core.settings(); ok(not S["idle_min"] and not S["low_mem"], "off until you turn it on"); ON = {"idle_min": 120, "low_mem": True}; S.update(ON)
def pick(*ts, free=20e9, s=S, hid=None): return [(t["name"], w) for t, w in a.choose(list(ts), hid if hid is not None else {a.key(t): 0 for t in ts}, s, free, now)]
ok(pick(chat("old"), chat("young", 119)) == [("old", "idle")], "closes at 2 hours, not before")
for k in (dict(shown=True), dict(state="busy"), dict(state="shell"), dict(state="waiting"), dict(state=""), dict(unsent="hi"), dict(keep=True), dict(kind="shell")):
    ok(pick(chat("x", **k), free=1e9) == [], f"never closes {k}, also when memory is low")
c = chat("x"); ok(pick(c, hid={a.key(c): now - 60}) == [], "the time starts when it is hidden, not when it finished")
ok(pick(chat("a", 5), chat("b", 90), chat("c", 1), free=1e9) == [("b", "memory"), ("a", "memory")], "low memory: longest idle first, just-finished ones stay")
ok(pick(chat("a", 90), free=1e9, s={**S, "low_mem": False}) == [] and pick(chat("a"), s={**S, "idle_min": 0}) == [], "both can be switched off")
ok(pick(chat("g", agent="agy", sid="none")) == [("g", "idle")] and all(pick(chat("g", agent="agy", **k), free=1e9) == [] for k in (dict(state=""), dict(state="busy"), dict(state="shell"), dict(state="waiting"), dict(unsent="x"), dict(shown=True), dict(keep=True))), "agy chats: closed only when idle, same limits")
cron = lambda i, rec, at: {"toolUseResult": {"id": i, "recurring": rec, "nextFireAt": at * 1000, "maxAgeMs": 30 * 864e5}}
use = lambda n, i, **k: {"message": {"content": [{"type": "tool_use", "name": n, "id": i, "input": k}]}}
res = lambda i: {"message": {"content": [{"type": "tool_result", "tool_use_id": i}]}}
script("rep", cron("j", True, now - 9000)); script("del", cron("j", True, now - 9000), use("CronDelete", "u", id="j"), res("u"))
script("one", cron("j", False, now + 900)); script("past", cron("j", False, now - 900))
script("wk", {"toolUseResult": {"scheduledFor": (now + 600) * 1000}}); script("wkold", {"toolUseResult": {"scheduledFor": (now - 600) * 1000}})
script("stop", {"toolUseResult": {"scheduledFor": (now + 600) * 1000}}, use("ScheduleWakeup", "s", stop=True))
got = {n for n, _ in pick(*map(chat, ("rep", "del", "one", "past", "wk", "wkold", "stop")))}
ok(got == {"del", "past", "wkold", "stop"}, f"keeps chats with a wake-up or repeating check ahead {sorted(got)}")
ok(a.wakes("missing", now), "no transcript found: keep it")
# whole run
sent, shut, ts = [], [], [chat("one1"), chat("two2", 200)]
core.terminals = lambda plain=True: [t for t in ts if t["name"] not in shut]; how = []; core.close = lambda t, **k: how.append(k) or shut.append(t["name"]) or True
a.tell = lambda *x: sent.append(x); mem = [20e9]; a.free_memory = lambda: mem[0]
core.save("auto.json", {"hidden": {a.key(t): 1 for t in ts}}); core.save("settings.json", {**ON, "trial_until": now + 999})
a.main(); a.main(); ok(not shut and len(sent) == 1, "trial: closes nothing, reports once")
core.save("settings.json", ON); a.main(); ok(sorted(shut) == ["one1", "two2"] and len(sent) == 2, "live: closes and reports"); ok(how == [{"asleep": True}] * 2, "and they can be woken from the phone")
ok(len((core.STATE / "autoclose.log").read_text().splitlines()) == 4, "written to the log")
shut.clear(); core.save("settings.json", {**ON, "idle_min": 0}); core.save("auto.json", {"hidden": {a.key(t): 1 for t in ts}}); mem[0] = 1e9
core.close = lambda t, **k: (shut.append(t["name"]), mem.__setitem__(0, 9e9)) and True
a.main(); ok(shut == ["two2"], "low memory: stops once there is room")
shut.clear(); mem[0] = 20e9; core.save("settings.json", ON); core.save("auto.json", {"hidden": {a.key(t): 1 for t in ts}}); n = [0]
def moving(plain=True): n[0] += 1; return ts if n[0] == 1 else [{**t, "shown": True} for t in ts]
core.terminals = moving; a.main(); ok(not shut, "shown again at the last moment: left alone")
sys.exit(bool(bad))
