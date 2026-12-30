"""Status mark in the tab name for Hermes Agent, the same marks as agent-mark.sh gives Claude Code and agy:
  ⏳ working   🔴 needs you or failed   🔵 its turn is over, a helper still runs   ✅ done
Hermes works in one background service (its gateway) for all tabs, and plugins run there, without a terminal. Hermes notes
which chat each terminal has open (terminal-sessions/tty-dev-pts-N), so the mark goes to that terminal. A chat that is open
in no terminal (desktop app, phone, a script) gets no mark and no sound.
Linked into the Hermes profile's plugins folder by agent-mark-setup.py."""
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

log = logging.getLogger(__name__)
SCRIPT = Path(__file__).resolve().parent.parent / "agent-mark.sh"
# Hermes loads its plugins again now and then, also in the middle of a turn: what is going on is kept outside this module
kept = sys.modules.setdefault("terman_marks_kept", types.SimpleNamespace(lock=threading.RLock(), chats={}, parents={}))
lock, chats, parents = kept.lock, kept.chats, kept.parents   # chat id -> Chat; helper's chat id -> the chat that started it


class Chat:
    def __init__(self):
        self.text, self.end, self.since = "", "", 0
        self.running, self.asks, self.helpers, self.shown = False, set(), set(), None

    def mark(self):
        if self.asks: return "🔴"
        if self.running: return "⏳"
        return "🔵" if self.helpers and self.end == "✅" else self.end


def terminals(sid):
    """(device, environment) of every terminal that has this chat open now."""
    from hermes_constants import get_hermes_home
    ttys = set()
    for note in (get_hermes_home() / "terminal-sessions").glob("tty-dev-pts-*"):
        try:
            if json.loads(note.read_text())["session_id"] == sid: ttys.add("/dev/pts/" + note.name.rsplit("-", 1)[1])
        except (OSError, ValueError, KeyError, TypeError): pass
    # A note stays after Hermes is closed, and the number is used again: only where Hermes itself still runs
    for proc in Path("/proc").glob("[0-9]*") if ttys else ():
        try:
            tty = os.readlink(proc / "fd/0")
            if tty in ttys and b"hermes_cli" in (proc / "cmdline").read_bytes():
                ttys.discard(tty)
                yield tty, dict(l.split("=", 1) for l in (proc / "environ").read_bytes().decode(errors="replace").split("\0") if "=" in l)
        except OSError: pass


def title(sid, chat):
    """The name Hermes gave the chat, or your message until it has one."""
    try:
        from hermes_constants import get_hermes_home
        from persistence_assembly import open_persistence_reader
        with open_persistence_reader(get_hermes_home()) as store:
            name = store.sessions.get_title(sid)
    except Exception: name = ""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", name or chat.text or "Hermes").strip()[:60]


def write(tty, text):
    """One write, so it cannot land in the middle of what Hermes draws. Refused while Hermes itself is writing: try again, but never
    hang on a terminal that stands still (Ctrl+S)."""
    fd = os.open(tty, os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        for _ in range(100):
            try: return os.write(fd, text)
            except BlockingIOError: time.sleep(0.01)
        log.warning("terman-marks: %s was busy, its tab name is not up to date", tty)
    finally: os.close(fd)


def show(sid, chat, sound=True):
    now = chat.mark()
    if now == chat.shown: return
    chat.shown = now
    found = False
    for tty, env in terminals(sid):
        found = True
        in_tmux = env.get("TMUX") and env.get("TMUX_PANE")
        if in_tmux:   # tmux.conf puts @mark in front of the title; @mark_at tells TerMan how long it has been idle
            subprocess.run(["tmux", "-S", env["TMUX"].split(",")[0], "set-option", "-p", "-t", env["TMUX_PANE"],
                            *(["@mark", now, ";", "set-option", "-p", "-t", env["TMUX_PANE"], "@mark_at", str(int(time.time()))] if now else ["-u", "@mark"])], stderr=subprocess.DEVNULL, timeout=3)
        write(tty, f"\033]2;{now + ' ' if now and not in_tmux else ''}{title(sid, chat)}\007".encode())
    if found and sound and now in ("✅", "🔴"):
        subprocess.Popen([SCRIPT, "hermes", now, str(chat.since)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


def hook(change):
    """A broken mark must never stop Hermes."""
    def run(**event):
        try:
            with lock: change(event)
        except Exception: log.warning("terman-marks", exc_info=True)
    return run


def started(e):
    sid = e.get("session_id")
    if not sid or sid in parents or e.get("platform") == "subagent": return
    chat = chats.setdefault(sid, Chat())
    said = e.get("user_message")
    if isinstance(said, str) and (e.get("is_first_turn") or not chat.text): chat.text = said[:200]
    chat.running, chat.since, chat.shown = True, int(time.time()), None   # None: the chat may be in another tab by now
    chat.asks.clear()
    show(sid, chat)


def ended(e):
    sid = e.get("session_id")
    if (chat := chats.get(sid)) is None or not chat.running: return
    chat.running, chat.end = False, "🔴" if e.get("failed") else "✅"
    chat.asks.clear()
    show(sid, chat, sound=not e.get("interrupted"))   # stopped with Esc: you did that yourself


def asked(e, waits=True):
    sid = e.get("session_id")
    sid = parents.get(sid, sid)
    if (chat := chats.get(sid)) is None: return
    (chat.asks.add if waits else chat.asks.discard)(e.get("request_id"))
    show(sid, chat)


def helper(e, runs=True):
    child, sid = e.get("child_session_id"), e.get("parent_session_id")
    if not child: return
    sid = parents.get(sid, sid)
    if runs: parents[child] = sid
    else: parents.pop(child, None)
    if (chat := chats.get(sid)) is None: return
    (chat.helpers.add if runs else chat.helpers.discard)(child)
    show(sid, chat, sound=False)   # its answer starts a new turn, that one has the sound


def closed(e):
    for sid in {e.get("session_id"), e.get("old_session_id")} & set(chats):
        chat = chats.pop(sid)
        chat.running, chat.end = False, ""
        chat.asks.clear(); chat.helpers.clear()
        show(sid, chat, sound=False)


def register(ctx):
    for name, change in {"pre_llm_call": started, "on_session_end": ended, "on_human_input_request": asked,
                         "on_human_input_resolved": lambda e: asked(e, False), "subagent_start": helper,
                         "subagent_stop": lambda e: helper(e, False), "on_session_reset": closed, "on_session_finalize": closed}.items():
        ctx.register_hook(name, hook(change))
