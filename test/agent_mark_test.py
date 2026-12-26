#!/usr/bin/env python3
"""Every dot change of agent-mark.sh and its installer, on a separate tmux and a throwaway home. Takes a few seconds."""
import json, os, pty, shutil, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
warp = Path(__file__).resolve().parent.parent / "marks"
mark, conf, setup = f"{warp}/agent-mark.sh", f"{warp}/../tmux.conf", f"{warp}/agent-mark-setup.py"
clean = {k: v for k, v in os.environ.items() if not k.startswith(("TMUX", "CLAUDE", "WARP_"))}
clean["AGENT_MARK_PLAY"] = "true"   # no real sounds from the tests
bad = []

def ok(good, what):
    print("ok  " if good else "FAIL", what, flush=True)
    if not good: bad.append(what)

def claude(tmp):
    sock = f"{tmp}/s"
    tmux = lambda *a: subprocess.run(["tmux", "-S", sock, *a], env=clean, capture_output=True, text=True).stdout.strip()
    tmux("-f", conf, "new-session", "-d", "-s", "a", "printf '\\033]2;✳ My chat\\007'; exec sleep 60"); time.sleep(0.5)
    env = {**clean, "TMUX": f"{sock},1,0", "TMUX_PANE": tmux("display", "-p", "-t", "a:", "#{pane_id}")}
    fmt = tmux("show", "-gv", "set-titles-string")
    helper = '{"agent_id":"h1"}'
    busy = '{"background_tasks":[{"id":1}]}'
    for event, want, data in [("SessionStart", "", "{}"), ("UserPromptSubmit", "⏳", "{}"), ("PostToolUse", "⏳", "{}"),
            ("PermissionRequest", "🔴", "{}"), ("PostToolUse", "⏳", "{}"), ("Stop", "🔵", busy), ("PostToolUse", "🔵", "{}"), ("Idle", "🔵", "{}"),
            ("Stop", "✅", '{"background_tasks":[]}'), ("Idle", "✅", "{}"), ("PostToolUse", "✅", "{}"), ("UserPromptSubmit", "⏳", "{}"),
            ("Idle", "✅", "{}"), ("StopFailure", "🔴", "{}"), ("UserPromptSubmit", "⏳", "{}"), ("PreToolUse", "🔴", "{}"),
            ("PostToolUse", "🔴", helper), ("PostToolUse", "⏳", "{}"), ("PermissionRequest", "🔴", helper), ("Notification", "🔴", "{}"), ("PostToolUse", "⏳", helper),
            ("SessionStart", "⏳", '{"source":"compact"}'), ("SessionStart", "", '{"source":"resume"}'), ("PostToolUse", "⏳", "{}"), ("SessionEnd", "", "{}")]:
        code = subprocess.run([mark, "claude", event], input=data, text=True, env=env).returncode
        got = tmux("display", "-p", "-t", "a:", fmt)
        ok(code == 0 and got == f"{want} My chat".strip(), f"claude {event}: {got}")
    tmux("kill-server")

def agy(tmp):
    base = {"conversationId": "x", "rootConversationId": "x", "cwd": "/a/b", "lastUserInput": 'fix; the\nroof "now"'}
    def run(event, data, **env):
        """What the terminal gets, and the answer agy gets."""
        Path(f"{tmp}/in").write_text(json.dumps(data))
        pid, fd = pty.fork()
        if pid == 0:
            os.execve("/bin/sh", ["sh", "-c", f"'{mark}' agy {event} < '{tmp}/in' > '{tmp}/answer'"],
                      {**clean, "WARP_CLI_AGENT_PROTOCOL_VERSION": "1", **env})
        out = b""
        try:
            while chunk := os.read(fd, 4096): out += chunk
        except OSError: pass
        code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
        ok(code == 0 and Path(f"{tmp}/answer").read_text().strip() == "{}", f"agy {event}: answers {{}}")
        return out.decode()
    for event, more, dot, sent in [("PreInvocation", {"invocationNum": 0}, "⏳", "prompt_submit"), ("PreInvocation", {}, "⏳", "prompt_submit"),
            ("Stop", {"fullyIdle": True, "terminationReason": "NO_TOOL_CALL"}, "✅", "stop"), ("Stop", {"fullyIdle": False}, "🔵", "stop"),
            ("Stop", {"terminationReason": "ERROR"}, "🔴", "stop_failure")]:
        out = run(event, {**base, **more})
        title, _, rest = out.partition("\a")
        body = json.loads(rest.split("warp://cli-agent;", 1)[1].rstrip("\a"))
        ok(title == f'\033]2;{dot} fix; the roof "now"', f"agy {event} {more}: {title[4:]}")
        ok(body["event"] == sent and body["agent"] == "agy" and body.get("background_task_count", 0) == (dot == "🔵"), f"   badge: {sent}")
    for what, event, data, env in [("later model call", "PreInvocation", {**base, "invocationNum": 3}, {}), ("sub-agent", "Stop", {**base, "conversationId": "k"}, {}),
            ("run by Claude", "Stop", base, {"CLAUDECODE": "1"}), ("inside tmux", "Stop", base, {"TMUX": "x"})]:
        ok(run(event, data, **env) == "", f"quiet: {what}")

def agy_tmux(tmp):
    """agy as the session's own program (bash under its name stands in), then another one inside someone else's session."""
    shutil.copy("/usr/bin/bash", f"{tmp}/agy"); sock = f"{tmp}/s"
    tmux = lambda *a: subprocess.run(["tmux", "-S", sock, *a], env=clean, capture_output=True, text=True).stdout.strip()
    Path(f"{tmp}/in").write_text(json.dumps({"conversationId": "x", "rootConversationId": "x", "lastUserInput": "fix the roof", "fullyIdle": True}))
    hook = f"'{mark}' agy Stop < {tmp}/in > {tmp}/answer; sleep 60; true"
    tmux("-f", conf, "new-session", "-d", "-s", "own", f"{tmp}/agy", "--norc", "-c", hook)
    tmux("new-session", "-d", "-s", "other", "bash", "--norc", "-c", f"tmux -S {sock} set -p @mark ⏳; {tmp}/agy --norc -c \"{hook}\"; true"); time.sleep(1.5)
    fmt = tmux("show", "-gv", "set-titles-string"); got = {n: tmux("display", "-p", "-t", f"{n}:", fmt) for n in ("own", "other")}
    ok(got["own"] == "✅ fix the roof" and abs(time.time() - int(tmux("show", "-pqv", "-t", "own:", "@mark_at") or 0)) < 9, f"agy in tmux: {got['own']}")
    ok(got["other"].startswith("⏳") and "roof" not in got["other"], "agy run by something else in tmux leaves that chat's mark alone")
    tmux("kill-server")

def installer(tmp):
    home = Path(tmp, "home"); s, g = home / ".claude/settings.json", home / ".gemini/config/hooks.json"
    s.parent.mkdir(parents=True); g.parent.mkdir(parents=True); fake = Path(tmp, "bin"); fake.mkdir(); (fake / "tmux").symlink_to("/bin/true")
    first = {"model": "x", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine.sh"}]}]}}
    subprocess.run([sys.executable, "-B", setup, "off"], env={**clean, "HOME": str(home), "PATH": f"{fake}:{clean['PATH']}"}, capture_output=True)
    s.write_text(json.dumps(first)); run = lambda *a: subprocess.run([sys.executable, "-B", setup, *a], env={**clean, "HOME": str(home), "PATH": f"{fake}:{clean['PATH']}"}, capture_output=True, text=True)
    run("off"); bare = s.read_text(); r = run(); one = s.read_text(), g.read_text(); run()
    ok(r.returncode == 0 and "agent-mark.sh" in one[0] and "agent-mark" in one[1], "installs for Claude and agy")
    ok(one == (s.read_text(), g.read_text()), "a second run changes nothing")
    run("off"); ok(json.loads(s.read_text()) == json.loads(bare) and "agent-mark" not in g.read_text(), "off takes only ours out")

def sound(tmp):
    """Which sound plays, with a stand-in player."""
    sock, log, state = f"{tmp}/s", Path(tmp, "log"), Path(tmp, "state"); state.mkdir()
    player = Path(tmp, "play"); player.write_text(f'#!/bin/sh\necho "$1" >> {log}\n'); player.chmod(0o755)
    tmux = lambda *a: subprocess.run(["tmux", "-S", sock, *a], env=clean, capture_output=True, text=True).stdout.strip()
    tmux("-f", conf, "new-session", "-d", "-s", "a", "exec sleep 60"); time.sleep(0.3)
    base = {**clean, "TMUX": f"{sock},1,0", "TMUX_PANE": tmux("display", "-p", "-t", "a:", "#{pane_id}"), "AGENT_MARK_PLAY": str(player), "TERMAN_STATE": str(state)}
    def heard(*events, quiet="0", cmd="claude", data="{}", env=base):
        log.write_text("")
        for e in events: subprocess.run([mark, cmd, e], input=data, text=True, env={**env, "AGENT_MARK_QUIET": quiet}, capture_output=True)
        time.sleep(0.4); return [Path(x).stem for x in log.read_text().split()]
    ok(heard("UserPromptSubmit", "Stop") == ["completion-success"], "sound: done")
    ok(heard("UserPromptSubmit", "PermissionRequest", "Notification") == ["message-attention"], "sound: needs you, once")
    ok(heard("UserPromptSubmit", "Stop", quiet="15") == [], "quiet after a quick turn")
    ok(heard("UserPromptSubmit", "Idle") == [], "quiet when stopped with Esc")
    ok(heard("UserPromptSubmit", "Stop", data='{"background_tasks":[1]}') == [], "quiet while background work runs")
    a = {**{k: v for k, v in base.items() if not k.startswith("TMUX")}, "XDG_RUNTIME_DIR": tmp}; d = json.dumps({"conversationId": "x", "fullyIdle": True})
    ok(heard("PreInvocation", "Stop", cmd="agy", data=d, env=a) == ["completion-success"], "sound: agy done")
    ok(heard("PreInvocation", "Stop", cmd="agy", data=d, env=a, quiet="15") == [], "quiet after a quick agy turn")
    (state / "settings.json").write_text('{"alert_sound": false}')
    ok(heard("UserPromptSubmit", "Stop") == [] and heard("Stop", cmd="agy", data=d, env=a) == [], "sound off in TerMan: silent")
    tmux("kill-server")

with ThreadPoolExecutor(4) as pool:
    for job in [pool.submit(f, tempfile.mkdtemp(prefix="agent-mark-")) for f in (claude, installer, sound, agy_tmux)]: job.result()
agy(tempfile.mkdtemp(prefix="agent-mark-"))   # forks, so not beside the threads
print("FAILED" if bad else "AGENT MARK PASS"); sys.exit(bool(bad))
