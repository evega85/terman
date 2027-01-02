import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core
core.claude_info = lambda pid, start: {"sessionId": f"0000-{pid}"}
bad = 0
def ok(c, what):
    global bad
    bad += not c; print("ok  " if c else "FAIL", what)
t = {x["name"]: x for x in core.terminals()}
ok(set(t) == {"Shop-2", "Web", "stuck", "plain", "job"}, "lists only the test terminals")
ok(t["Shop-2"]["kind"] == "chat" and t["plain"]["kind"] == "shell", "tells chats from plain terminals")
ok(t["Shop-2"]["unsent"] == "half a message", "sees an unsent message")
ok(t["Web"]["unsent"] == "", "a grey suggestion is not an unsent message"); ok(core.suggestion("Web", "claude") == dict(text="just a suggestion", cut=False) and core.suggestion("Shop-2", "claude") is None, "but the phone can offer it")
ok(t["job"]["busy"] and not t["plain"]["busy"], "a plain terminal running something counts as working")
ok(all(not x["shown"] for x in t.values()) and all(x["mem"] > 0 for x in t.values()), "all hidden, all with memory")
ok(core.free_name("/x/Shop-2") == "Shop-2-2" and core.free_name("/x/new") == "new", "new names do not collide")
from pathlib import Path
core.AGY = Path(os.environ["W"]) / "agy"; (core.AGY / "presence").mkdir(parents=True, exist_ok=True)
(core.AGY / "history.jsonl").write_text('{"display":"first","conversationId":"c1"}\n{"display":"last\\none","conversationId":"c1"}\n{"display":"other","conversationId":"c2"}\n')
ok(core.agy_title(os.getpid()) == "", "no agy chat, no name")
lock = open(core.AGY / "presence/c1.lock", "w"); ok(core.agy_title(os.getpid()) == "last one", "an agy chat is named by its last message"); lock.close()
import pty, threading
def drain(fd):
    try:
        while os.read(fd, 65536): pass
    except OSError: pass
def window(*cmd):
    pid, fd = pty.fork()
    if not pid:
        os.environ.pop("TMUX", None); os.environ["TERM"] = "xterm-256color"; os.execvp(cmd[0], cmd)
    threading.Thread(target=drain, args=(fd,), daemon=True).start()
    return pid, fd
def look(name): return next(x for x in core.terminals() if x["name"] == name)
a, fa = window("bash", "--norc"); b, fb = window("bash", "--norc"); time.sleep(0.4)
os.write(fa, b"tmux -L termantest attach -t =plain\n"); os.write(fb, b"sleep 60 & tmux -L termantest attach -t =job\n"); time.sleep(0.8)
ok(look("plain")["shown"] and look("job")["shown"], "sees them on screen")
ok(core.hide(look("plain")) is True and core.hide(look("job")) is True, "hides them"); time.sleep(0.4)
ok(not look("plain")["shown"] and not look("job")["shown"] and look("job")["busy"], "hidden ones keep running")
ok(os.waitpid(a, os.WNOHANG)[0] == a, "the empty shell is closed too")
ok(os.waitpid(b, os.WNOHANG)[0] == 0, "a shell with something else running is left alone"); os.kill(b, 1)
ghost = dict(t["Web"], start="1")
ok(core.close(ghost) and core.alive(t["Web"]), "a reused process number is never closed")
s = time.time(); ok(core.close(t["stuck"], wait=1) and not core.alive(t["stuck"]), f"closes one that ignores the polite close ({time.time()-s:.1f} s)")
ok(core.close(t["Web"]) and "Web" not in {x["name"] for x in core.terminals()}, "closes a chat")
ok([c["title"] for c in core.closed()][:1] == [t["Web"]["title"]] and len(core.closed()) == 2, "remembers closed chats for Reopen")
core.new_chat(core.root() / "Shop", "abc"); core.new_chat(core.root() / "Shop", "def", "agy"); core.show(t["plain"]); core.open_window("/tmp")
log = open(os.environ["W"] + "/wez.log").read()
ok(f"--cwd {core.root()}/Shop -- {core.CCS} --agy Shop-agy --resume def" in log, "reopens an agy chat with agy")
ok(f"--cwd {core.root()}/Shop -- {core.CCS} Shop --resume abc" in log, "reopens a chat by its id")
ok("-- tmux -L termantest attach -t =plain" in log and log.rstrip().endswith("--cwd /tmp"), "shows a hidden one in WezTerm when Warp cannot, opens a plain one")
sys.exit(bool(bad))
