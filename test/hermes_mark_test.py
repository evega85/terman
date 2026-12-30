#!/usr/bin/env python3
"""The marks in the real Hermes Agent, with a stand-in model, a throwaway home and its own gateway. About three minutes, most of it the first start. Exit 1 if something fails."""
import fcntl, json, os, pty, re, select, shutil, signal, struct, subprocess, sys, tempfile, termios, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Model(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self): self.reply({"object": "list", "data": [{"id": "m", "object": "model", "context_length": 131072}]})
    def reply(self, data):
        self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(json.dumps(data).encode())
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        last = json.dumps(body.get("messages", [])[-1:])
        chat = bool(body.get("tools"))
        asked = body.get("messages", [{}])[-1].get("role") == "user"
        if chat: time.sleep(20 if "SLOW" in last else 6 if "NAP" in last and asked else 1.5)
        if chat and "BROKEN" in last: self.send_response(400); self.end_headers(); self.wfile.write(b'{"error":{"message":"bad request"}}'); return
        say, end = {"role": "assistant", "content": "Fine." if chat else "Roof chat"}, "stop"
        if chat and "ASKME" in last:
            say, end = {"role": "assistant", "content": None, "tool_calls": [{"index": 0, "id": "c1", "type": "function", "function":
                {"name": "terminal", "arguments": json.dumps({"command": f"rm -rf {R}/nothing-here"})}}]}, "tool_calls"
        if chat and "HELPER" in last:
            say, end = {"role": "assistant", "content": None, "tool_calls": [{"index": 0, "id": "c2", "type": "function", "function":
                {"name": "delegate_task", "arguments": json.dumps({"tasks": [{"goal": "NAP a little"}]})}}]}, "tool_calls"
        if not body.get("stream"):
            self.reply({"id": "x", "object": "chat.completion", "created": 1, "model": "m", "choices": [{"index": 0, "message": say, "finish_reason": end}],
                        "usage": {"prompt_tokens": 9, "completion_tokens": 1, "total_tokens": 10}}); return
        self.send_response(200); self.send_header("content-type", "text/event-stream"); self.end_headers()
        for delta, fin in ((say, None), ({}, end)):
            self.wfile.write(("data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "created": 1, "model": "m",
                "choices": [{"index": 0, "delta": delta, "finish_reason": fin}]}) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


exe = os.environ.get("HERMES_BIN") or shutil.which("hermes") or sys.exit("Hermes is not installed")
srv = ThreadingHTTPServer(("127.0.0.1", 0), Model); threading.Thread(target=srv.serve_forever, daemon=True).start()
R = Path(tempfile.mkdtemp(prefix="hm-")); home = R / ".hermes"; (home / "plugins").mkdir(parents=True); (R / "proj").mkdir(); (R / "run").mkdir(mode=0o700)
(home / "plugins/terman-marks").symlink_to(Path(__file__).resolve().parent.parent / "marks/hermes")
(home / "config.yaml").write_text(json.dumps({"model": {"provider": "custom", "default": "m", "base_url": f"http://127.0.0.1:{srv.server_port}/v1", "api_key": "x", "context_length": 131072},
    "plugins": {"enabled": ["terman-marks"]}, "agent": {"api_max_retries": 1}, "approvals": {"mode": "manual"}, "telemetry": {"shared_metrics": {"enabled": False, "send": False, "offer_version": 2}}}))
play = R / "play"; play.write_text(f'#!/bin/sh\necho "$*" >> {R}/sound\n'); play.chmod(0o755)
env = {k: v for k, v in os.environ.items() if not k.startswith(("TMUX", "CLAUDE", "XDG_", "HERMES", "_HERMES", "WARP", "DBUS", "AI_AGENT"))}
env |= {"HOME": str(R), "HERMES_HOME": str(home), "TERM": "xterm-256color", "XDG_RUNTIME_DIR": str(R / "run"), "TERMAN_STATE": str(R),
        "AGENT_MARK_PLAY": str(play), "AGENT_MARK_QUIET": "0"}
bad, buf, titles, T = 0, b"", [], time.time()


def ok(good, what):
    global bad; bad += not good; print("ok  " if good else "FAIL", what, flush=True)

def pump(seconds, want=None, screen=None):
    """Read the tab until its name starts with `want`, or `screen` is shown."""
    global buf
    end, start = time.time() + seconds, len(buf)
    while time.time() < end:
        if select.select([fd], [], [], .1)[0]:
            try: got = os.read(fd, 65536)
            except OSError: return False
            buf += got
            if b"\x1b[6n" in got: os.write(fd, b"\x1b[1;1R")
            if b"\x1b[c" in got: os.write(fd, b"\x1b[?62;c")
            now = [m.decode() for m in re.findall(rb"\x1b\]2;(.*?)\x07", buf)]
            for t in now[len(titles):]: titles.append(t); print(f"  {time.time() - T:5.1f} title {t!r}", flush=True)
            if want and titles and titles[-1].startswith(want): return True
            if screen and screen in buf[start:]: return True
    return False

def say(text): os.write(fd, text.encode()); pump(.6); os.write(fd, b"\r")
def sounds(): return len((R / "sound").read_text().splitlines()) if (R / "sound").exists() else 0


pid, fd = pty.fork()
if pid == 0:
    os.chdir(R / "proj"); os.execve(exe, [exe], env)
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
try:
    up = pump(240, screen="❯".encode()); ok(up, "starts"); pump(3)
    if not up: raise SystemExit(re.sub(rb"\x1b\[[0-9;?]*[A-Za-z]", b"", buf)[-1500:].decode(errors="replace"))
    say("hello roof"); ok(pump(30, "⏳"), "working"); ok(pump(30, "✅"), "done"); pump(1)
    ok(sounds() == 1, f"one sound: {sounds()}")
    say("ASKME"); ok(pump(20, "⏳"), "working again"); ok(pump(20, "🔴"), "asks permission"); pump(1.5)
    at = len(buf); ok(pump(20, screen=b"Allow") or b"Allow" in buf[at - 9000:], "the question is on screen"); pump(1.5)
    os.write(fd, b"\r"); ok(pump(20, "⏳"), "back to work after the answer"); ok(pump(30, "✅"), "done"); pump(1)
    n = sounds(); ok(n == 3, f"sounds: {n}")
    say("HELPER"); ok(pump(20, "⏳"), "working"); ok(pump(20, "🔵"), "its turn is over, a helper still runs")
    ok(pump(40, "⏳"), "the helper's answer starts a new turn"); ok(pump(30, "✅"), "done"); pump(1); n = sounds(); ok(n == 4, f"sounds: {n}")
    say("SLOW"); ok(pump(20, "⏳"), "working"); pump(1.5); os.write(fd, b"\x03"); ok(pump(15, "✅"), "stopped by you"); pump(1)
    ok(sounds() == n, "no sound after stopping it yourself")
    say("BROKEN"); ok(pump(20, "⏳"), "working"); ok(pump(40, "🔴"), "failed")
finally:
    if bad: print(re.sub(rb"\x1b\[[0-9;?]*[A-Za-z]", b"", buf)[-2500:].decode(errors="replace"))
    try: os.kill(pid, signal.SIGTERM)
    except OSError: pass
    subprocess.run([exe, "gateway", "stop"], env=env, capture_output=True, timeout=60)
    for _ in range(2):
        for p in Path("/proc").glob("[0-9]*"):
            try:
                if f"HOME={R}\0".encode() in (p / "environ").read_bytes(): os.kill(int(p.name), 9)
            except OSError: pass
        time.sleep(1)
    if bad: shutil.copytree(home / "logs", "/tmp/hermes-mark-logs", dirs_exist_ok=True); print("logs: /tmp/hermes-mark-logs")
    shutil.rmtree(R, ignore_errors=True)
print("PASS" if not bad else f"{bad} FAILED"); sys.exit(bool(bad))
