# reading the quota figures, with made-up ones; nobody is asked
import os, sys, tempfile, time
os.environ["TERMAN_STATE"] = tempfile.mkdtemp(); sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, quota as q
bad = 0; now = time.time()
def ok(c, what):
    global bad
    bad += not c; print("ok  " if c else "FAIL", what)
parts, at = q.claude({"cachedUsageUtilization": {"fetchedAtMs": 5000, "utilization": {"five_hour": {"utilization": 17, "utilization_precise": 16.4, "resets_at": "2026-12-30T04:00:00+00:00"}, "seven_day": {"utilization": 8}, "seven_day_opus": None}}})
ok([(p["name"], p["left"]) for p in parts] == [("5 hours", 83.6), ("Week", 92)] and at == 5 and parts[0]["resets"] == 1798603200, "Claude's figures")
ok(q.claude({}) == ([], 0), "no Claude figures yet")
line = '{"timestamp":"2026-12-26T21:00:00Z","payload":{"rate_limits":{"primary":{"used_percent":40.0,"window_minutes":300,"resets_at":%d},"secondary":{"used_percent":10.0,"window_minutes":10080,"resets_at":%d}}}}' % (now - 5, now + 90000)
parts, at = q.codex(["{}", line, '{"payload":{"rate_limits":null}}', 'broken "rate_limits"'])
ok([(p["name"], p["left"]) for p in parts] == [("5 hours", 60), ("Week", 90)], "Codex's newest figures, broken lines skipped")
ok(q.tightest("codex", parts, now)["name"] == "Week", "a window that was reset is full again")
g = lambda n, a, b: {"name": n, "buckets": [{"name": "x", "window": "weekly", "remaining_fraction": a, "reset_time": "2027-01-03T20:11:53Z"}, {"name": "y", "window": "5h", "remaining_fraction": b}]}
parts = q.agy({"command": {"data": {"groups": [g("Gemini Models", .92, .73), g("Claude and GPT models", 1, .1)]}}})
ok(len(parts) == 4 and round(q.tightest("agy", parts, now)["left"]) == 73, "agy: Gemini's own quota counts")
q.shutil.which = lambda n: n == "agy"
def fail(*a): raise ValueError("no answer")
q.ask = fail; old = {"agy": {"at": 1, "parts": parts}}
ok(q.look(old, now) == old, "no answer keeps the old figures"); ok(q.look({}, now) == {}, "and invents none")
n = []; q.look = lambda o, t: n.append(1) or {}; q.get(); q.get(); ok(len(n) == 1, "asks again only after ten minutes")
ok(core.clock(time.mktime((2026, 1, 2, 18, 5, 0, 0, 0, -1))) == "6:05 PM" and core.clock(time.mktime((2026, 1, 2, 0, 5, 0, 0, 0, -1))) == "12:05 AM", "times end in AM and PM")
print("QUOTA FAILED" if bad else "QUOTA PASS"); sys.exit(bool(bad))
