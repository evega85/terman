"""TerMan's working parts, no window: what terminals are open, their memory, and open / close / reopen.
Chats run in tmux (see bin/ccs), so closing a window only hides them. Windows open in the terminal program picked in TerMan (Warp, WezTerm, Konsole, Kitty), or the next one if it cannot.
TERMAN_TMUX, TERMAN_STATE, TERMAN_WEZ, TERMAN_WARP, TERMAN_KONSOLE, TERMAN_KITTY and TERMAN_WARP_CONF let the tests use their own tmux, folder and terminal."""
import glob, json, os, re, shlex, shutil, signal, subprocess, tempfile, threading, time, tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
CCS = str(HERE / "bin" / "ccs")
CCS_RESUME = str(Path(CCS).with_name("ccs-resume"))
TMUX = shlex.split(os.environ.get("TERMAN_TMUX", "tmux"))
WEZ = shlex.split(os.environ.get("TERMAN_WEZ", "wezterm"))
WARP = shlex.split(os.environ.get("TERMAN_WARP", "warp-terminal"))
KONSOLE = shlex.split(os.environ.get("TERMAN_KONSOLE", "konsole"))
KITTY = shlex.split(os.environ.get("TERMAN_KITTY", "kitty"))
WARP_TAB = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "warp-terminal/tab_configs/terman_show.toml"
STATE = Path(os.environ.get("TERMAN_STATE", Path.home() / ".local/state/terman"))
SESSIONS = Path.home() / ".claude/sessions"
AGENTS = {"claude", "agy", "hermes"}
AGY = Path.home() / ".gemini/antigravity-cli"
HERMES = Path.home() / ".hermes"
MARKS = {"✅": "idle", "⏳": "busy", "🔵": "shell", "🔴": "waiting"}      # marks/agent-mark.sh and marks/hermes
SHELLS = {"bash", "zsh", "fish", "sh"}


def run(*cmd, env=None, timeout=10):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace",
                              env={**os.environ, **(env or {})})
    except (OSError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(cmd, 1, "", "")


def clock(t):
    """6:22 PM, whatever the language settings make of AM and PM (Canadian English says "p")."""
    d = time.localtime(t)
    return f"{d.tm_hour % 12 or 12}:{d.tm_min:02} {'AM' if d.tm_hour < 12 else 'PM'}"


# --- processes and memory ---------------------------------------------------------------------------------------
def proc_table():
    """{pid: (parent, name, start time)}"""
    out = {}
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                s = Path(f"/proc/{d}/stat").read_text()
            except OSError:
                continue
            name, rest = s[s.index("(") + 1:s.rindex(")")], s[s.rindex(")") + 2:].split()
            out[int(d)] = (int(rest[1]), name, rest[19])
    return out


def tree(pid, table):
    kids = {}
    for p, (parent, *_) in table.items():
        kids.setdefault(parent, []).append(p)
    out, todo = [], [pid]
    while todo:
        p = todo.pop()
        if p in table:
            out.append(p)
            todo += kids.get(p, [])
    return out


def memory(pids):
    """Bytes really used by these programs, shared parts split fairly, swapped-out parts included."""
    kb = 0
    for p in pids:
        try:
            for l in open(f"/proc/{p}/smaps_rollup"):
                if l.startswith(("Pss:", "SwapPss:")):
                    kb += int(l.split()[1])
        except OSError:
            pass
    return kb * 1024


def system_memory():
    """(used, total) bytes of the whole PC."""
    m = dict(re.findall(r"^(\w+):\s+(\d+)", Path("/proc/meminfo").read_text(), re.M))
    return (int(m["MemTotal"]) - int(m["MemAvailable"])) * 1024, int(m["MemTotal"]) * 1024


# --- WezTerm ----------------------------------------------------------------------------------------------------
def wez_env():
    """How to reach the open WezTerm window, or None. Never lets `wezterm cli` start a server of its own."""
    if "TERMAN_WEZ" in os.environ:
        return {}
    for s in glob.glob(f"{os.environ.get('XDG_RUNTIME_DIR', '/run/user/%d' % os.getuid())}/wezterm/gui-sock-*"):
        try:
            if "wezterm" in Path(f"/proc/{s.rsplit('-', 1)[1]}/comm").read_text():
                return {"WEZTERM_UNIX_SOCKET": s}
        except OSError:
            pass
    return None


def wez_panes():
    env = wez_env()
    if env is None:
        return []
    try:
        return json.loads(run(*WEZ, "cli", "--no-auto-start", "list", "--format", "json", env=env).stdout or "[]")
    except ValueError:
        return []


def clean_env():
    """Without what TerMan got from the terminal it was started in: a program in the new window would take it for its own."""
    return {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE", "TERM_PROGRAM", "TERM_PROGRAM_VERSION")
            and not k.startswith(("WARP_", "KONSOLE_", "KITTY_", "WEZTERM_"))}


def wez_window(cwd, cmd, opened):
    """New WezTerm window running cmd (or a plain shell)."""
    env, tail = wez_env(), (["--", *cmd] if cmd else [])
    if env is not None and run(*WEZ, "cli", "--no-auto-start", "spawn", "--new-window", "--cwd", str(cwd), *tail, env=env).returncode == 0:
        return True
    try:
        subprocess.Popen([*WEZ, "start", "--cwd", str(cwd), *tail], start_new_session=True, env=clean_env(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


# --- Warp -------------------------------------------------------------------------------------------------------
def tab_shells():
    """The shell of each open Warp, Konsole and Kitty tab: {pid: tty}. Tests with a stand-in Warp or their own runtime folder never see the real ones."""
    out, table = {}, proc_table()
    if "TERMAN_WARP" in os.environ:
        return out
    mine = f"XDG_RUNTIME_DIR={os.environ.get('XDG_RUNTIME_DIR', '')}".encode()
    for p, (up, name, _) in table.items():
        if name in SHELLS and table.get(up, (0, ""))[1] in ("warp", "konsole", "kitty"):
            try:
                tty = os.readlink(f"/proc/{p}/fd/0")
                if tty.startswith("/dev/pts/") and os.getsid(p) == p and mine in Path(f"/proc/{p}/environ").read_bytes().split(b"\0"):
                    out[p] = tty
            except OSError:
                pass
    return out


def running(cmd):
    """Programs started with this file name in their command."""
    out = set()
    for p in proc_table():
        try:
            if cmd.encode() in Path(f"/proc/{p}/cmdline").read_bytes().split(b"\0"):
                out.add(p)
        except OSError:
            pass
    return out


def clients(name):
    return set(run(*TMUX, "list-clients", "-t", f"={name}", "-F", "#{client_pid}").stdout.split())


warp_lock, name_lock = threading.Lock(), threading.Lock()


def warp_tab(cwd, cmd, opened, wait=12):
    """New Warp tab running cmd (or a plain shell); True once opened() says it is there.
    Warp takes no command, only the name of a saved tab, so one is written for the moment it takes."""
    text = lambda s: json.dumps(str(s), ensure_ascii=False)
    env = clean_env()
    with warp_lock:
        try:
            WARP_TAB.parent.mkdir(parents=True, exist_ok=True)
            WARP_TAB.write_text(f'name = "TerMan"\n\n[[panes]]\nid = "main"\ntype = "terminal"\ndirectory = {text(cwd)}\n'
                                + (f"commands = [{text(shlex.join(map(str, cmd)))}]\n" if cmd else ""))
            p = subprocess.Popen([*WARP, f"warp://tab_config/{WARP_TAB.stem}"], start_new_session=True, env=env,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            end = time.time() + wait
            while time.time() < end and p.poll() in (None, 0):
                if opened():
                    return True
                time.sleep(0.2)
        except OSError:
            pass
        finally:
            WARP_TAB.unlink(missing_ok=True)
    return False


# --- the other terminal programs, and which one to use -----------------------------------------------------------
def plain_window(cmd, opened, wait=8):
    """Start a terminal program; True once its window is there, or if it is just slow. False if it stopped with an error."""
    try:
        p = subprocess.Popen(list(map(str, cmd)), start_new_session=True, env=clean_env(),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    end = time.time() + wait
    while time.time() < end and not opened():
        if p.poll() not in (None, 0):
            return False
        time.sleep(0.2)
    return True


def konsole_window(cwd, cmd, opened):
    return plain_window([*KONSOLE, "--workdir", cwd, *(["-e", *cmd] if cmd else [])], opened)


def kitty_window(cwd, cmd, opened):
    return plain_window([*KITTY, "--directory", cwd, *cmd], opened)


OPENERS = {"warp": ("Warp", WARP, warp_tab), "wezterm": ("WezTerm", WEZ, wez_window),       # first one installed is the automatic choice
           "konsole": ("Konsole", KONSOLE, konsole_window), "kitty": ("Kitty", KITTY, kitty_window)}


def openers():
    """The terminal programs on this PC, the one to use first."""
    have, pick = [k for k, (_, cmd, _) in OPENERS.items() if cmd and shutil.which(cmd[0])], settings()["terminal"]
    return sorted(have, key=lambda k: k != pick)


def open_window(cwd, *cmd, opened=None):
    """New window or tab running cmd (or a plain shell) in the chosen terminal program, or in the next one if it cannot.
    opened() tells when it is there."""
    if not opened:
        look = (lambda: running(str(cmd[0]))) if cmd else (lambda: set(tab_shells()))
        before = look()
        opened = lambda: look() - before
    return any(OPENERS[k][2](cwd, cmd, opened) for k in openers())


HOSTS = {"warp", "konsole", "kitty", "wezterm-gui"}


def host(pid, table):
    """(name, pid) of the terminal program this runs in, or ("", 0)."""
    while pid in table and table[pid][1] not in HOSTS:
        pid = table[pid][0]
    return (table[pid][1], pid) if pid in table else ("", 0)


def env_of(pid):
    try:
        return dict(e.split("=", 1) for e in Path(f"/proc/{pid}/environ").read_bytes().decode(errors="replace").split("\0") if "=" in e)
    except OSError:
        return {}


def dbus(dest, path, method, *args):
    return run("gdbus", "call", "--session", "--timeout", "3", "--dest", dest, "--object-path", path, "--method", method, *map(str, args))


def raise_window(pid, title=""):
    """Bring this program's window to the front, the one with this title if it has several. Wayland lets no program do that itself,
    so KWin (KDE) is asked; on other desktops the tab still changes, but the window may stay behind."""
    name = f"terman-raise-{os.getpid()}-{time.time_ns()}"
    with tempfile.NamedTemporaryFile("w", suffix=".js") as f:
        f.write(f"""const all = workspace.stackingOrder.filter(w => w.pid == {int(pid)} && w.normalWindow), t = {json.dumps(title)};
const named = all.filter(w => t && w.caption.includes(t)), w = (named.length ? named : all).pop();
if (w) {{ w.minimized = false; workspace.activeWindow = w; }}""")
        f.flush()
        n = re.search(r"\((\d+),", dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", f.name, name).stdout)
        if not n:
            return False
        ok = dbus("org.kde.KWin", f"/Scripting/Script{n[1]}", "org.kde.kwin.Script.run").returncode == 0
        dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name)
    return ok


# --- what is open -----------------------------------------------------------------------------------------------
def claude_info(pid, start):
    """Claude's own note about a running chat: name, conversation id, busy or idle."""
    try:
        d = json.loads((SESSIONS / f"{pid}.json").read_text())
        return d if str(d.get("procStart", start)) == start else {}
    except (OSError, ValueError):
        return {}


def agy_chat(pid):
    """The id of the chat this agy has open, or "" before the first message. It holds a lock file named after it."""
    try:
        locks = [os.readlink(f) for f in glob.glob(f"/proc/{pid}/fd/*") if os.path.islink(f)]
    except OSError:
        return ""
    return next((Path(l).stem for l in locks if l.startswith(f"{AGY}/presence/") and l.endswith(".lock")), "")


def agy_title(pid):
    """Your last message in this agy chat, which is also its tab name in Warp; "" if unknown."""
    try:
        chat = agy_chat(pid)
        for l in reversed((AGY / "history.jsonl").read_text(errors="replace").splitlines() if chat else []):
            if chat in l and (d := json.loads(l)).get("conversationId") == chat:
                return " ".join(str(d.get("display") or "").split())[:60]
    except (OSError, ValueError):
        pass
    return ""


def agy_box(name):
    """What is typed in agy's input box, between its two lines; None if the box is not there (a question is on screen)."""
    lines = run(*TMUX, "capture-pane", "-e", "-J", "-p", "-t", f"={name}:").stdout.splitlines()
    bare = [re.sub(r"\x1b\[[0-9;:]*m", "", l).rstrip() for l in lines]
    rules = [i for i, l in enumerate(bare) if len(l) > 9 and not l.strip("─")]
    for a, b in reversed(list(zip(rules, rules[1:]))):
        if bare[a + 1].startswith(">"):
            if re.match(r"(\x1b\[[0-9;]*m)*>(\x1b\[39m)? \x1b\[90m", lines[a + 1]):      # a grey hint, not yours
                return ""
            return " ".join([bare[a + 1][1:], *bare[a + 2:b]]).strip()
    return None


def agy_info(pid, name, mark, at):
    """The same facts as claude_info, for agy in tmux. Working or done comes from marks/agent-mark.sh; no mark yet = unknown."""
    typed, said = agy_box(name), agy_title(pid)
    state = MARKS.get(mark, "")
    if typed is None and state in ("idle", "busy"):
        state = "waiting"
    return dict(name=f"agy: {said}" if said else "agy", sessionId=agy_chat(pid), status=state, statusUpdatedAt=int(at or 0) * 1000), typed or ""


def hermes_note(pid):
    """(chat id, profile folder) of the chat this Hermes has open, or ("", None). Hermes notes it for every terminal, in the profile it runs in."""
    best = (0, "", None)
    try:
        note = "tty" + os.readlink(f"/proc/{pid}/fd/0").replace("/", "-")
    except OSError:
        return "", None
    for f in [HERMES / "terminal-sessions" / note, *HERMES.glob(f"profiles/*/terminal-sessions/{note}")]:
        try:
            d = json.loads(f.read_text())
            best = max(best, (float(d["ts"]), str(d["session_id"]), f.parent.parent), key=lambda b: b[0])
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return best[1:]


def hermes_info(pid, mark, at):
    """The same facts as claude_info, for Hermes in tmux. Working or done comes from marks/hermes; no mark yet = unknown. Its name is the tab title."""
    return dict(name="" if mark else "Hermes", sessionId=hermes_note(pid)[0], status=MARKS.get(mark, ""), statusUpdatedAt=int(at or 0) * 1000)


def unsent(name):
    """Text typed in the chat box but not sent. Grey suggestions (dim) do not count."""
    out = run(*TMUX, "capture-pane", "-e", "-J", "-p", "-t", f"={name}:").stdout
    lines = [l for l in out.splitlines() if "❯" in l]
    if not lines:
        return ""
    head, text = lines[-1].split("❯", 1)
    if re.search(r"\x1b\[3m(?!.*\x1b\[(0|23)?m)", head) and not re.match(r"\s*\x1b\[(0|23)?m", text):      # Hermes at work: its hint is slanted from before the arrow on, what you type is not
        return ""
    if "\x1b[2m" in text or "\x1b[0;2m" in text or "\x1b[3m" in text:      # dim, or slanted in Hermes
        return ""
    return re.sub(r"\x1b\[[0-9;:]*m", "", text).replace("\xa0", " ").strip()


def suggestion(name, agent):
    """The next message this chat suggests in its empty box: dict(text, cut), or None. cut: Hermes shortened it to fit the line.
    Not the samples of a new chat: Claude's start with Try ", Hermes's lack the Tab it puts behind a real one."""
    lines = run(*TMUX, "capture-pane", "-e", "-J", "-p", "-t", f"={name}:").stdout.splitlines()
    at = next((n for n in range(len(lines) - 1, -1, -1) if "❯" in lines[n]), None)
    if at is None or unsent(name):
        return None
    bare = lambda s: re.sub(r"\x1b\[[0-9;:]*m", "", s).replace("\xa0", " ").strip()
    text = lines[at].split("❯", 1)[1]
    if agent == "hermes":
        m = re.fullmatch(r"(.+?) {2}Tab", bare(text))
        return dict(text=m[1], cut=m[1].endswith("…")) if m else None
    first = re.split(r"\x1b\[(?:0;)?2m", text, maxsplit=1)
    if len(first) < 2 or len(bare(first[0])) > 1:      # its cursor can stand on the first letter
        return None
    rows = [bare(text)]
    for l in lines[at + 1:at + 6]:      # a long one goes on below, up to the line under the box
        if not bare(l) or "───" in l:
            break
        rows.append(bare(l))
    text = " ".join(rows)
    return None if text.startswith('Try "') else dict(text=text, cut=False)


def terminals(plain=True):
    """Everything open, as dicts: key pane (its tmux id) kind agent name title folder pid start shown busy unsent mem used sid state since keep.
    kind chat is Claude, agy or Hermes in tmux (agent says which). state is the agent's own word: idle, busy, shell (a background job runs), waiting (a question is on screen).
    since is when that began; keep is the Keep open pin. plain=False leaves out the plain tabs of Warp and WezTerm."""
    table, out = proc_table(), []
    fmt = "\t".join("#{%s}" % f for f in ("session_name", "session_attached", "session_activity", "pane_pid", "pane_id",
                                           "pane_current_path", "pane_current_command", "@keep", "@mark", "@mark_at", "pane_title"))
    sess = {}
    for l in run(*TMUX, "list-panes", "-a", "-F", fmt).stdout.splitlines():
        f = l.split("\t", 10)
        if len(f) == 11 and int(f[3]) in table:
            sess.setdefault(f[0], []).append(f)
    for name, panes in sess.items():
        pids = [p for f in panes for p in tree(int(f[3]), table)]
        chat = next((p for p in pids if table[p][1] in AGENTS), None)      # the outermost one: agents run each other
        f, agent = panes[0], table[chat][1] if chat else ""
        info, typed = {}, ""
        if agent == "agy":
            info, typed = agy_info(chat, name, f[8], f[9])
        elif agent == "hermes":
            info, typed = hermes_info(chat, f[8], f[9]), unsent(name)
        elif chat:
            info, typed = claude_info(chat, table[chat][2]), unsent(name)
        cmd = next((table[p][1] for p in pids if table[p][1] not in SHELLS), None)      # also a program inside a script
        title = (info.get("name") or f[10].lstrip("✳ ").strip() or name) if chat else (f"Running {cmd}" if cmd else "Plain terminal")
        out.append(dict(key=f"t:{name}", pane=f[4], kind="chat" if chat else "shell", agent=agent, name=name, title=title, folder=f[5], pid=chat or int(f[3]),
                        start=table[chat or int(f[3])][2], shown=f[1] != "0", busy=(info.get("status") == "busy") if chat else bool(cmd),
                        unsent=typed, mem=memory(pids), used=int(f[2]), sid=info.get("sessionId", ""),
                        state=info.get("status", ""), since=info.get("statusUpdatedAt", 0) / 1000, keep=f[7] == "1"))
    if not plain:
        return out
    clients = {l for l in run(*TMUX, "list-clients", "-F", "#{client_tty}").stdout.split()}
    ttys = {}
    for l in run("ps", "-eo", "pid=,tty=,stat=,comm=").stdout.splitlines():
        p, tty, stat, comm = l.split(None, 3)
        ttys.setdefault("/dev/" + tty, []).append((int(p), stat, comm))
    tabs = [dict(key=f"p:{p}", name=str(p), tty=tty, cwd="") for p, tty in tab_shells().items()]
    tabs += [dict(key=f"w:{w['pane_id']}", name=str(w["pane_id"]), tty=w.get("tty_name") or "", cwd=w.get("cwd") or "") for w in wez_panes()]
    for w in tabs:
        tty = w["tty"]
        if tty in clients or tty not in ttys:
            continue
        procs = ttys[tty]
        lead = next((p for p, s, _ in procs if "s" in s), procs[0][0])
        fg_pid, fg = next(((p, c) for p, s, c in procs if "+" in s and c not in SHELLS), (0, None))
        said = agy_title(fg_pid) if fg == "agy" else ""
        try:
            cwd = re.sub(r"^file://[^/]*", "", w["cwd"]).rstrip("/") or os.readlink(f"/proc/{lead}/cwd")
        except OSError:
            cwd = ""
        out.append(dict(key=w["key"], kind="shell", agent="", name=w["name"], title=f"agy: {said}" if said else f"Running {fg}" if fg else "Plain terminal",
                        folder=cwd, pid=lead, start=table.get(lead, (0, "", ""))[2], shown=True,
                        busy=bool(fg), unsent="", mem=memory([p for p, *_ in procs]), used=0, sid="", state="", since=0, keep=False))
    return sorted(out, key=lambda t: (not t["shown"], -t["mem"]))


def arranged(items):
    """In the order you gave them on the phone; new ones come first, where you see them. Without an order of yours: as they are."""
    place = {k: n for n, k in enumerate(load("order.json", []))}
    return sorted(items, key=lambda t: place.get(t["key"], -1))


def arrange(keys):
    save("order.json", keys)


# --- actions ----------------------------------------------------------------------------------------------------
def root():
    """The folder your projects are in (picked in TerMan), or home."""
    p = Path(settings()["projects"] or Path.home()).expanduser()
    return p if p.is_dir() else Path.home()


def folders():
    """Folders for a new chat: the project folder, each folder in it, and what is inside those named in "groups". Only home if none was picked."""
    top, s = root(), settings()
    if not s["projects"] or top == Path.home():
        return [top]
    inside = lambda d: sorted((p for p in d.glob("*/") if not p.name.startswith(".")), key=lambda p: p.name.lower())
    out = [top]
    for g in inside(top):
        out.append(g)
        if g.name in s["groups"]:
            out += inside(g)
    return out


def free_name(folder, agent=""):
    base = (re.sub(r"[.:\s]", "_", Path(folder).name) or "home") + (f"-{agent}" if agent in ("agy", "hermes") else "")
    taken = set(run(*TMUX, "list-sessions", "-F", "#{session_name}").stdout.split("\n"))
    n, i = base, 1
    while n in taken:
        i += 1
        n = f"{base}-{i}"
    return n


def new_chat(folder, sid="", agent="claude"):
    with name_lock:       # two at once must not get the same name
        name = free_name(folder, agent)
        return open_window(folder, CCS, *([f"--{agent}"] if agent in ("agy", "hermes") else []), name, *(["--resume", sid] if sid else []), opened=lambda: clients(name))


def new_hidden(folder, sid, agent):
    """A chat going on without a window; its session name. "" when it did not start."""
    with name_lock:
        name = free_name(folder, agent)
        cmd = ["env", "-C", str(folder), "CCS_HIDDEN=1", CCS, *([f"--{agent}"] if agent in ("agy", "hermes") else []), name, "--resume", sid]
        if run(*TMUX, "list-sessions").returncode:      # the first one brings tmux itself along: not inside the service that asks, or a restart of that ends them all
            run("systemd-run", "--user", "--scope", "--collect", "-q", *cmd)
        if run(*TMUX, "has-session", "-t", f"={name}").returncode:
            run(*cmd)
        return name if run(*TMUX, "has-session", "-t", f"={name}").returncode == 0 else ""


def show(t):
    """Bring a hidden one back on screen."""
    before = clients(t["name"])
    return open_window(t["folder"] or Path.home(), *TMUX, "attach", "-t", f"={t['name']}", opened=lambda: clients(t["name"]) - before)


def raise_marked(pid, tty, title):
    """raise_window when several windows have the same title: this one gets a mark in its title for a moment."""
    def name(text):
        with open(tty, "wb", buffering=0) as f:
            f.write(b"\x1b]2;" + re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", text).encode() + b"\x07")
    mark = f"TerMan {time.time_ns()}"
    try:
        name(mark)
        time.sleep(0.4)
        ok = raise_window(pid, mark)
        time.sleep(0.2)
        name(title)
        return ok
    except OSError:
        return raise_window(pid, title)


BEHIND = "The right tab is open, but on this desktop TerMan cannot bring its window to the front."


def goto(t):
    """Bring its tab to the front, so you see which one it is. A hidden one is shown. True, or why not."""
    table, tmux = proc_table(), t["key"].startswith("t:")
    pids = [int(p) for p in clients(t["name"])] if tmux else [t["pid"]]
    if tmux and not pids:
        return show(t)
    title = run(*TMUX, "display-message", "-p", "-t", f"={t['name']}:", "#{T:set-titles-string}").stdout.strip() if tmux else ""
    for pid in pids:
        name, top = host(pid, table)
        env = env_of(pid)
        if name == "warp" and env.get("WARP_FOCUS_URL", "").startswith("warp://session/"):
            return run(*WARP, env["WARP_FOCUS_URL"]).returncode == 0 or "Warp could not go to that tab."
        if name == "konsole":
            there, tab = env.get("KONSOLE_DBUS_SERVICE", ""), env.get("KONSOLE_DBUS_SESSION", "").rsplit("/", 1)[-1]
            if there and tab.isdigit():
                dbus(there, env.get("KONSOLE_DBUS_WINDOW", "/Windows/1"), "org.kde.konsole.Window.setCurrentSession", tab)
            return raise_window(top, title) or BEHIND
        if name == "kitty":
            if env.get("KITTY_LISTEN_ON"):      # only when remote control is on in kitty's settings
                run(str(Path(shutil.which(KITTY[0]) or "kitty").with_name("kitten")), "@", "--to", env["KITTY_LISTEN_ON"], "focus-window",
                    "--match", f"id:{env.get('KITTY_WINDOW_ID', '')}", timeout=3)
            return raise_window(top, title) or BEHIND
        if name == "wezterm-gui":
            tty = next((os.readlink(f"/proc/{pid}/fd/{n}") for n in (0, 1) if os.path.exists(f"/proc/{pid}/fd/{n}")), "")
            panes = wez_panes()
            pane = next((w for w in panes if t["key"] == f"w:{w['pane_id']}" or w.get("tty_name") == tty), None)
            if pane:
                run(*WEZ, "cli", "--no-auto-start", "activate-pane", "--pane-id", str(pane["pane_id"]), env=wez_env())
                name = pane.get("title") or title
                same = {w["window_id"] for w in panes if name in (w.get("title") or "") or name in (w.get("window_title") or "")}
                return (raise_marked(top, tty, name) if len(same) > 1 else raise_window(top, name)) or BEHIND
    return "That terminal is open somewhere TerMan cannot go to, like a phone or another program."


def hide(t):
    """Put its window away; what runs in it goes on. Also ends the shell that only held the window, so no empty tab stays."""
    table, shells = proc_table(), []
    for l in run(*TMUX, "list-clients", "-t", f"={t['name']}", "-F", "#{client_pid}").stdout.split():
        host = table.get(int(l), (0,))[0]
        up, p = [], host
        while p in table:
            up.append(table[p][1])
            p = table[p][0]
        # only a terminal's own shell, with nothing else in it, and never a phone's or another PC's sign-in
        if up and up[0] in SHELLS and tree(host, table) in ([host, int(l)], [int(l), host]) and os.getsid(host) == host \
                and not any(n.startswith(("sshd", "mosh")) for n in up):
            shells.append((host, table[host][2]))
    if run(*TMUX, "detach-client", "-s", f"={t['name']}").returncode:
        return "That terminal could not be hidden."
    time.sleep(0.3)
    table = proc_table()
    for pid, start in shells:
        if table.get(pid, (0, "", None))[2] == start and len(tree(pid, table)) == 1:
            os.kill(pid, signal.SIGHUP)
    return True


def alive(t):
    return proc_table().get(t["pid"], (0, "", None))[2] == t["start"]


def close(t, wait=6, asleep=False, **left):
    """Really stop it. A chat gets the chance to save and leave by itself first. True when it is gone.
    asleep: it stays in the phone's list, to wake it there. left: what was still to be sent, see remember."""
    if not alive(t):
        return True
    if t["kind"] == "chat":
        os.kill(t["pid"], signal.SIGTERM)
        end = time.time() + wait
        while alive(t) and time.time() < end:
            time.sleep(0.1)
    if t["key"].startswith("t:"):
        # only while the session still holds the same program, or just its leftover shell
        run(*TMUX, "kill-session", "-t", f"={t['name']}")
    elif t["key"].startswith("p:"):
        os.kill(t["pid"], signal.SIGHUP)        # what closing the tab does
    else:
        env = wez_env()
        if env is not None:
            run(*WEZ, "cli", "--no-auto-start", "kill-pane", "--pane-id", t["name"], env=env)
    end = time.time() + 3
    while alive(t) and time.time() < end:
        time.sleep(0.1)
    gone = not alive(t)
    if gone and t["sid"]:
        remember(t, asleep, **left)
    return gone


def save(name, data):
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = STATE / f"{name}.{os.getpid()}.new"
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(STATE / name)


def load(name, default):
    try:
        return json.loads((STATE / name).read_text())
    except (OSError, ValueError):
        return default


def pin(t, on):
    return run(*TMUX, "set-option", "-t", f"={t['name']}:", "@keep", "1" if on else "0").returncode == 0


def send(t, command):
    """Type a / command in a chat. True, or why not. Looks again first: only an idle chat with an empty box."""
    now = next((x for x in terminals(plain=False) if (x["key"], x["pid"], x["start"]) == (t["key"], t["pid"], t["start"])), None)
    if not now or now["state"] != "idle" or now["unsent"]:
        return f"Nothing sent: “{t['title']}” is busy or has an unsent message."
    run(*TMUX, "send-keys", "-t", f"={t['name']}:", "-l", command)
    time.sleep(0.6)       # the command list needs a moment before Enter
    return run(*TMUX, "send-keys", "-t", f"={t['name']}:", "Enter").returncode == 0 or "Could not reach that chat."


def compact(t):
    """Have the chat shorten its own history."""
    return send(t, "/compress" if t.get("agent") == "hermes" else "/compact")


def settings():
    """Auto-close: idle_min (0 = off), low_mem on or off, low_gb free memory that counts as low, trial_until (only report until then).
    terminal: the program windows open in, a key of OPENERS (empty = the first one installed).
    projects: the folder your projects are in; groups: names of folders in it that hold projects themselves.
    alert_sound: a sound when an agent is done or needs you (read by marks/agent-mark.sh)."""
    return {"idle_min": 0, "low_mem": False, "low_gb": 4, "trial_until": 0, "alert_sound": True, "terminal": "", "projects": "", "groups": [], **load("settings.json", {})}


# Warp's own pop-up about agents. Its settings file is the only place this is kept, so a change made in Warp shows here too.
WARP_CONF = Path(os.environ.get("TERMAN_WARP_CONF") or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "warp-terminal/settings.toml")
POPUP_TABLE, POPUP_KEY = "agents.warp_agent.other", "show_agent_notifications"


def _popup(text):
    return tomllib.loads(text).get("agents", {}).get("warp_agent", {}).get("other", {}).get(POPUP_KEY, True)


def popup():
    """Is Warp's pop-up on? None if its settings cannot be read."""
    try:
        return _popup(WARP_CONF.read_text())
    except (OSError, ValueError, AttributeError):
        return None


def set_popup(on):
    """Change that one line in Warp's settings; Warp picks it up by itself. False if it could not be done safely."""
    try:
        text = WARP_CONF.read_text()
        line, head = f"{POPUP_KEY} = {str(on).lower()}", f"[{POPUP_TABLE}]"
        lines = text.splitlines()
        if head in lines:
            i = lines.index(head) + 1
            end = next((j for j in range(i, len(lines)) if lines[j].startswith("[")), len(lines))
            old = [j for j in range(i, end) if lines[j].split("=")[0].strip() == POPUP_KEY]
            lines[old[0] if old else i:old[0] + 1 if old else i] = [line]
        else:
            lines += ["", head, line]
        new = "\n".join(lines) + "\n"
        want = tomllib.loads(text)
        want.setdefault("agents", {}).setdefault("warp_agent", {}).setdefault("other", {})[POPUP_KEY] = on
        if tomllib.loads(new) != want:
            return False
        tmp = WARP_CONF.with_name(f"settings.toml.{os.getpid()}.new")
        tmp.write_text(new)
        tmp.replace(WARP_CONF)
        return True
    except (OSError, ValueError, AttributeError, TypeError):
        return False


def remember(t, asleep=False, draft="", photos=()):
    old = [c for c in closed() if c["sid"] != t["sid"]]
    new = dict(sid=t["sid"], agent=t.get("agent") or "claude", title=t["title"], folder=t["folder"], at=int(time.time()), asleep=asleep, draft=draft, photos=list(photos))
    save("closed.json", [new, *old][:200])


def awake(sid):
    """No longer in the list of sleeping chats; it stays in Reopen."""
    save("closed.json", [{**c, "asleep": False} if c["sid"] == sid else c for c in closed()])


def closed():
    """Chats closed from here, newest first."""
    return load("closed.json", [])
