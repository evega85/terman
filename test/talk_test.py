# the chat view: a made-up Claude chat, read, shown and answered. With a folder as argument and playwright installed: also the page, with pictures
import http.client, json, os, re, shutil, ssl, subprocess, sys, tempfile, time, uuid
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent; W = Path(tempfile.mkdtemp()); PORT = 20000 + os.getpid() % 20000; L = f"terman-talk-{os.getpid()}"
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".cache/ms-playwright")); os.environ.pop("TMUX", None)
os.environ.update(HOME=str(W), TERMAN_STATE=str(W / "state"), TERMAN_TMUX=f"tmux -L {L}", TERMAN_MIRROR_PORT=str(PORT), TERMAN_QUOTA="off", TERMAN_MIRROR_BIND="127.0.0.1"); sys.path.insert(0, str(HERE))
import core, mirror, talk
bad = 0
def ok(c, what):
    global bad
    bad += not c; print("ok  " if c else "FAIL", what, flush=True)
T = lambda *a: subprocess.run(["tmux", "-L", L, *a], capture_output=True, text=True).stdout
SID = str(uuid.uuid4()); F = talk.PROJECTS / "-tmp" / f"{SID}.jsonl"; F.parent.mkdir(parents=True); last = [None]
def add(kind, parent=0, **m):
    m = dict(type=kind, uuid=str(uuid.uuid4()), parentUuid=last[0] if parent == 0 else parent, timestamp="2026-12-29T20:00:00Z", **m); last[0] = m["uuid"]
    with open(F, "a") as f: f.write(json.dumps(m) + "\n")
    return m["uuid"]
me = lambda t, **k: add("user", message=dict(content=t), origin=dict(kind="human"), promptSource="typed", **k)
say = lambda t: add("assistant", message=dict(content=[dict(type="text", text=t)]))
def do(name, **i): k = "toolu_" + uuid.uuid4().hex[:8]; add("assistant", message=dict(content=[dict(type="tool_use", id=k, name=name, input=i)])); return k
res = lambda k, out, err=False: add("user", message=dict(content=[dict(type="tool_result", tool_use_id=k, content=out, is_error=err)]))
MD = """# Garden **plan**

Here is `code`, a [link](https://example.org/a_(b)), a [file](file:///tmp/x) and <img src=x onerror=alert(1)>. snake_case_name stays, 2 * 3 * 4 too.

1. **First**
   - inner *one*
   - inner two
2. Second

   more of second

| What | Size |
|---|:--|
| Shed \\| roof | 10' x 12' |
| Path | `3'` |

```js
const a = "<b>";
# not a heading
```
> quoted
> - item

---
Last line https://example.org/end."""
me("Old question " * 3); say("Old answer")
for n in range(60): me(f"message {n}"); say(f"answer {n}")
start = say("Ready."); me("wrong turn"); say("wrong answer"); last[0] = start; me("Please plan the garden")
add("user", isMeta=True, message=dict(content="<system>hidden</system>")); add("assistant", message=dict(content=[dict(type="thinking", thinking="secret thought")]))
a = do("Bash", command="ls -la", description="List the files"); b = do("Read", file_path="/tmp/notes.md"); res(b, "notes"); res(a, "boom <b>", True); c = do("Bash", command="sleep 1", description="Wait a moment"); res(c, "")
say(MD); q = do("AskUserQuestion", questions=[dict(question="Which side?", options=[])]); res(q, 'Answered: "left"')
with open(F, "a") as f: f.write(json.dumps(dict(type="queue-operation", operation="enqueue", content="and a pond")) + "\nnot json\n" + '{"type":"user","mess')
t = talk.Talk(F); t.fresh(5000); d = t.last(5000); txt = json.dumps(d); it = d["items"]
ok("hidden" not in txt and "secret" not in txt, "leaves out what is not for you"); ok("wrong" not in txt and "Please plan" in txt, "after going back, the dropped part is gone")
st = [i for i in it if i["k"] == "do"]; ok([(i["text"], i["done"]) for i in st] == [("List the files", "bad"), ("Read notes.md", "ok"), ("Wait a moment", "ok")], "steps with their outcome, also when answers come out of order")
ok(t.detail(a) == dict(did="ls -la", out="boom <b>"), "a step's command and answer"); ok(it[-1]["k"] == "ask" and "left" in it[-1]["answer"], "a question with your answer"); ok(d["queued"] == ["and a pond"], "a message that waits its turn")
with open(F, "a") as f: f.write('age":{"content":"half line"},"origin":{"kind":"human"},"uuid":"x1","parentUuid":null}\n')
t.fresh(80); ok(t.last(1)["items"][0]["text"] == "half line", "a line that was still being written comes in whole")
s = talk.Talk(F); s.size = 3000; s.fresh(1); few = len(s.items); ok(0 < few < 40 and s.last(80)["more"], "reads only the end of a long chat"); s.fresh(5000); ok(len(s.items) == len(t.items) and not s.last(5000)["more"], "and further back when asked")
P = """ Some text 1. no\n────────────────────\n Bash command\n Clean up\n╌╌╌╌╌╌╌╌╌╌╌╌╌\n   rm -r build\n╌╌╌╌╌╌╌╌╌╌╌╌╌\n\n Do you want to proceed?\n ❯ 1. Yes\n   2. Yes, and don't ask again for rm\n   3. No\n\n Esc to cancel"""
k = talk.card(P); ok([o["text"] for o in k["options"]] == ["Yes", "Yes, and don't ask again for rm", "No"] and "rm -r build" in k["text"] and "Some text" not in k["text"], "reads the whole question on the screen, with the command")
A = talk.card("─" * 30 + "\n  Ask\n\n  Which side?\n\n  ❯ 1. Left\n       The left side\n    2. Right\n       The right side,\n       by the wall\n\n  enter to select"); ok([(o["text"], o["more"]) for o in A["options"]] == [("Left", "The left side"), ("Right", "The right side, by the wall")] and not A["cut"], "with what is said under each choice")
ok(talk.card("   more of a long command\n Do you want to proceed?\n ❯ 1. Yes\n   2. No")["cut"], "says so when the beginning is not on the screen")
ok(talk.card(P.replace("rm -r build", "rm -r /"))["tag"] != k["tag"] and talk.card(P.replace("❯ 1.", "  1.").replace("  2.", "❯ 2."))["tag"] == k["tag"], "its tag changes with the question, not with the arrow")
ok(talk.of("../../etc/passwd") is None and talk.of(str(uuid.uuid4())) is None, "only real chat ids")
F2 = F.read_text(); shutil.copy("/usr/bin/bash", W / "claude"); core.SESSIONS.mkdir(parents=True)
(W / "ask.py").write_text(f"import sys,tty\ntty.setraw(0)\nf=open({str(W / 'keys')!r},'ab',0)\nwhile 1:\n x=sys.stdin.buffer.raw.read(99); f.write(x)\n")
(W / "p.txt").write_text(P.replace("\n", "\r\n"))
T("-f", "/dev/null", "new-session", "-d", "-s", "garden", "-x", "160", "-y", "30", "-c", "/tmp", f"exec {W}/claude --norc -c 'cat {W}/p.txt; python3 {W}/ask.py; true'"); time.sleep(0.6); pid = T("list-panes", "-a", "-F", "#{pane_pid}").strip(); pane = T("list-panes", "-a", "-F", "#{pane_id}").strip()
def state(s): (core.SESSIONS / f"{pid}.json").write_text(json.dumps(dict(name="Garden plan", status=s, sessionId=SID, statusUpdatedAt=int(time.time() * 1000) - 65000)))
keys = lambda: (W / "keys").read_bytes() if (W / "keys").exists() else b""
state("idle"); srv = subprocess.Popen([sys.executable, "-B", str(HERE / "mirror.py")]); cookie = ""
def call(path, data=None):
    c = http.client.HTTPSConnection("127.0.0.1", PORT, context=ssl._create_unverified_context(), timeout=25); c.request("POST", path, json.dumps(data or {}), {"Content-Type": "application/json", "Cookie": cookie}); r = c.getresponse(); return r.status, json.loads(r.read()), r.getheader("Set-Cookie")
try:
    for _ in range(50):
        try: call("/chats"); break
        except OSError: time.sleep(0.1)
    ok(call("/talk", {"pane": pane})[0] == 401 and call("/step", {"pane": pane, "id": a})[0] == 401, "only for a paired phone")
    x = call("/ask")[1]; mirror.answer(x["id"], True); cookie = call("/allowed", {"id": x["id"]})[2].split(";")[0]
    ok(call("/chats")[1]["chats"][0]["talk"] is True, "the list knows it can be read"); r = call("/talk", {"pane": pane})[1]; ok(len(r["items"]) == 80 and r["more"] and r["state"] == "idle", "gives the last messages")
    t0 = time.time(); subprocess.Popen(["bash", "-c", f"sleep 1; echo '{json.dumps(dict(type='assistant', uuid='z9', message=dict(content=[dict(type='text', text='fresh news')])))}' >> {F}"]); r2 = call("/talk", {"pane": pane, "tag": r["tag"]})[1]; ok(r2["items"][-1]["text"] == "fresh news" and 0.8 < time.time() - t0 < 3, "and new ones as they come")
    ok(call("/step", {"pane": pane, "id": a})[1]["out"] == "boom <b>" and call("/step", {"pane": pane, "id": "toolu_x"})[0] == 400, "opens one step")
    state("waiting"); r = call("/talk", {"pane": pane})[1]; ok(len(r["card"]["options"]) == 3, "shows the question with its choices")
    ok(call("/type", {"pane": pane, "text": "hello", "talk": True})[1] == {"ok": False, "why": "question"} and not keys(), "a message cannot answer a question by accident")
    ok(call("/key", {"pane": pane, "key": "1", "card": "0" * 16})[1]["ok"] is False and not keys(), "an old button does nothing"); ok(call("/key", {"pane": pane, "key": "3", "card": r["card"]["tag"]})[1]["ok"], "a choice"); time.sleep(0.4); ok(keys() == b"3", "is that key and nothing else")
    if len(sys.argv) > 1:
        from playwright.sync_api import sync_playwright
        out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); F.write_text(F2); mirror.forget(); (W / "keys").write_bytes(b""); state("idle")
        with sync_playwright() as p:
            g = p.chromium.launch().new_context(ignore_https_errors=True, viewport={"width": 412, "height": 840}, device_scale_factor=2, has_touch=True, is_mobile=True, permissions=["clipboard-read", "clipboard-write"]).new_page(); errs = []; g.on("pageerror", lambda e: errs.append(str(e)))
            g.goto(f"https://127.0.0.1:{PORT}/"); g.click("#ask"); g.wait_for_selector("#number:visible"); mirror.answer(mirror.waiting()["id"], True); g.click(".chat"); g.wait_for_selector(".say table"); time.sleep(0.4); g.screenshot(path=out / "talk1.png")
            v = g.locator(".say", has=g.locator("table")); h = v.inner_html(); ok(v.locator("h2 b").count() == 1 and v.locator("ol").count() == 1 and v.locator("ol > li").count() == 2 and v.locator("ol ul li").count() == 2, "page: headings and lists")
            ok(v.locator("tr").count() == 3 and "Shed | roof" in v.locator("td").first.text_content() and v.locator("pre code").text_content() == 'const a = "<b>";\n# not a heading', "page: tables and code")
            ok([e.get_attribute("href") for e in v.locator("a").all()] == ["https://example.org/a_(b)", "https://example.org/end"] and v.locator("img").count() == 0 and "snake_case_name stays, 2 * 3 * 4 too" in v.text_content(), "page: only web links are links, code in a chat stays text")
            ok(g.evaluate("(()=>{const w=document.querySelector('#talk');return w.scrollWidth<=w.clientWidth&&w.scrollHeight-w.scrollTop-w.clientHeight<5})()"), "page: fits the phone and starts at the newest")
            ok(g.locator(".steps summary").first.text_content().startswith("3 steps, 1 did not work"), "page: steps in one line"); s = g.locator(".steps").first; s.locator("summary").first.click(); s.locator(".step summary").first.click(); g.locator(".step pre", has_text="boom <b>").wait_for(); g.screenshot(path=out / "talk2.png")
            clip = lambda: g.evaluate("navigator.clipboard.readText()"); v.locator(".box .copy").click(); g.locator(".copy[aria-label=Copied]").wait_for(); ok(clip() == 'const a = "<b>";\n# not a heading', "page: copies a prompt or code, exactly")
            v.locator("> .copy").click(); time.sleep(0.4); rich = g.evaluate("navigator.clipboard.read().then(i=>i[0].getType('text/html')).then(b=>b.text())"); ok(clip() == MD and "<table>" in rich and "<svg" not in rich, "page: copies a whole reply, also formatted")
            g.locator(".me", has_text="Please plan").locator(".copy").click(); time.sleep(0.4); ok(clip() == "Please plan the garden", "page: copies your own message")
            g.evaluate("()=>{navigator.clipboard.write=navigator.clipboard.writeText=()=>Promise.reject()}"); v.locator(".box .copy").click(); time.sleep(0.4); ok(clip().startswith("const a"), "page: and where the browser is older"); g.locator(".box").last.scroll_into_view_if_needed(); g.screenshot(path=out / "copy.png")
            say("One more answer"); g.locator(".say", has_text="One more answer").wait_for(); ok(s.get_attribute("open") is not None and g.locator(".step pre", has_text="boom").count() == 1, "page: an opened step stays open when news comes")
            g.evaluate("document.querySelector('#talk').scrollTop=0"); time.sleep(0.2); ok(g.is_visible("#down"), "page: a way back down"); g.click("#talkmore"); g.locator(".me", has_text=re.compile("^message 0")).wait_for(state="attached"); ok(g.evaluate("document.querySelector('#talk').scrollTop") > 200, "page: earlier messages come in above, your place stays")
            say("While reading up"); g.locator(".say", has_text="While reading up").wait_for(state="attached"); ok(g.is_visible("#down"), "page: does not jump while you read back"); g.click("#down")
            from base64 import b64decode; (W / "p.png").write_bytes(b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")); (W / "bad.png").write_bytes(b"no picture")
            g.evaluate("()=>{const f=createImageBitmap;let n=0;window.createImageBitmap=x=>n++?f(x):Promise.reject()}"); g.set_input_files("#file", str(W / "p.png")); g.locator("#photos canvas").wait_for(); ok(True, "page: a photo that cannot be read at once is tried again")
            g.click("#send"); g.wait_for_selector("#photos", state="hidden", timeout=15000); ok(g.evaluate("photos.length") == 0 and keys().count(b"/photos/photo-") == 1, "page: a photo is sent once and then gone"); g.fill("#text", "next"); g.click("#send"); time.sleep(1.5); ok(b"next" in keys() and keys().count(b"/photos/photo-") == 1, "page: and not again with the next message"); (W / "keys").write_bytes(b"")
            g.set_input_files("#file", str(W / "bad.png")); g.locator("#note", has_text="could not be read").wait_for(); say("News meanwhile"); g.locator(".say", has_text="News meanwhile").wait_for(state="attached"); ok("could not be read" in g.text_content("#note"), "page: a photo problem stays readable")
            state("busy"); g.wait_for_selector("#work:visible"); ok("1 min" in g.text_content("#work"), "page: shows that it works, and how long"); g.screenshot(path=out / "talk3.png"); g.click("#stop"); time.sleep(0.4); ok(keys() == b"\x1b", "page: Stop"); (W / "keys").write_bytes(b"")
            state("waiting"); g.wait_for_selector("#card"); time.sleep(0.3); g.screenshot(path=out / "talk4.png"); g.fill("#text", "keep me"); g.click("#send"); g.locator("#note", has_text="Answer that first").wait_for(); ok(g.input_value("#text") == "keep me" and not keys(), "page: a message waits until the question is answered")
            g.locator("#card button", has_text="don't ask again").click(); time.sleep(0.5); ok(keys() == b"2", "page: a choice"); state("idle"); g.wait_for_selector("#card", state="detached"); g.click("#send"); time.sleep(1.2); ok(b"keep me" in keys() and keys().endswith(b"\r"), "page: then it goes")
            ok(not T("list-clients").strip(), "page: the terminal keeps its size on the computer"); g.click("#swap"); g.locator("#screen", has_text="Bash command").wait_for(); time.sleep(0.8); ok(T("list-clients").strip() != "" and g.is_visible("#keys"), "page: the terminal is one tap away"); g.screenshot(path=out / "talk5.png")
            g.click("#swap"); g.wait_for_selector(".say"); time.sleep(0.6); ok(not T("list-clients").strip(), "page: and back"); g.go_back(); g.wait_for_selector(".chat"); ok(not errs, f"page: no errors {errs}")
finally:
    srv.terminate(); srv.wait(5); T("kill-server")
print("TALK FAILED" if bad else "TALK PASS"); sys.exit(bool(bad))
