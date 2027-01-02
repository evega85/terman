# Hermes chats in the phone's chat view: a real Hermes Agent in a throwaway home with a made-up model, read, answered and stopped. With a folder as argument and
# playwright installed: through the page, with pictures. Without Hermes installed there is nothing to test. About a minute
import http.client, json, os, shutil, ssl, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
exe = shutil.which("hermes")
if not exe: print("HERMES TALK SKIPPED, no hermes here"); sys.exit()
HERE = Path(__file__).resolve().parent.parent; R = Path(tempfile.mkdtemp(prefix="ht-", dir="/tmp")); PORT = 20000 + os.getpid() % 20000; L = f"terman-htalk-{os.getpid()}"
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".cache/ms-playwright")); home = R / ".hermes"
for k in [k for k in os.environ if k.startswith(("TMUX", "CLAUDE", "XDG_", "HERMES", "_HERMES", "WARP", "DBUS", "AI_AGENT", "ANTHROPIC"))]: del os.environ[k]
os.environ.update(HOME=str(R), HERMES_HOME=str(home), TERM="xterm-256color", XDG_RUNTIME_DIR=str(R / "run"), TERMAN_STATE=str(R / "state"), TERMAN_TMUX=f"tmux -L {L}", TERMAN_MIRROR_PORT=str(PORT),
                  TERMAN_MIRROR_BIND="127.0.0.1", AGENT_MARK_PLAY="true", AGENT_MARK_QUIET="1", TERMAN_QUOTA="off"); sys.path.insert(0, str(HERE))
import core, mirror, talk
bad = 0
def ok(c, what):
    global bad
    bad += not c; print("ok  " if c else "FAIL", what, flush=True)
def until(f, s=25):
    end = time.time() + s
    while not (r := f()) and time.time() < end: time.sleep(0.2)
    return r
T = lambda *a: subprocess.run(["tmux", "-L", L, *a], capture_output=True, text=True).stdout
screen = lambda: T("capture-pane", "-p", "-t", "p")
# what the boxes look like, without Hermes
BOX = "╭─ Hermes ────────╮\n│ 1 question      │\n│ ▸ Which rooms?  │\n│   ❯ [ ] 1. Bath │\n│     [x] 2. Hall │\n╰─────────────────╯\n\n  ↑/↓ to select  (85s)\n? ❯\n"
k = talk.panel(BOX); ok([(o["key"], o["text"]) for o in k["options"]] == [("1", "☐ Bath"), ("2", "☑ Hall"), ("Enter", "Done")], "several answers can be ticked, then Done")
ok(talk.panel(BOX + "\nmore\n" * 9) is None and talk.panel("hello\n❯ ") is None, "an old box further up is not a question"); ok(talk.panel(BOX.replace("85s", "12s"))["tag"] == k["tag"], "the countdown does not make it another question")
ok(talk.hermes_said("[The user attached an image. Here's what it contains:\nA roof]\n[If you need a closer look, use x: /a.png]\n\nwhat is it") == ("what is it", 1), "a photo is counted, not its description")
ask=lambda n,**a:{"role":"assistant","content":"Let me check that first.","tool_calls":[{"index":0,"id":"c"+str(time.time_ns()),"type":"function","function":{"name":n,"arguments":json.dumps(a)}}]}
NEXT = "Draw the second roof option with the lower slope, comparing both for the neighbours"
class Model(BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def do_GET(s): s.reply({"object":"list","data":[{"id":"m","object":"model","context_length":131072}]})
    def reply(s,d): s.send_response(200); s.send_header("content-type","application/json"); s.end_headers(); s.wfile.write(json.dumps(d).encode())
    def do_POST(s):
        b=json.loads(s.rfile.read(int(s.headers["content-length"]))); m=b.get("messages",[{}])[-1]; last=json.dumps(m); chat=bool(b.get("tools")); say,end={"role":"assistant","content":"**Fine.** All done." if chat else "Roof chat"},"stop"
        if chat: time.sleep(12 if "SLOW" in last else 1)
        if chat and m.get("role")=="user":
            if "ASKME" in last: say=ask("terminal",command=f"rm -rf {R}/nothing-here && echo a very long command that goes on and on so it wraps on a narrow screen")
            if "PICK" in last: say=ask("clarify",questions=[{"question":"Which side of the house should the new deck go on, given the setback?","choices":["Left side","Right side, along the property line next to the neighbour's fence, where it is narrow"]},{"question":"How high?"}])
            if "MANY" in last: say=ask("clarify",questions=[{"question":"Which rooms?","choices":["Kitchen","Bath","Hall"],"multi_select":True}])
            if "tool_calls" in say: end="tool_calls"
        if "Predict the next message" in last: say = {"role": "assistant", "content": NEXT}
        if not b.get("stream"): return s.reply({"id":"x","object":"chat.completion","created":1,"model":"m","choices":[{"index":0,"message":say,"finish_reason":end}],"usage":{"prompt_tokens":9,"completion_tokens":1,"total_tokens":10}})
        s.send_response(200); s.send_header("content-type","text/event-stream"); s.end_headers()
        for d,f in ((say,None),({},end)): s.wfile.write(("data: "+json.dumps({"id":"x","object":"chat.completion.chunk","created":1,"model":"m","choices":[{"index":0,"delta":d,"finish_reason":f}]})+"\n\n").encode())
        s.wfile.write(("data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "created": 1, "model": "m", "choices": [], "usage": {"prompt_tokens": 900, "completion_tokens": 5, "total_tokens": 905, "prompt_tokens_details": {"cached_tokens": 800}}}) + "\n\n").encode())
        s.wfile.write(b"data: [DONE]\n\n")
srv = ThreadingHTTPServer(("127.0.0.1", 0), Model); threading.Thread(target=srv.serve_forever, daemon=True).start(); srv.handle_error = lambda *a: None
(home / "plugins").mkdir(parents=True); (R / "proj").mkdir(); (R / "run").mkdir(mode=0o700); (home / "plugins/terman-marks").symlink_to(HERE / "marks/hermes")
(home / "plugins/suggest").mkdir(); (home / "plugins/suggest/plugin.yaml").write_text("name: suggest\nversion: 1.0.0\ndescription: test\n")      # Hermes makes no suggestions with a model on this PC
(home / "plugins/suggest/__init__.py").write_text("import agent.prompt_suggestion as p\np._on_local_server = lambda a: False\ndef register(ctx): pass\n")
(home / "config.yaml").write_text(json.dumps({"model": {"provider": "custom", "default": "m", "base_url": f"http://127.0.0.1:{srv.server_port}/v1", "api_key": "x", "context_length": 131072}, "plugins": {"enabled": ["terman-marks", "suggest"]},
    "agent": {"api_max_retries": 1}, "approvals": {"mode": "manual"}, "telemetry": {"shared_metrics": {"enabled": False, "send": False, "offer_version": 2}}}))
(R / "bin").mkdir(); (R / "bin/tmux").write_text(f"#!/bin/sh\nexec {shutil.which('tmux')} -L {L} \"$@\"\n"); (R / "bin/tmux").chmod(0o755); os.environ["PATH"] = f"{R}/bin:{os.environ['PATH']}"      # bin/ccs says just tmux
web, cookie = None, ""
def call(path, data=None):
    c = http.client.HTTPSConnection("127.0.0.1", PORT, context=ssl._create_unverified_context(), timeout=25); c.request("POST", path, json.dumps(data or {}), {"Content-Type": "application/json", "Cookie": cookie}); r = c.getresponse(); b = json.loads(r.read()); c.close()
    return r.status, b, r.getheader("Set-Cookie") or ""
def talking(): return call("/talk", {"pane": pane})[1]
def send(text, **k): return call("/type", {"pane": pane, "text": text, "talk": True, **k})[1]
def items(kind): return [i for i in talking()["items"] if i["k"] == kind]
def card(words=""): return until(lambda: (c := talking()["card"]) and words in c["text"] and c)
def press(c, key): return call("/key", {"pane": pane, "key": key, "card": c["tag"]})[1]["ok"]
screen2 = lambda: T("capture-pane", "-p", "-t", pane)
c_sid = lambda z: z[0]["sid"]
def idle(n): return until(lambda: (d := talking())["state"] != "busy" and not d["card"] and sum(i["k"] == "say" and "All done" in i["text"] for i in d["items"]) >= n)
try:
    T("-f", "/dev/null", "new-session", "-d", "-s", "p", "-x", "72", "-y", "40", "-c", str(R / "proj"), exe); T("set", "-g", "window-size", "latest"); pane = T("list-panes", "-a", "-F", "#{pane_id}").strip()
    web = subprocess.Popen([sys.executable, "-B", str(HERE / "mirror.py")]); until(lambda: "❯" in screen(), 240); time.sleep(3)
    x = call("/ask")[1]; mirror.answer(x["id"], True); cookie = call("/allowed", {"id": x["id"]})[2].split(";")[0]
    send("hello roof", talk=False); ok(until(lambda: call("/chats")[1]["chats"][0]["talk"]), "the list knows that a Hermes chat can be read"); ok(idle(1), "its answer comes in"); ok([i["text"] for i in items("me")] == ["hello roof"], "with what you said, once")
    n = 1
    send("ASKME"); c = card("rm -rf"); ok(c and [o["key"] for o in c["options"]] == list("12345") and c["options"][0]["text"] == "Allow once", f"a command that needs your OK, with its choices {c}")
    ok(send("yes")["why"] == "question", "a message cannot answer it by accident"); ok(not press(dict(tag="0" * 16), "1"), "an old button does nothing"); ok(press(c, "1") and idle(n := n + 1), "allowed, and it goes on")
    s = items("do"); ok(len(s) == 1 and s[0]["done"] == "ok" and "rm -rf" in call("/step", {"pane": pane, "id": s[0]["step"]})[1]["did"], f"the step, and its command {s}")
    send("PICK"); c = card("Which side"); ok(c and [o["key"] for o in c["options"]] == list("123") and c["options"][1]["text"].endswith("where it is narrow"), f"a question, long choices whole {c}"); press(c, "2")
    f = card("How high"); f = f if f and f["free"] else card("Type your answer"); ok(f and f["free"] and not f["options"], f"the next one wants words {f}"); ok(send("ten feet", card=c["tag"])["why"] == "question", "an answer to the earlier question is held back")
    ok(send("ten feet", card=f["tag"])["ok"] and idle(n := n + 1), "typed in the chat, it is the answer"); a = items("ask")[-1]; ok("narrow" in a["answer"] and "ten feet" in a["answer"], f"both answers stay in the chat {a}")
    h = until(lambda: talking()["hint"]); ok(h and h["cut"] and NEXT.startswith(h["text"][:-1].rstrip()), f"its suggestion for your next message {h}")
    w = call("/whole", {"pane": pane, "hint": h["text"]})[1]["text"]; ok(w == NEXT, f"all of it, also when the line was too short {w!r}"); d = talking(); ok(d["hint"] == h and not d["draft"], "and its box is empty again")
    ok(send(w, hint="something else")["why"] == "gone", "an old suggestion is not sent")
    send("SLOW one"); ok(until(lambda: talking()["state"] == "busy"), "shows that it works"); time.sleep(1)
    for m in ("first wait", "second wait", "third wait"): send(m)
    q = talking()["queued"]; ok([m["text"] for m in q] == ["first wait", "second wait", "third wait"] and all(m["id"] for m in q), f"what you send meanwhile waits, and shows at once {q}")
    web.terminate(); web.wait(5); web = subprocess.Popen([sys.executable, "-B", str(HERE / "mirror.py")]); time.sleep(1.5); ok(talking()["queued"] == q, "also after a restart of the mirror")
    r = call("/later", {"pane": pane, "id": q[1]["id"], "do": "take"})[1]; ok(r["ok"] and r["text"] == "second wait" and len(talking()["queued"]) == 2, "one can be taken back"); ok(call("/later", {"pane": pane, "id": q[1]["id"], "do": "now"})[1]["why"] == "gone", "only once")
    n += 3; ok(idle(n) and not talking()["queued"], "the others go in when the turn is done"); ok([i["text"] for i in items("me")][-3:] == ["SLOW one", "first wait", "third wait"], f"in order, once each, without the one you took back {[i['text'] for i in items('me')]}")
    send("SLOW now"); until(lambda: talking()["state"] == "busy"); time.sleep(1); send("hurry"); ok(call("/later", {"pane": pane, "id": talking()["queued"][0]["id"], "do": "now"})[1]["ok"], "Send now does not wait"); d = talking(); ok(any(m["text"] == "hurry" and not m["id"] for m in d["queued"]) or any(i["text"] == "hurry" for i in d["items"]), "and still shows"); until(lambda: talking()["state"] != "busy" and not talking()["queued"], 40); time.sleep(2)
    send("SLOW two"); until(lambda: talking()["state"] == "busy"); time.sleep(2); T("send-keys", "-t", "p", "-l", "half"); time.sleep(0.6); r = call("/stop", {"pane": pane})[1]; ok(r == {"ok": False, "why": "draft"}, f"Stop says so when something is typed on the computer {r}")
    for _ in "half": T("send-keys", "-t", "p", "BSpace")
    time.sleep(0.6); ok(call("/stop", {"pane": pane})[1]["ok"] and call("/stop", {"pane": pane})[1]["ok"], "Stop, pressed twice"); ok(until(lambda: talking()["state"] != "busy", 8), "it stops"); time.sleep(5)
    call("/stop", {"pane": pane}); time.sleep(2); ok("❯" in screen() and core.terminals(plain=False)[0]["agent"] == "hermes", "and Hermes stays open, also when Stop comes too late")
    row = lambda: next(iter(call("/chats")[1]["chats"]), None); naps = lambda: call("/chats")[1]["asleep"]
    def over(c, do, **k): return call("/end", {"pane": c["pane"], "id": c["id"], "do": do, **k})[1]
    until(lambda: row()["state"] == "idle"); c = row(); ok(over(c, "sleep", check=True) == {"ok": True} and row()["id"] == c["id"], "sleep: a look first changes nothing"); ok(over({**c, "id": "1 1"}, "sleep") == {"ok": True} and row()["id"] == c["id"], "sleep: only this very program")
    send("SLOW nap"); until(lambda: talking()["state"] == "busy"); send("after the nap"); r = over(c, "sleep"); ok(not r["ok"] and len(r["ask"]) == 2 and "working" in r["ask"][0] and row(), f"sleep: asks when it works or something waits {r}")
    said = [i["text"] for i in items("me")]; ok(over(c, "sleep", sure=True)["ok"] and not row(), "sleep: it is gone"); z = naps(); ok(len(z) == 1 and z[0]["draft"] and z[0]["agent"] == "hermes", f"sleep: and in the list of sleeping ones {z}")
    db = lambda: __import__("sqlite3").connect(f"file:{home}/state.db?mode=ro", uri=True).execute("select turn_started_at from sessions where id=?", (z[0]["sid"],)).fetchone()[0]; ok(until(lambda: not db(), 8), "sleep: its turn ended too")
    r = call("/wake", {"sid": z[0]["sid"]})[1]; ok(r["ok"] and r["draft"] == "after the nap" and not r["chat"]["shown"], f"wake: back without a window, with what was not sent {r}"); pane = r["chat"]["pane"]; ok(not naps() and [i["text"] for i in items("me")][:len(said)] == said, "wake: the same conversation")
    ok(call("/wake", {"sid": z[0]["sid"]})[1]["ok"] and len(call("/chats")[1]["chats"]) == 1, "wake: twice gives one"); until(lambda: "❯" in screen2(), 60); time.sleep(3); k = len([i for i in items("say") if "All done" in i["text"]]); send("good morning"); ok(idle(k + 1), "wake: and it answers")
    c = row(); ok(over(c, "close")["ok"] and not row() and not naps(), "close: gone, and not asleep"); ok(core.closed()[0]["sid"] == c_sid(z), "close: but in Reopen on the computer")
    ok(call("/wake", {"sid": "nonsense"})[1]["ok"] is False, "wake: only what sleeps"); e = core.closed()[0]; core.save("closed.json", [{**e, "asleep": True}]); r = call("/wake", {"sid": e["sid"]})[1]; ok(r["ok"], "wake: once more"); pane = r["chat"]["pane"]; until(lambda: "❯" in screen2(), 60); time.sleep(3)
    if len(sys.argv) > 1:
        from playwright.sync_api import sync_playwright
        out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); mirror.forget()
        with sync_playwright() as p:
            g = p.chromium.launch().new_context(ignore_https_errors=True, viewport={"width": 412, "height": 840}, device_scale_factor=2, has_touch=True, is_mobile=True).new_page(); errs = []; g.on("pageerror", lambda e: errs.append(str(e)))
            g.goto(f"https://127.0.0.1:{PORT}/"); g.click("#ask"); g.wait_for_selector("#number:visible"); mirror.answer(mirror.waiting()["id"], True); g.click(".chat"); g.wait_for_selector(".say b"); ok(g.text_content("#swap") == "Terminal", "page: opens as a chat")
            g.fill("#text", "hello again"); g.click("#send"); g.wait_for_selector("#hint:visible"); time.sleep(0.5); g.screenshot(path=out / "hint1.png")
            d = g.context.new_cdp_session(g); at = g.locator("#hint").bounding_box(); pt = [{"x": at["x"] + 40, "y": at["y"] + 15}]; d.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": pt}); time.sleep(1.2); d.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            until(lambda: g.input_value("#text")); time.sleep(0.5); g.screenshot(path=out / "hint2.png"); ok(g.input_value("#text") == NEXT and g.evaluate("document.activeElement.id") == "text" and not g.is_visible("#hint") and g.locator(".me", has_text=NEXT).count() == 0, f"page: a long press puts it in the box, not sent {g.input_value('#text')!r} {g.evaluate('document.activeElement.id')} {g.is_visible('#hint')}")
            back = lambda: (time.sleep(0.5), g.fill("#text", ""), g.wait_for_selector("#hint:visible")); back(); ok(True, "page: and it comes back when you empty the box")
            g.tap("#hint"); until(lambda: g.input_value("#text")); time.sleep(1); ok(g.input_value("#text") == NEXT and g.locator(".me", has_text=NEXT).count() == 0, "page: a tap does the same, and sends nothing")
            back(); g.tap("#send"); g.locator(".me", has_text=NEXT).wait_for(); time.sleep(2); ok(g.locator(".me", has_text=NEXT).count() == 1 and g.input_value("#text") == "", "page: Send with an empty box sends it, once"); time.sleep(3)
            g.fill("#text", "PICK"); g.click("#send"); g.locator("#card button", has_text="Other").click(); g.locator("#card", has_text="Type your answer below").wait_for(); g.screenshot(path=out / "hermes1.png")
            g.fill("#text", "behind it"); g.click("#send"); g.locator("#card", has_text="✓ Which side").wait_for(); g.fill("#text", "low"); g.click("#send"); g.locator(".ask", has_text="behind it, low").wait_for(); ok(True, "page: answered in your own words")
            g.fill("#text", "ASKME"); g.click("#send"); g.locator("#card button", has_text="Allow once").wait_for(); g.screenshot(path=out / "hermes2.png"); g.locator("#card button", has_text="Deny").click(); g.wait_for_selector("#card", state="detached"); ok(True, "page: refused")
            time.sleep(3); g.fill("#text", "SLOW four"); g.click("#send"); g.wait_for_selector("#work:visible"); g.fill("#text", "and the gutters"); g.click("#send"); g.locator(".queued", has_text="and the gutters").wait_for(); g.screenshot(path=out / "later.png")
            g.locator(".queued button", has_text="Edit").click(); until(lambda: g.input_value("#text")); ok(g.input_value("#text") == "and the gutters", "page: a waiting message comes back into the box"); time.sleep(1); ok(g.locator(".queued").count() == 0, "page: and waits no more"); g.fill("#text", "no gutters"); g.click("#send"); g.locator(".queued button", has_text="Remove").click(); g.wait_for_selector(".queued", state="detached"); ok(True, "page: and one can be removed"); g.wait_for_selector("#work", state="hidden", timeout=30000); time.sleep(4)
            ok(g.locator(".me", has_text="gutters").count() == 0, "page: nothing of it was sent")
            time.sleep(3); g.fill("#text", "SLOW three"); g.click("#send"); g.wait_for_selector("#work:visible"); time.sleep(2); g.click("#stop"); g.wait_for_selector("#work", state="hidden", timeout=8000); g.screenshot(path=out / "hermes3.png"); ok(not errs, f"page: no errors {errs}")
finally:
    if web: web.terminate(); web.wait(5)
    T("kill-server"); subprocess.run([exe, "gateway", "stop"], capture_output=True, timeout=60)
    for _ in range(2):
        for p in Path("/proc").glob("[0-9]*"):
            try:
                if int(p.name) != os.getpid() and f"HOME={R}\0".encode() in (p / "environ").read_bytes(): os.kill(int(p.name), 9)
            except OSError: pass
        time.sleep(1)
    shutil.rmtree(R, ignore_errors=True)
print("HERMES TALK FAILED" if bad else "HERMES TALK PASS"); sys.exit(bool(bad))
