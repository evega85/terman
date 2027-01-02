#!/usr/bin/env python3
"""TerMan on your phone: a web page with your chats, their live screen, and a box to type in. Runs as terman-mirror.service, off until you turn it on.
Only devices on your own network, only over https, and only after you press Allow for that phone in TerMan. Whoever is paired can type in your
terminals, so a phone's key is as good as your keyboard: only its hash is kept here, and Forget phones ends them all.
The window and this program talk through files in STATE/mirror: ask.json (a phone asks), answer.json (Allow or not), phones.json."""
import fcntl, hashlib, hmac, ipaddress, json, os, pty, re, secrets, socket, ssl, struct, subprocess, sys, termios, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import autoclose, core, quota, talk
from sqlite3 import Error as NoDatabase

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
figures = {"busy": False}


def look_up_quota():
    """New figures when the saved ones are old, also while the TerMan window is closed. In the background: asking the agents takes seconds."""
    def run():
        try:
            quota.get()
        except Exception as e:      # only the figures stay old
            print("terman-mirror: quota", repr(e), file=sys.stderr)
        figures["busy"] = False
    with lock:
        if figures["busy"] or not quota.on() or time.time() - core.load("quota.json", {}).get("looked", 0) < quota.EVERY:
            return
        figures["busy"] = True
    threading.Thread(target=run, daemon=True).start()


def ident(t):
    """This very program: pane and session names come back."""
    return f"{t['pid']} {t['start']}"


def chats():
    keep = ("pane", "title", "agent", "kind", "shown", "busy", "state", "unsent")
    return [{**{k: t[k] for k in keep}, "id": ident(t), "folder": Path(t["folder"]).name, "talk": t["agent"] in ("claude", "hermes") and bool(t["sid"])} for t in core.arranged(core.terminals(plain=False))]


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
pending = {}        # what the phone sent to a Hermes at work, by pane: it shows up in the chat only when Hermes takes it in
stopped = {}        # when Hermes was last told to stop, by pane


def chat(pane):
    """The Claude or Hermes chat in this pane: who = (agent, session name, pid) and what the program notes about it, or None."""
    for _ in range(2):
        t, info = owners.get(pane), {}
        if t and core.alive(t):
            if t["agent"] == "hermes":
                mark = tmux("display-message", "-p", "-t", pane, "#{@mark}\t#{@mark_at}").stdout.rstrip("\n").partition("\t")
                info = core.hermes_info(t["pid"], mark[0], mark[2])
            else:
                info = core.claude_info(t["pid"], t["start"])
        if info.get("sessionId"):
            return (t["agent"], t["name"], t["pid"]), info
        owners.update({t["pane"]: t for t in core.terminals(plain=False) if t["agent"] in ("claude", "hermes")})
    return None


def reader(who, info):
    """Its messages, or None before the first one."""
    return talk.hermes(*core.hermes_note(who[2])) if who[0] == "hermes" else talk.of(info["sessionId"])


def question(pane, who, info):
    """What it asks on its screen now, or None."""
    waits = info.get("status") == "waiting"
    if who[0] == "claude" and not waits:
        return None
    text = tmux("capture-pane", "-p", "-t", pane).stdout
    return talk.panel(text, waits) if who[0] == "hermes" else talk.card(text)


def stop(pane, who):
    """End the turn. Claude does that on Esc, Hermes on Ctrl+C; but Hermes itself closes on Ctrl+C when no turn runs, or on a second one
    within two seconds, and with something typed in its box it only clears that. So look first. True, or why not."""
    if who[0] != "hermes":
        return tmux("send-keys", "-t", pane, "Escape").returncode == 0
    if core.unsent(who[1]):
        return "draft"
    t = talk.hermes(*core.hermes_note(who[2]))
    with lock:
        if time.time() - stopped.get(pane, 0) < 4 or not t or not t.turn():
            return True
        stopped[pane] = time.time()
        return tmux("send-keys", "-t", pane, "C-c").returncode == 0


def typed(pane):
    """What stands in the box of a chat, over all its lines."""
    rows = tmux("capture-pane", "-p", "-N", "-t", pane).stdout.splitlines()
    at = max((n for n, l in enumerate(rows) if "❯" in l), default=None)
    if at is None:
        return ""
    text = rows[at].split("❯", 1)[1]
    for l in rows[at + 1:]:
        if "───" in l:
            break
        text += l
    return " ".join(text.split())


def whole(pane, who, shown):
    """All of a suggestion that Hermes shortened: taken into its box with Tab, read there, and the box emptied again. "" when that did not work."""
    with lock:
        if whole.known.get(pane, ("",))[0] == shown:
            return whole.known[pane][1]
        now = core.suggestion(who[1], who[0])
        if not now or now["text"] != shown:
            return ""
        whole.busy.add(pane)
        try:
            tmux("send-keys", "-t", pane, "Tab")
            end = time.time() + 3
            while not core.unsent(who[1]) and time.time() < end:
                time.sleep(0.05)
            if not core.unsent(who[1]):
                return ""
            time.sleep(0.2)
            text = typed(pane)
            tmux("send-keys", "-t", pane, "C-u")
            while core.unsent(who[1]) and time.time() < end + 2:
                time.sleep(0.05)
        finally:
            whole.busy.discard(pane)
        if not text.startswith(shown[:-1].rstrip()):
            return ""
        whole.known[pane] = (shown, text)
        return text


whole.known, whole.busy = {}, set()


def working(who, info):
    """Is a turn running? Without the marks Hermes's own notes tell."""
    if info.get("status"):
        return info["status"] == "busy"
    t = reader(who, info) if who[0] == "hermes" else None
    return bool(t and t.turn())


class Later:
    """Messages from the phone for a chat at work. They wait here, where you can still change them or take them out, and go in one by one when its turn
    is over. Kept on disk, so a restart does not lose them. A message belongs to the program it was sent to: with that gone, it is dropped."""
    def __init__(self):
        self.lock, self.free, self.all = threading.RLock(), {}, core.load("later.json", {})
        threading.Thread(target=self.watch, daemon=True).start()

    def save(self):
        self.all = {k: v for k, v in self.all.items() if v}
        core.save("later.json", self.all)

    def add(self, pane, pid, text, photos):
        with self.lock:
            self.all.setdefault(pane, []).append(dict(id=secrets.token_hex(6), pid=pid, text=text, photos=photos))
            self.save()

    def of(self, pane, pid):
        with self.lock:
            return [m for m in self.all.get(pane, []) if m["pid"] == pid]

    def take(self, pane, key):
        """Take it out of the line; None when it is not there any more."""
        with self.lock:
            m = next((m for m in self.all.get(pane, []) if m["id"] == key), None)
            if m:
                self.all[pane].remove(m)
                self.save()
            return m

    def send(self, pane, who, m):
        """m was taken out just before; back to the front when it could not be typed."""
        ok = type_in(pane, m["text"], m["photos"], wait=who[0] != "hermes")
        with self.lock:
            self.free[pane] = time.time() + 5      # a moment before the chat says that it works
            if not ok:
                self.all.setdefault(pane, []).insert(0, m)
                self.save()
        if ok and who[0] == "hermes" and m["text"].strip():
            pending.setdefault(pane, []).append((m["text"], time.time()))
        touch(pane)
        return ok

    def look(self, now):
        for pane in list(self.all):
            c = chat(pane) if there(pane) else None
            if not c or not self.of(pane, c[0][2]):
                with self.lock:
                    self.all.pop(pane, None)
                    self.save()
                continue
            who, info = c
            if working(who, info) or question(pane, who, info) or pane in whole.busy or core.unsent(who[1]):
                self.free[pane] = now + 1.5      # free for a moment before something goes in
            elif now >= self.free.setdefault(pane, now + 1.5):
                with self.lock:
                    m = self.take(pane, self.all[pane][0]["id"]) if self.all.get(pane) else None
                if m:
                    self.send(pane, who, m)

    def watch(self):
        while True:
            time.sleep(0.5)
            if not self.all:
                continue
            try:
                self.look(time.time())
            except Exception as e:      # one bad look must not end the watching
                print("terman-mirror: later", repr(e), file=sys.stderr)


def doubts(t, sleep):
    """(what to ask before this one is ended, why it cannot sleep)"""
    if t["kind"] != "chat":
        return ["Something is running in it, and that stops."] if t["busy"] else [], "A plain terminal cannot be woken again. Swipe the other way to close it."
    c, out, cannot = chat(t["pane"]), [], ""
    if c:
        who, info = c
        if question(t["pane"], who, info):
            out.append("It is waiting for your answer.")
        elif working(who, info):
            out.append("It is working right now, and that stops.")
        try:
            r = reader(who, info)
            if r:
                r.fresh(20)
            if not r or not r.last(1)["items"]:
                cannot = "Nothing was said in it yet, so there is nothing to wake. Swipe the other way to close it."
        except NoDatabase:
            pass
        if who[0] == "claude" and not cannot and autoclose.wakes(t["sid"], time.time()):
            out.append("It has a wake-up or a repeating check planned, and that will not run.")
    if not t["sid"]:
        cannot = cannot or "TerMan does not know which conversation this is, so it could not wake it again."
    if t["state"] == "shell":
        out.append("A background job is running in it, and that stops.")
    if t["unsent"] or later.of(t["pane"], t["pid"]):
        out.append("It has a message that was not sent yet. " + ("You get it back when you wake it." if sleep else "That will be lost."))
    if t["keep"]:
        out.append("It is set to Keep open.")
    return out, cannot


def end(t, sleep):
    """Put it to sleep or close it. True when it is gone."""
    pane, left = t["pane"], dict(asleep=False)
    mine = later.of(pane, t["pid"])
    if sleep:
        left = dict(asleep=True, draft="\n\n".join(x for x in (*[m["text"] for m in mine], typed(pane) if t["unsent"] else "") if x), photos=[p for m in mine for p in m["photos"]])
    c = chat(pane)
    if c and c[0][0] == "hermes" and working(*c):      # its turns run in a service of its own and would go on
        stop(pane, c[0])
        until = time.time() + 5
        while working(*(chat(pane) or c)) and time.time() < until:
            time.sleep(0.2)
    return core.close(t, **left)


waking = threading.Lock()


def wake(sid):
    """Start a sleeping chat again, without a window on the computer: the chat for the phone with what was left to send, or why not."""
    with waking:
        here = lambda: next((c for c in core.terminals(plain=False) if c["sid"] == sid), None)
        c = next((c for c in core.closed() if c["sid"] == sid and c.get("asleep")), None)
        t = here()
        if not t:
            if not c:
                return "It is not asleep any more."
            if not Path(c["folder"]).is_dir():
                return "Its folder is gone or not connected, so it cannot be woken."
            name, until = core.new_hidden(c["folder"], sid, c["agent"]), time.time() + 30
            while name and time.time() < until:
                t = next((x for x in core.terminals(plain=False) if x["name"] == name), None)
                if not t or t["agent"] and (t["sid"] or c["agent"] == "agy"):
                    break
                time.sleep(0.3)
            if not t:
                return "It did not start. It is still asleep."
        core.awake(sid)
        row = next((x for x in chats() if x["pane"] == t["pane"]), None)
        photos = [p for p in (c or {}).get("photos", []) if (PHOTOS / p).is_file()]
        return dict(chat=row, draft=(c or {}).get("draft", ""), photos=photos) if row else "It did not start."


def undelivered(pane, items, busy):
    """Messages from the phone that are not in the chat yet."""
    flat = lambda s: "".join(s.split())
    mine = [(i["at"] / 1000, flat(i["text"])) for i in items if i["k"] == "me"]
    left = [(text, at) for text, at in pending.get(pane, []) if (busy or time.time() - at < 15) and not any(t > at - 5 and flat(text)[:200] in said for t, said in mine)]
    if pane in pending:
        pending[pane] = left
    return [text for text, _ in left]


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


def attach(pane, name, wait):
    """Claude Code and agy turn the pasted path of a picture into an attachment. That takes them a moment: wait until it shows.
    Hermes leaves it as it is and takes the picture when the message is sent."""
    count = lambda: len(re.findall(r"\[Image #\d+\]|media attached", tmux("capture-pane", "-p", "-t", pane).stdout))
    before, buf = count(), f"terman-{secrets.token_hex(4)}"
    if tmux("set-buffer", "-b", buf, "--", str(PHOTOS / name)).returncode or tmux("paste-buffer", "-p", "-d", "-b", buf, "-t", pane).returncode:
        return False
    end = time.time() + (5 if wait else 0)
    while time.time() < end and count() <= before:
        time.sleep(0.1)
    tmux("send-keys", "-t", pane, "Space")      # so the next path or the text does not stick to it
    time.sleep(0.2)
    return True


def type_in(pane, text, photos=(), wait=True):
    """Paste as one piece, so several lines stay one message, then Enter."""
    if not all([attach(pane, p, wait) for p in photos]):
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
            look_up_quota()
            saved = core.load("quota.json", {})
            running = {t["sid"] for t in core.terminals(plain=False)}
            asleep = [{**{k: c[k] for k in ("sid", "title", "agent", "at")}, "folder": Path(c["folder"]).name, "draft": bool(c.get("draft") or c.get("photos"))}
                      for c in core.closed() if c.get("asleep") and c["sid"] not in running][:30]
            return self.reply({"asleep": asleep, "page": hashlib.sha256(PAGE.read_bytes()).hexdigest()[:16], "chats": chats(), "quota": saved.get("agents", {}) if core.load("settings.json", {}).get("quota", True) else {}})
        if self.path == "/news":
            return self.reply(news.since(d.get("seq", ""), min(d["hold"], 300) if type(d.get("hold")) is int else 300))
        if self.path == "/order":
            now = {t["pane"]: t["key"] for t in core.terminals(plain=False)}
            if not isinstance(d.get("panes"), list) or not all(isinstance(p, str) for p in d["panes"]):
                return self.reply({"error": "bad request"}, 400)
            core.arrange([now[p] for p in dict.fromkeys(d["panes"]) if p in now])
            return self.reply({"ok": True})
        if self.path == "/wake" and isinstance(d.get("sid"), str):
            r = wake(d["sid"])
            return self.reply({"ok": False, "why": r} if isinstance(r, str) else {"ok": True, **r})
        if self.path == "/forget" and isinstance(d.get("sid"), str):
            core.awake(d["sid"])
            return self.reply({"ok": True})
        if self.path == "/end" and d.get("do") in ("sleep", "close"):
            t, sleep = next((t for t in core.terminals(plain=False) if t["pane"] == d.get("pane") and ident(t) == d.get("id")), None), d["do"] == "sleep"
            if not t:
                return self.reply({"ok": True})
            doubt, cannot = doubts(t, sleep)
            if sleep and cannot:
                return self.reply({"ok": False, "cannot": cannot})
            if doubt and d.get("sure") is not True:
                return self.reply({"ok": False, "ask": doubt})
            return self.reply({"ok": True if d.get("check") else end(t, sleep)})
        pane = d.get("pane")
        if not there(pane):
            return self.reply({"error": "gone"}, 404)
        if self.path == "/screen":
            return self.screen(pane, d)
        if self.path == "/talk":
            return self.talk(pane, d)
        if self.path == "/step":
            c = chat(pane)
            try:
                t = c and reader(*c)
                s = t and t.detail(d.get("id"))
            except NoDatabase:
                s = None
            return self.reply(s or {"error": "not here"}, 200 if s else 400)
        if self.path == "/leave":
            fit.release(pane)
            return self.reply({})
        photos = d.get("photos", [])
        if self.path == "/type" and isinstance(d.get("text"), str) and isinstance(photos, list) and len(photos) <= 10 \
                and all(isinstance(p, str) and PHOTO.fullmatch(p) and (PHOTOS / p).is_file() for p in photos):
            c = chat(pane)
            q = question(pane, *c) if c and d.get("talk") else None
            if q and not (q.get("free") and d["text"].strip() and not photos and d.get("card") == q["tag"]):      # Enter would answer the question on its screen
                return self.reply({"ok": False, "why": "question"})
            if d.get("hint") and (not c or (core.suggestion(c[0][1], c[0][0]) or {}).get("text") != d["hint"]):      # its moment has passed
                return self.reply({"ok": False, "why": "gone"})
            if c and d.get("talk") and not q and d["text"][:1] not in ("/", "!") and (working(*c) or later.of(pane, c[0][2])):
                later.add(pane, c[0][2], d["text"], photos)
                touch(pane)
                return self.reply({"ok": True})
            ok = type_in(pane, d["text"], photos, wait=not c or c[0][0] != "hermes")
            if ok and c and c[0][0] == "hermes" and not q and d["text"].strip() and d["text"][0] not in "/!":
                pending.setdefault(pane, []).append((d["text"], time.time()))
            touch(pane)
            return self.reply({"ok": ok})
        if self.path == "/later" and d.get("do") in ("take", "now") and isinstance(d.get("id"), str):
            c = chat(pane)
            if c and d["do"] == "now" and question(pane, *c):
                return self.reply({"ok": False, "why": "question"})
            m = later.take(pane, d["id"]) if c else None
            touch(pane)
            if not m:
                return self.reply({"ok": False, "why": "gone"})
            return self.reply({"ok": later.send(pane, c[0], m)} if d["do"] == "now" else {"ok": True, "text": m["text"], "photos": m["photos"]})
        if self.path == "/whole" and isinstance(d.get("hint"), str):
            c = chat(pane)
            return self.reply({"text": whole(pane, c[0], d["hint"]) if c and c[0][0] == "hermes" else ""})
        if self.path == "/stop":
            c = chat(pane)
            ok = stop(pane, c[0]) if c else False
            touch(pane)
            return self.reply({"ok": ok is True, "why": ok if isinstance(ok, str) else ""})
        if self.path == "/scroll" and type(d.get("turns")) is int:
            ok = scroll(pane, d["turns"])
            touch(pane)
            return self.reply({"ok": ok})
        if self.path == "/key" and d.get("key") in KEYS:
            if "card" in d:
                c = chat(pane)
                q = question(pane, *c) if c else None
                if not q or q["tag"] != d["card"]:      # another question came up meanwhile
                    return self.reply({"ok": False})
            ok = tmux("send-keys", "-t", pane, d["key"]).returncode == 0
            touch(pane)
            return self.reply({"ok": ok})
        self.reply({"error": "bad request"}, 400)

    def talk(self, pane, d):
        """The last messages of a chat; answers when something changed, or after 15 seconds."""
        want = min(max(d["want"], 20), 5000) if type(d.get("want")) is int else 80
        end = time.time() + 15
        while True:
            c = chat(pane)
            if not c:
                return self.reply({"none": True})
            who, info = c
            state, since, q = info.get("status", ""), info.get("statusUpdatedAt", 0) / 1000, question(pane, *c)
            try:
                t = reader(*c)
                if t:
                    t.fresh(want)
                if who[0] == "hermes" and t:
                    if not state and (began := t.turn()):      # without the marks
                        state, since = "busy", began
            except NoDatabase as e:      # not as we know it: the terminal view still works
                print("terman-mirror: hermes", repr(e), file=sys.stderr)
                return self.reply({"none": True})
            if who[0] == "hermes":      # its red mark can also mean that the turn failed; then there is nothing to answer
                state = "waiting" if q else "idle" if state == "waiting" else state
            s = dict(t.last(want) if t else dict(items=[], more=False, queued=[]), state=state, since=since, card=q, draft="" if q or pane in whole.busy else core.unsent(who[1])[:300],
                     hint=None if q or state in ("busy", "waiting") else core.suggestion(who[1], who[0]))
            if who[0] == "hermes":
                s["queued"] = undelivered(pane, s["items"], state == "busy")
            s["queued"] = [dict(id="", text=text, pics=0) for text in s["queued"]] + [dict(id=m["id"], text=m["text"], pics=len(m["photos"])) for m in later.of(pane, who[2])]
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
    fit, news, later = Fit(), News(), Later()
    Server((os.environ.get("TERMAN_MIRROR_BIND", "0.0.0.0"), PORT), certificate()).serve_forever()
