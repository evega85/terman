# the phone mirror over its real https, with its own tmux and port. With a folder as argument and playwright installed: also the page, with pictures
import http.client, json, os, re, ssl, subprocess, sys, tempfile, time
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(HERE)); W = tempfile.mkdtemp(); PORT = 20000 + os.getpid() % 20000; L = f"terman-mirror-{os.getpid()}"
os.environ.update(TERMAN_STATE=W, TERMAN_TMUX=f"tmux -L {L}", TERMAN_MIRROR_PORT=str(PORT), TERMAN_QUOTA="off", TERMAN_MIRROR_BIND="127.0.0.1"); os.environ.pop("TMUX", None)
import mirror, core
bad = 0
def ok(c, what):
    global bad
    bad += not c; print("ok  " if c else "FAIL", what, flush=True)
T = lambda *a: subprocess.run(["tmux", "-L", L, *a], capture_output=True, text=True).stdout
cookie = ""
def call(path, data=None, method="POST", **head):
    c = http.client.HTTPSConnection("127.0.0.1", PORT, context=ssl._create_unverified_context(), timeout=25)
    h = {"Content-Type": "application/json", "Cookie": cookie, **{k.replace("_", "-"): v for k, v in head.items()}}
    c.request(method, path, json.dumps(data or {}) if method == "POST" else None, h); r = c.getresponse(); b = r.read(); c.close()
    return r.status, json.loads(b) if r.getheader("Content-Type") == "application/json" else b, r.getheader("Set-Cookie")
subprocess.run(["tmux", "-L", L, "-f", "/dev/null", "new-session", "-d", "-s", "demo", "-x", "120", "-y", "30", "-c", "/tmp", "bash --norc"], check=True)
FULL = "import sys,tty,os; tty.setraw(0); print('\\x1b[?1049h\\x1b[?1000h\\x1b[?1006hready', end='', flush=True); f=open(sys.argv[1],'ab',0)\nwhile 1: f.write(os.read(0,999))"
T("new-session", "-d", "-s", "full", "-x", "90", "-y", "30", sys.executable, "-c", FULL, f"{W}/got"); T("new-session", "-d", "-s", "other", "-x", "120", "-y", "30", "cat"); T("set", "-g", "window-size", "latest")
srv = subprocess.Popen([sys.executable, "-B", str(HERE / "mirror.py")])
try:
    for _ in range(50):
        try: call("/", method="GET"); break
        except OSError: time.sleep(0.1)
    ok(b"<title>TerMan" in call("/", method="GET")[1], "the page opens")
    ok(call("/chats")[0] == 401 and call("/type", {"pane": "%0", "text": "x"})[0] == 401, "a phone that is not paired sees and types nothing")
    ok(call("/chats", Origin="https://evil.example")[0] == 403 and call("/", method="GET", Host="evil.example")[0] == 403, "requests from other web pages are refused")
    ok(call("/ask", Content_Type="text/plain")[0] == 403, "plain form posts are refused")
    a = call("/ask", User_Agent="Mozilla/5.0 (Linux; Android 16; Pixel 8a) Chrome")[1]; w = mirror.waiting()
    ok(w and w["number"] == a["number"] and w["name"] == "Android 16; Pixel 8a", "the window sees who asks, with the same number")
    ok(call("/ask")[0] == 429, "one question at a time"); ok(call("/allowed", {"id": a["id"]})[1]["state"] == "wait", "waits for Allow")
    ok(call("/allowed", {"id": "0" * 32})[1]["state"] == "no", "a wrong id gets nothing")
    mirror.answer(a["id"], False); r = call("/allowed", {"id": a["id"]}); ok(r[1]["state"] == "no" and not r[2] and not mirror.phones(), "not allowed: no key")
    a = call("/ask")[1]; mirror.answer(a["id"], True); r = call("/allowed", {"id": a["id"]}); cookie = (r[2] or "").split(";")[0]
    ok(r[1]["state"] == "yes" and all(x in r[2] for x in ("Secure", "HttpOnly", "SameSite=Strict")), "allowed: the phone gets its key")
    ok(call("/allowed", {"id": a["id"]})[1]["state"] == "no", "the key is given once"); ok(cookie.split("=")[1] not in (Path(W) / "mirror/phones.json").read_text(), "only its hash is kept")
    ok(all(f.stat().st_mode & 0o077 == 0 for f in [Path(W) / "mirror", *(Path(W) / "mirror").iterdir()]), "its files are private")
    cs = call("/chats")[1]["chats"]; ok({c["folder"] for c in cs} >= {"tmp"} and len(cs) == 3, "lists the terminals")
    ids = dict(l.split() for l in T("list-panes", "-a", "-F", "#{session_name} #{pane_id}").splitlines()); demo, other = ids["demo"], ids["other"]
    s = call("/screen", {"pane": demo})[1]; ok(s["width"] == 120 and s["text"], "shows the screen")
    ok(call("/type", {"pane": demo, "text": "printf '\\033[31mred-%s\\033[0m\\n' $((40+2))"})[1]["ok"], "types a line"); t0 = time.time(); s2 = call("/screen", {"pane": demo, "tag": s["tag"]})[1]
    time.sleep(0.5); s2 = call("/screen", {"pane": demo})[1]; ok("red-42" in s2["text"] and "\x1b[31m" in s2["text"], "and it ran, with its colours"); ok(time.time() - t0 < 5, "a change shows at once")
    call("/type", {"pane": other, "text": "one\ntwo; $(x) \x1b[31m`y`"}); time.sleep(0.4); o = T("capture-pane", "-p", "-t", other); ok("one" in o and "two; $(x) [31m`y`" in o, "several lines and odd signs arrive as typed, control codes do not")
    ok("one" not in T("capture-pane", "-p", "-t", demo), "only in that terminal")
    ok(call("/key", {"pane": demo, "key": "C-c"})[0] == 200 and call("/key", {"pane": demo, "key": "kill-server"})[0] == 400, "only the keys on its list")
    ok(call("/type", {"pane": "demo", "text": "x"})[0] == 404 and call("/type", {"pane": "%99", "text": "x"})[0] == 404, "an unknown terminal is refused")
    full = ids["full"]; got = lambda: Path(W, "got").read_bytes() if Path(W, "got").exists() else b""
    ok(call("/scroll", {"pane": full, "turns": 2})[1]["ok"] and call("/scroll", {"pane": full, "turns": -1})[1]["ok"], "scrolls a full-screen program"); time.sleep(0.4)
    ok(got() == b"\x1b[<64;45;10M" * 2 + b"\x1b[<65;45;10M", f"with turns of the mouse wheel {got()}")
    ok(call("/scroll", {"pane": demo, "turns": 2})[1]["ok"] is False and call("/scroll", {"pane": full, "turns": "2"})[0] == 400, "nothing is sent to a plain terminal")
    order = lambda: [c["pane"] for c in call("/chats")[1]["chats"]]; was = order(); turned = was[::-1]
    ok(call("/order", {"panes": [*turned, "%99", turned[0]]})[1]["ok"] and order() == turned, "keeps your order, whatever else is sent along"); T("send-keys", "-t", demo, "true", "Enter"); ok(order() == turned, "and it stays")
    T("new-session", "-d", "-s", "late", "cat"); late = T("display", "-p", "-t", "late", "#{pane_id}").strip(); ok(order() == [late, *turned], "a new terminal comes first"); T("kill-session", "-t", "late")
    ok(call("/order", {"panes": "%1"})[0] == 400 and call("/order", {"panes": [1]})[0] == 400 and order() == turned, "nonsense changes nothing"); keep, cookie = cookie, ""; ok(call("/order", {"panes": was})[0] == 401, "only from a paired phone"); cookie = keep
    def photo(data, kind="application/octet-stream"):
        c = http.client.HTTPSConnection("127.0.0.1", PORT, context=ssl._create_unverified_context(), timeout=10); c.request("POST", "/photo", data, {"Content-Type": kind, "Cookie": cookie}); r = c.getresponse(); return r.status, json.loads(r.read())
    JPG = b"\xff\xd8\xff" + b"x" * 500; st, ph = photo(JPG); f = Path(W) / "photos" / ph.get("name", "x"); ok(st == 200 and f.read_bytes() == JPG and f.stat().st_mode & 0o077 == 0, "keeps a photo, private")
    ok(photo(b"#!/bin/sh")[0] == 400 and photo(JPG, "text/plain")[0] == 403, "only pictures"); keep, cookie = cookie, ""; ok(photo(JPG)[0] == 401, "and only from a paired phone"); cookie = keep
    ok(call("/type", {"pane": other, "text": "x", "photos": ["../mirror/key.pem"]})[0] == 400 and call("/type", {"pane": other, "text": "x", "photos": ["photo-20260101-000000-00000000.jpg"]})[0] == 400, "only its own photos can be attached")
    old = f.with_name("photo-20200101-000000-00000000.jpg"); old.write_bytes(JPG); os.utime(old, (1, 1)); note = f.with_name("notes.txt"); note.write_text("x"); os.utime(note, (1, 1)); photo(JPG); ok(not old.exists() and note.exists() and f.exists(), "clears away its photos after a month, nothing else")
    ok(call("/type", {"pane": other, "text": "look", "photos": [ph["name"]]})[1]["ok"], "sends a photo"); time.sleep(0.3); o = T("capture-pane", "-p", "-J", "-t", other); ok(f"{f} look" in o, "as its path, then the words")
    n = mirror.News.__new__(mirror.News); n.was = {}; c = lambda s: [dict(kind="chat", pane="%1", title="T", state=s)]; run = lambda *s: [[e["what"] for e in n.look(t, c(x), h)] for t, x, h in s]
    ok(run((0, "busy", 0), (20, "idle", 0), (21, "busy", 0), (25, "idle", 0), (26, "busy", 0), (27, "waiting", 0)) == [[], ["is done"], [], [], [], ["needs you"]], "news: done after a long turn, and needs you")
    n.was = {}; ok(run((0, "busy", 0), (99, "idle", 1), (100, "waiting", 1)) == [[], [], []], "news: quiet while you type at the computer")
    a = call("/news", {"seq": ""})[1]; t0 = time.time(); b = call("/news", {"seq": a["seq"], "hold": 1})[1]; ok(b == a and 0.8 < time.time() - t0 < 3, "news: waits")
    size = lambda: T("display-message", "-p", "-t", demo, "#{window_width}").strip()
    call("/screen", {"pane": demo, "fit": [48, 40]}); time.sleep(0.6); ok(size() == "48", "Fit makes it as wide as the phone")
    ok(next(t for t in core.terminals(plain=False) if t["name"] == "demo")["shown"], "auto-close sees that it is in use")
    call("/leave", {"pane": demo}); time.sleep(0.6); ok(not T("list-clients").strip(), "leaving lets go of it")
    if len(sys.argv) > 1:
        from playwright.sync_api import sync_playwright
        out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); mirror.forget()
        ok(call("/chats")[0] == 401, "Forget phones locks a phone out at once")
        with sync_playwright() as p:
            b = p.chromium.launch(); x = b.new_context(ignore_https_errors=True, viewport={"width": 412, "height": 840}, device_scale_factor=2, has_touch=True, is_mobile=True); g = x.new_page(); errs = []
            g.on("pageerror", lambda e: errs.append(str(e))); g.goto(f"https://127.0.0.1:{PORT}/"); g.click("#ask"); g.wait_for_selector("#number:visible"); g.screenshot(path=out / "pair.png")
            ok(g.text_content("#number") == mirror.waiting()["number"], "page: shows the number"); mirror.answer(mirror.waiting()["id"], True)
            g.wait_for_selector(".chat"); g.screenshot(path=out / "list.png"); ok(g.locator(".chat").count() == 3, "page: lists the terminals")
            new = ["a"]
            def other(r): a = r.fetch(); r.fulfill(response=a, json={**a.json(), "page": new[0]})
            def fresh():
                for _ in range(50):
                    try:
                        if not g.evaluate("window.old"): return
                    except Exception: pass      # just loading
                    time.sleep(0.2)
                ok(False, "page: never loaded again")
            box = lambda s: g.evaluate("s=>{document.querySelector('#text').value=s}", s)
            g.route("**/chats", other); g.reload(); g.wait_for_selector(".chat"); g.evaluate("window.old=1"); time.sleep(3.5); ok(g.evaluate("window.old") == 1, "page: stays while nothing is new"); box("mine")
            new[0] = "b"; time.sleep(4); ok(g.evaluate("window.old") == 1, "page: a newer one waits for what you typed"); box(""); fresh(); g.wait_for_selector(".chat"); ok(True, "page: and then loads itself")
            g.locator(".chat", has_text="tmp").first.click(); g.wait_for_selector("#screen:visible"); time.sleep(0.5); new[0] = "c"; g.evaluate("window.old=1;document.dispatchEvent(new Event('visibilitychange',{bubbles:true}))"); fresh(); g.wait_for_selector("#wrap:visible"); ok(g.evaluate("!!open"), "page: also in a chat, which opens again")
            time.sleep(0.5); g.go_back(); g.wait_for_selector(".chat"); ok(g.evaluate("open") is None, "page: Back still goes to the list"); g.unroute_all(behavior="ignoreErrors"); g.reload(); g.wait_for_selector(".chat")
            d = x.new_cdp_session(g); kept = lambda: [t["pane"] for t in core.arranged(core.terminals(plain=False))]; rows = lambda: g.evaluate("[...document.querySelectorAll('.row')].map(r=>r.dataset.pane)"); a = rows(); finger = lambda kind, y: d.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [] if y is None else [{"x": at["x"] + 20, "y": y}]})
            at = g.locator(".grip").first.bounding_box(); y = at["y"] + 20; finger("touchStart", y)
            for i in range(1, 16): finger("touchMove", y + i * 11); time.sleep(0.02)
            g.screenshot(path=out / "drag.png"); time.sleep(3.5); mid = rows(); finger("touchEnd", None); time.sleep(0.5); b2 = rows()
            ok(mid == b2 == [a[1], a[2], a[0]], f"page: a terminal follows the finger down, also while the list is refreshed {a} {b2}"); ok(kept() == b2, "page: and the computer keeps it"); time.sleep(3.5); ok(rows() == b2 and g.locator(".held").count() == 0, "page: it stays there")
            def pull(row, way, stop=None, hold=False):
                q = g.locator("#chats .row", has_text=row).first.bounding_box(); sx, sy = (q["x"] + 60, q["y"] + 20) if way > 0 else (q["x"] + 300, q["y"] + 20); tip = lambda k, px: d.send("Input.dispatchTouchEvent", {"type": k, "touchPoints": [] if px is None else [{"x": px, "y": sy}]}); far = stop or 220
                tip("touchStart", sx)
                for i in range(1, 12): tip("touchMove", sx + way * far * i / 11); time.sleep(0.015)
                if hold: g.screenshot(path=out / hold)
                tip("touchEnd", None); time.sleep(0.6)
            T("new-session", "-d", "-s", "spare", "-c", "/usr", "bash --norc"); g.locator("#chats .row", has_text="usr").wait_for(); alive = lambda: "spare" in T("list-sessions"); g.evaluate("window.opened=0")
            pull("usr", -1, 70); ok(alive() and g.is_hidden("#undo"), "page: a short swipe does nothing"); pull("usr", 1, hold="swipe0.png"); ok(alive() and g.is_hidden("#undo") and "cannot be woken" not in (g.text_content("#note") or ""), "page: a plain terminal does not sleep")
            pull("usr", -1, hold="swipe1.png"); ok(g.is_visible("#undo") and g.locator("#chats .row", has_text="usr").count() == 0 and alive(), "page: swiped away, not closed yet"); g.screenshot(path=out / "swipe2.png"); g.locator("#undo button").tap(); time.sleep(5.5); ok(alive() and g.locator("#chats .row", has_text="usr").count() == 1, "page: Undo brings it back")
            pull("usr", -1); time.sleep(7); ok(not alive() and g.locator("#chats .row", has_text="usr").count() == 0, "page: closed after 5 seconds"); ok(g.evaluate("open") is None, "page: a swipe does not open it")
            T("new-session", "-d", "-s", "spare", "-c", "/usr", "bash --norc -c 'sleep 999; true'"); g.locator("#chats .row", has_text="usr").wait_for(); time.sleep(1); pull("usr", -1); g.wait_for_selector("#sure[open]"); g.screenshot(path=out / "swipe3.png"); g.tap("#no"); time.sleep(0.5); ok(alive() and g.locator("#chats .row", has_text="usr").count() == 1, "page: asks when something runs, Cancel keeps it"); pull("usr", -1); g.tap("#yes"); time.sleep(4); ok(not alive(), "page: Close does it")
            core.save("closed.json", [dict(sid="s1", agent="claude", title="Old roof", folder="/nowhere", at=int(time.time()), asleep=True, draft="x"), dict(sid="s2", agent="hermes", title="Just closed", folder="/tmp", at=1)]); g.locator("#asleep .row").wait_for(); g.screenshot(path=out / "swipe4.png"); ok(g.locator("#asleep .row").count() == 1, "page: sleeping ones below, not the closed ones")
            g.locator("#asleep .chat").tap(); g.locator("#note", has_text="folder is gone").wait_for(); ok(True, "page: says why one cannot wake"); q = g.locator("#asleep .row").bounding_box(); tip = lambda k, px: d.send("Input.dispatchTouchEvent", {"type": k, "touchPoints": [] if px is None else [{"x": px, "y": q["y"] + 20}]}); tip("touchStart", 320); [tip("touchMove", 320 - 20 * i) for i in range(1, 12)]; tip("touchEnd", None); time.sleep(6.5); ok(g.locator("#asleep .row").count() == 0 and not core.closed()[0]["asleep"], "page: and can be taken out")
            g.locator(".grip").last.focus(); g.keyboard.press("ArrowUp"); time.sleep(0.5); ok(kept() == [a[1], a[0], a[2]], "page: also with the arrow keys"); ok(g.evaluate("open") is None, "page: moving does not open it")
            g.locator(".chat", has_text="tmp").first.click(); g.locator("#screen", has_text="red-42").wait_for(); g.fill("#text", "ls --color /usr; echo from-phone"); g.click("#send")
            g.locator("#screen", has_text=re.compile("from-phone.*from-phone", re.S)).wait_for(); time.sleep(0.6); g.screenshot(path=out / "chat.png")
            ok(int(size()) < 70 and g.evaluate("document.querySelector('#wrap').scrollWidth<=document.querySelector('#wrap').clientWidth+2"), f"page: fits the phone ({size()} letters wide)")
            ok(g.input_value("#text") == "", "page: the box is empty after sending"); g.click("#fit"); time.sleep(1); ok(not T("list-clients").strip(), "page: Fit off is the plain mirror")
            g.go_back(); g.wait_for_selector(".chat")
            g.locator(".chat", has_text=re.compile("python", re.I)).first.click(); g.locator("#screen", has_text="ready").wait_for(); time.sleep(0.8); Path(W, "got").write_bytes(b""); d = x.new_cdp_session(g)
            def swipe(a, z, hold=0):
                d.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": 200, "y": a}]})
                for i in range(1, 11): d.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": 200, "y": a + (z - a) * i / 10}]}); time.sleep(0.02)
                time.sleep(hold); d.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []}); time.sleep(2.5)
            high = g.evaluate("line()"); swipe(200, 500, 0.3); slow = got().count(b"[<64;"); ok(abs(slow - 300 / high) <= 3, f"page: the text follows the finger ({slow} lines for {300 / high:.0f})"); Path(W, "got").write_bytes(b"")
            swipe(200, 500); up = got(); ok(up.count(b"[<64;") > slow * 1.5, f"page: a flick glides on ({up.count(b'[<64;')} lines)"); swipe(500, 200); down = got()[len(up):]; ok(up.count(b"[<64;") >= 4 and b"[<65;" not in up and down.count(b"[<65;") >= 4 and b"[<64;" not in down, f"page: a swipe scrolls it back and forth ({up.count(b'<64')}, {down.count(b'<65')})")
            g.go_back(); g.wait_for_selector(".chat"); ok(not errs, f"page: no errors {errs}"); b.close()
finally:
    srv.terminate(); srv.wait(5); T("kill-server")
print("MIRROR FAILED" if bad else "MIRROR PASS"); sys.exit(bool(bad))
