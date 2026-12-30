#!/usr/bin/env python3
"""TerMan on your phone: a web page with your chats, their live screen, and a box to type in. Runs as terman-mirror.service, off until you turn it on.
Only devices on your own network, only over https, and only after you press Allow for that phone in TerMan. Whoever is paired can type in your
terminals, so a phone's key is as good as your keyboard: only its hash is kept here, and Forget phones ends them all.
The window and this program talk through files in STATE/mirror: ask.json (a phone asks), answer.json (Allow or not), phones.json."""
import fcntl, hashlib, hmac, ipaddress, json, os, pty, re, secrets, socket, ssl, struct, subprocess, sys, termios, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core, talk

PORT = int(os.environ.get("TERMAN_MIRROR_PORT", 8557))
DIR = core.STATE / "mirror"
PHOTOS = core.STATE / "photos"
PHOTO = re.compile(r"photo-\d{8}-\d{6}-[0-9a-f]{8}\.(jpg|png)")
KEEP_DAYS = 30
PAGE = Path(__file__).resolve().parent / "mirror.html"
KEYS = {"Enter", "Escape", "Up", "Down", "Left", "Right", "Tab", "BTab", "Space", "BSpace", "PPage", "NPage", "C-End", "C-c", *"123456789"}
ASK_FOR = 120       # seconds a phone waits for Allow
HISTORY = 300       # lines above the screen
lock, asking = threading.Lock(), {}
touched, moved = {}, threading.Condition()       # when something was last typed or scrolled, by pane; wakes those who wait for its screen


# --- files shared with the window ---------------------------------------------------------------------------------
def write(name, data):
    DIR.mkdir(parents=True, exist_ok=True)
    DIR.chmod(0o700)
    tmp = DIR / f"{name}.{secrets.token_hex(4)}.new"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(data, f)
    tmp.replace(DIR / name)


def read(name, default):
    try:
        return json.loads((DIR / name).read_text())
    except (OSError, ValueError):
        return default


def waiting():
    """The phone that asks to be let in now, or None. For the window."""
    a = read("ask.json", None)
    return a if a and time.time() - a["at"] < ASK_FOR and read("answer.json", {}).get("id") != a["id"] else None


def answer(ask_id, yes):
    write("answer.json", {"id": ask_id, "yes": bool(yes)})


def phones():
    return read("phones.json", [])


def forget():
    write("phones.json", [])


def address():
    """This computer's address on the home network; nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return f"https://{s.getsockname()[0]}:{PORT}"
        except OSError:
            return ""


def switch(on=None):
    """Is it running? With on given: turn it on or off, also for the next start. True or False, or a text why not."""
    ctl = ("systemctl", "--user")
    if on is not None:
        r = core.run(*ctl, "enable" if on else "disable", "--now", "terman-mirror.service")
        if r.returncode:
            return "The phone mirror is not set up. Run install.sh again."
    return core.run(*ctl, "is-active", "terman-mirror.service").stdout.strip() == "active"


# --- pairing --------------------------------------------------------------------------------------------------------
def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def known(key):
    return bool(key) and any([hmac.compare_digest(digest(key), p["hash"]) for p in phones()])


def ask(ip, agent):
    """A phone asks to be let in. One at a time, so nobody can bury the window in questions. The number shows on both screens."""
    with lock:
        if asking and time.time() - asking["at"] < ASK_FOR and "done" not in asking:
            return None
        asking.clear()
        asking.update(id=secrets.token_hex(16), number=f"{secrets.randbelow(9000) + 1000}", at=time.time(), ip=ip)
        name = re.search(r"Android [\d.]+(?:; [^;)]+)?|iPhone|iPad", agent or "") or re.search("Windows|Macintosh|Linux", agent or "")
        write("ask.json", dict(id=asking["id"], number=asking["number"], at=asking["at"], ip=ip, name=name[0] if name else "A device"))
        return dict(id=asking["id"], number=asking["number"])


def collect(ask_id, ip):
    """The phone looks if it was allowed. The key is handed out once, to the address that asked."""
    with lock:
        if not asking or not hmac.compare_digest(str(ask_id), asking["id"]) or ip != asking["ip"] or "done" in asking:
            return "no", ""
        if time.time() - asking["at"] > ASK_FOR:
            asking["done"] = True
            return "no", ""
        a = read("answer.json", {})
        if a.get("id") != asking["id"]:
            return "wait", ""
        asking["done"] = True
        if a.get("yes") is not True:
            return "no", ""
        key = secrets.token_urlsafe(32)
        write("phones.json", [*phones(), dict(hash=digest(key), name=read("ask.json", {}).get("name", ""), at=int(time.time()))])
        return "yes", key


# --- the terminals --------------------------------------------------------------------------------------------------
def chats():
    keep = ("pane", "title", "agent", "kind", "shown", "busy", "state", "unsent")
    return [{**{k: t[k] for k in keep}, "folder": Path(t["folder"]).name, "talk": t["agent"] == "claude" and bool(t["sid"])} for t in core.terminals(plain=False)]


def tmux(*cmd):
    return core.run(*core.TMUX, *cmd)


def touch(pane):
    with moved:
        touched[pane] = time.time()
        moved.notify_all()


def there(pane):
    """A tmux pane id is never used twice, so a message cannot land in another chat."""
    return bool(re.fullmatch(r"%\d+", str(pane))) and pane in tmux("list-panes", "-a", "-F", "#{pane_id}").stdout.split()


owners = {}


def claude(pane):
    """The Claude chat in this pane: its session name and what Claude notes about it, or None."""
    for _ in range(2):
        t = owners.get(pane)
        info = core.claude_info(t["pid"], t["start"]) if t and os.path.exists(f"/proc/{t['pid']}") else {}
        if info.get("sessionId"):
            return t["name"], info
        owners.update({t["pane"]: t for t in core.terminals(plain=False) if t["agent"] == "claude"})
    return None


def question(pane):
    return talk.card(tmux("capture-pane", "-p", "-t", pane).stdout)


def screen(pane):
    head = tmux("display-message", "-p", "-t", pane, "#{pane_width} #{cursor_x} #{cursor_y} #{pane_height} #{cursor_flag} #{alternate_on}").stdout.split()
    if len(head) != 6:
        return None
    w, x, y, h, on, full = map(int, head)
    text = tmux("capture-pane", "-e", "-p", *([] if full else ["-S", f"-{HISTORY}"]), "-t", pane).stdout
    return dict(width=w, full=bool(full), x=x, up=h - 1 - y if on else -1, text=text)


def scroll(pane, turns):
    """Programs that fill the screen (Claude Code, agy) keep what is above it to themselves, tmux has no history of them. They scroll with the
    mouse wheel, so that is what they get: turns of it, up when positive. One that does not know the mouse gets Page Up and Page Down."""
    f = tmux("display-message", "-p", "-t", pane, "#{alternate_on} #{mouse_any_flag} #{mouse_sgr_flag} #{pane_width} #{pane_height}").stdout.split()
    if len(f) != 5 or f[0] != "1" or not turns:
        return False
    if f[1:3] != ["1", "1"]:
        return tmux("send-keys", "-t", pane, "PPage" if turns > 0 else "NPage").returncode == 0
    wheel = f"\x1b[<{64 if turns > 0 else 65};{int(f[3]) // 2};{max(int(f[4]) // 3, 1)}M" * min(abs(turns), 60)
    return tmux("send-keys", "-t", pane, "-H", *(f"{b:02x}" for b in wheel.encode())).returncode == 0


def store(data):
    """Keep a photo from the phone; its name, or None if it is not a picture. Ours are deleted after KEEP_DAYS."""
    kind = "jpg" if data[:3] == b"\xff\xd8\xff" else "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else None
    if not kind:
        return None
    PHOTOS.mkdir(parents=True, exist_ok=True)
    PHOTOS.chmod(0o700)
    for f in PHOTOS.iterdir():
        if PHOTO.fullmatch(f.name) and time.time() - f.stat().st_mtime > KEEP_DAYS * 86400:
            f.unlink()
    name = f"photo-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(4)}.{kind}"
    with open(os.open(PHOTOS / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(data)
    return name


def attach(pane, name):
    """Claude Code and agy turn the pasted path of a picture into an attachment. That takes them a moment: wait until it shows."""
    count = lambda: len(re.findall(r"\[Image #\d+\]|media attached", tmux("capture-pane", "-p", "-t", pane).stdout))
    before, buf = count(), f"terman-{secrets.token_hex(4)}"
    if tmux("set-buffer", "-b", buf, "--", str(PHOTOS / name)).returncode or tmux("paste-buffer", "-p", "-d", "-b", buf, "-t", pane).returncode:
        return False
    end = time.time() + 5
    while time.time() < end and count() <= before:
        time.sleep(0.1)
    tmux("send-keys", "-t", pane, "Space")      # so the next path or the text does not stick to it
    time.sleep(0.2)
    return True


def type_in(pane, text, photos=()):
    """Paste as one piece, so several lines stay one message, then Enter."""
    if not all([attach(pane, p) for p in photos]):
        return False
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text.replace("\r\n", "\n").replace("\r", "\n"))
    if text:
        buf = f"terman-{secrets.token_hex(4)}"
        if tmux("set-buffer", "-b", buf, "--", text).returncode or tmux("paste-buffer", "-p", "-d", "-b", buf, "-t", pane).returncode:
            return False
        time.sleep(0.5)
    return tmux("send-keys", "-t", pane, "Enter").returncode == 0


class Fit:
    """Makes a chat as wide as the phone while the phone looks at it: a silent tmux client of that size. tmux itself gives the size back
    when this ends, or as soon as you type at the computer."""
    def __init__(self):
        self.held, self.lock = {}, threading.Lock()
        threading.Thread(target=self.sweep, daemon=True).start()

    def hold(self, pane, cols, rows):
        with self.lock:
            h = self.held.get(pane)
            if h and h["size"] == (cols, rows) and h["proc"].poll() is None:
                h["at"] = time.time()
                return
            self.drop(pane)
            name = tmux("display-message", "-p", "-t", pane, "#{session_id}").stdout.strip()
            master, slave = pty.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            env = {k: v for k, v in os.environ.items() if k != "TMUX"} | {"TERM": "xterm-256color"}
            proc = subprocess.Popen([*core.TMUX, "attach", "-t", name], stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=True)
            os.close(slave)
            threading.Thread(target=self.drain, args=(master,), daemon=True).start()
            self.held[pane] = dict(size=(cols, rows), proc=proc, at=time.time())

    @staticmethod
    def drain(fd):
        try:
            while os.read(fd, 65536):
                pass
        except OSError:
            pass
        os.close(fd)

    def drop(self, pane):
        h = self.held.pop(pane, None)
        if h:
            h["proc"].terminate()
            try:
                h["proc"].wait(3)
            except subprocess.TimeoutExpired:
                h["proc"].kill()

    def release(self, pane):
        with self.lock:
            self.drop(pane)

    def sweep(self):
        while True:
            time.sleep(5)
            with self.lock:
                for pane in [p for p, h in self.held.items() if time.time() - h["at"] > 40 or h["proc"].poll() is not None]:
                    self.drop(pane)


class News:
    """Tells the phone app when a chat needs you or is done. Looks only while an app waits for it."""
    def __init__(self):
        self.boot, self.events, self.n, self.wait, self.asked, self.was = secrets.token_hex(4), [], 0, threading.Condition(), 0, {}
        threading.Thread(target=self.watch, daemon=True).start()

    def look(self, now, items, here):
        """One look at the chats. here: you typed at the computer a moment ago, so the phone can stay quiet."""
        out, was = [], self.was
        self.was = {}
        for t in items:
            if t["kind"] != "chat":
                continue
            old, since = was.get(t["pane"], (None, now))
            state = t["state"]
            self.was[t["pane"]] = (state, since if state == old else now)
            if old is None or state == old or here:
                continue
            if state == "waiting":
                out.append(dict(pane=t["pane"], title=t["title"], what="needs you"))
            elif state == "idle" and old == "busy" and now - since >= 15:      # after a quick turn you are still looking
                out.append(dict(pane=t["pane"], title=t["title"], what="is done"))
        return out

    def watch(self):
        while True:
            time.sleep(3)
            if time.time() - self.asked > 20:
                self.was = {}
                continue
            try:
                mine = {str(h["proc"].pid) for h in list(fit.held.values())}
                seen = [l.split() for l in tmux("list-clients", "-F", "#{client_pid} #{client_activity}").stdout.splitlines()]
                new = self.look(time.time(), core.terminals(plain=False), any(p not in mine and time.time() - int(at) < 60 for p, at in seen))
            except Exception as e:      # one bad look must not end the watching
                print("terman-mirror: news", repr(e), file=sys.stderr)
                continue
            if new:
                with self.wait:
                    for e in new:
                        self.n += 1
                        self.events.append({**e, "n": self.n})
                    self.events = self.events[-50:]
                    self.wait.notify_all()

    def since(self, seq, hold):
        """What happened after seq ("" the first time: nothing yet), or an empty list after hold seconds."""
        boot, _, n = str(seq).partition(":")
        n = int(n) if boot == self.boot and n.isdigit() else self.n
        end = time.time() + hold
        with self.wait:
            while True:
                self.asked = time.time()
                new = [e for e in self.events if e["n"] > n]
                if new or seq == "" or time.time() >= end:
                    return dict(seq=f"{self.boot}:{self.n}", events=new)
                self.wait.wait(min(10, max(end - time.time(), 0.01)))


# --- the web page -----------------------------------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    wbufsize, disable_nagle_algorithm = -1, True       # an answer leaves in one piece, at once
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "TerMan", ""

    def log_message(self, *a):
        pass

    def reply(self, data, code=200, kind="application/json", extra=()):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                      "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()

    def allowed(self):
        """Own network only, and never a request another web page made: those carry its name in Origin, or a name instead of an address in Host."""
        ip, host = ipaddress.ip_address(self.client_address[0]), self.headers.get("Host", "")
        try:
            ipaddress.ip_address(host.rsplit(":", 1)[0])
        except ValueError:
            return False
        origin = self.headers.get("Origin")
        return ip.is_private and (origin is None or origin == f"https://{host}")

    def paired(self):
        m = re.search(r"(?:^|;\s*)terman=([\w-]+)", self.headers.get("Cookie", ""))
        return known(m[1] if m else "")

    def do_GET(self):
        if not self.allowed():
            return self.reply({"error": "refused"}, 403)
        if self.path == "/":
            return self.reply(PAGE.read_bytes(), kind="text/html; charset=utf-8")
        self.reply({"error": "not here"}, 404)

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = -1
        if not self.allowed() or self.headers.get("Content-Type") != ("application/octet-stream" if self.path == "/photo" else "application/json") \
                or not 0 <= size <= (20_000_000 if self.path == "/photo" else 100_000):
            self.close_connection = True
            return self.reply({"error": "refused"}, 403)
        if self.path == "/photo":
            if not self.paired():
                self.close_connection = True
                return self.reply({"error": "pair"}, 401)
            name = store(self.rfile.read(size))
            return self.reply({"name": name} if name else {"error": "not a picture"}, 200 if name else 400)
        try:
            d = json.loads(self.rfile.read(size) or b"{}")
            assert isinstance(d, dict)
        except (ValueError, AssertionError):
            return self.reply({"error": "bad request"}, 400)
        ip = self.client_address[0]
        if self.path == "/ask":
            a = ask(ip, self.headers.get("User-Agent"))
            return self.reply(a or {"error": "busy"}, 200 if a else 429)
        if self.path == "/allowed":
            state, key = collect(d.get("id", ""), ip)
            cookie = [("Set-Cookie", f"terman={key}; Path=/; Max-Age=31536000; Secure; HttpOnly; SameSite=Strict")] if key else []
            return self.reply({"state": state}, extra=cookie)
        if not self.paired():
            return self.reply({"error": "pair"}, 401)
        if self.path == "/chats":
            saved = core.load("quota.json", {})
            return self.reply({"chats": chats(), "quota": saved.get("agents", {}) if core.load("settings.json", {}).get("quota", True) else {}})
        if self.path == "/news":
            return self.reply(news.since(d.get("seq", ""), min(d["hold"], 300) if type(d.get("hold")) is int else 300))
        pane = d.get("pane")
        if not there(pane):
            return self.reply({"error": "gone"}, 404)
        if self.path == "/screen":
            return self.screen(pane, d)
        if self.path == "/talk":
            return self.talk(pane, d)
        if self.path == "/step":
            c = claude(pane)
            t = c and talk.of(c[1]["sessionId"])
            s = t and t.detail(d.get("id"))
            return self.reply(s or {"error": "not here"}, 200 if s else 400)
        if self.path == "/leave":
            fit.release(pane)
            return self.reply({})
        photos = d.get("photos", [])
        if self.path == "/type" and isinstance(d.get("text"), str) and isinstance(photos, list) and len(photos) <= 10 \
                and all(isinstance(p, str) and PHOTO.fullmatch(p) and (PHOTOS / p).is_file() for p in photos):
            c = claude(pane) if d.get("talk") else None
            if c and c[1].get("status") == "waiting":      # Enter would answer the question on its screen
                return self.reply({"ok": False, "why": "question"})
            ok = type_in(pane, d["text"], photos)
            touch(pane)
            return self.reply({"ok": ok})
        if self.path == "/scroll" and type(d.get("turns")) is int:
            ok = scroll(pane, d["turns"])
            touch(pane)
            return self.reply({"ok": ok})
        if self.path == "/key" and d.get("key") in KEYS:
            if "card" in d and question(pane)["tag"] != d["card"]:      # another question came up meanwhile
                return self.reply({"ok": False})
            ok = tmux("send-keys", "-t", pane, d["key"]).returncode == 0
            touch(pane)
            return self.reply({"ok": ok})
        self.reply({"error": "bad request"}, 400)

    def talk(self, pane, d):
        """The last messages of a Claude chat; answers when something changed, or after 15 seconds."""
        want = min(max(d["want"], 20), 5000) if type(d.get("want")) is int else 80
        end = time.time() + 15
        while True:
            c = claude(pane)
            if not c:
                return self.reply({"none": True})
            name, info = c
            state, t = info.get("status", ""), talk.of(info["sessionId"])
            if t:
                t.fresh(want)
            s = dict(t.last(want) if t else dict(items=[], more=False, queued=[]), state=state, since=info.get("statusUpdatedAt", 0) / 1000,
                     card=question(pane) if state == "waiting" else None, draft="" if state == "waiting" else core.unsent(name)[:300])
            tag = hashlib.sha256(json.dumps(s).encode()).hexdigest()[:16]
            if tag != d.get("tag") or time.time() > end:
                return self.reply({**s, "tag": tag, "now": time.time()} if tag != d.get("tag") else {"tag": tag})
            with moved:
                moved.wait(0.1 if time.time() - touched.get(pane, 0) < 1.5 else 0.4)

    def screen(self, pane, d):
        """Answers as soon as the screen differs from what the phone has, or after 15 seconds."""
        size = d.get("fit")
        if isinstance(size, list) and len(size) == 2 and all(type(n) is int for n in size):
            fit.hold(pane, min(max(size[0], 30), 250), min(max(size[1], 10), 100))
        else:
            fit.release(pane)
        end = time.time() + 15
        while True:
            s = screen(pane)
            if s is None:
                return self.reply({"error": "gone"}, 404)
            tag = hashlib.sha256(json.dumps(s).encode()).hexdigest()[:16]
            if tag != d.get("tag") or time.time() > end:
                return self.reply({**s, "tag": tag} if tag != d.get("tag") else {"tag": tag})
            with moved:       # quick looks just after you did something, otherwise a few a second
                fresh = time.time() - touched.get(pane, 0) < 1.5
                moved.wait(0.03 if fresh else 0.3)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, where, tls):
        self.tls = tls
        super().__init__(where, Handler)

    def get_request(self):
        s, a = super().get_request()
        s.settimeout(40)
        return self.tls.wrap_socket(s, server_side=True, do_handshake_on_connect=False), a       # the handshake is done in that phone's own thread

    def handle_error(self, request, client_address):
        e = sys.exc_info()[1]
        if not isinstance(e, (OSError, ssl.SSLError)):      # a phone that went away is normal
            super().handle_error(request, client_address)


def certificate():
    """Its own certificate, made once. The phone warns about it the first time, because no company vouches for it."""
    cert, key = DIR / "cert.pem", DIR / "key.pem"
    if not (cert.exists() and key.exists()):
        write("phones.json", phones())      # makes the folder, private
        old = os.umask(0o077)
        try:
            subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "3650", "-subj", "/CN=TerMan",
                            "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
        finally:
            os.umask(old)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(cert, key)
    return tls


if __name__ == "__main__":
    fit, news = Fit(), News()
    Server((os.environ.get("TERMAN_MIRROR_BIND", "0.0.0.0"), PORT), certificate()).serve_forever()
