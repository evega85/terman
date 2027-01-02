"""A Claude or Hermes chat as messages, for the phone: read from what the program itself keeps of it, never written to. Claude Code has a file for
each chat (~/.claude/projects/*/<id>.jsonl), Hermes Agent one database for each profile (state.db). Both are their own and may change with any
version: what is not understood is left out, and the terminal view always works."""
import hashlib, json, os, re, sqlite3, threading
from pathlib import Path
from urllib.parse import quote

PROJECTS = Path.home() / ".claude/projects"
FIRST = 4_000_000       # bytes read from the end at first; files can be 100 MB
CUT = 6000              # letters kept of what a step did and answered


def one(text, most=140):
    text = " ".join(str(text or "").split())
    return text[:most - 1] + "…" if len(text) > most else text


def label(name, i):
    """What a step does, in one line."""
    file = Path(str(i.get("file_path") or i.get("notebook_path") or "")).name
    if name == "Bash":
        return one(i.get("description") or i.get("command"))
    if name in ("Read", "Edit", "MultiEdit", "Write", "NotebookEdit") and file:
        return {"Read": "Read ", "Write": "Wrote "}.get(name, "Changed ") + file
    if name in ("Grep", "Glob"):
        return one(f"Searched for {i.get('pattern', '')}")
    if name in ("Agent", "Task"):
        return one(f"Helper: {i.get('description', '')}")
    if name in ("WebSearch", "WebFetch"):
        return one(f"Web: {i.get('query') or i.get('url') or ''}")
    if name.startswith("mcp__"):
        server, _, tool = name[5:].partition("__")
        return one(f"{server}: {tool.replace('_', ' ')}")
    return one(f"{name} {i.get('description') or i.get('skill') or i.get('query') or ''}")


def words(content):
    """The text in a message, and how many pictures."""
    if isinstance(content, str):
        return content, 0
    parts = [p for p in content if isinstance(p, dict)] if isinstance(content, list) else []
    return "\n".join(str(p.get("text", "")) for p in parts if p.get("type") == "text"), sum(p.get("type") == "image" for p in parts)


class Talk:
    def __init__(self, path):
        self.path, self.lock, self.size = path, threading.Lock(), FIRST
        self.clear()

    def clear(self):
        self.at, self.start, self.items, self.steps, self.seq, self.queued = None, 0, [], {}, {}, []

    def fresh(self, want):
        """Read what was added; further back when more is asked for than there is."""
        with self.lock:
            total = self.path.stat().st_size
            if self.at is not None and total < self.at:
                self.clear()
            self.more(total)
            while len(self.items) < want and self.start > 0:
                self.size *= 4
                self.clear()
                self.more(total)

    def more(self, total):
        with open(self.path, "rb") as f:
            if self.at is None:
                self.start = self.at = max(0, total - self.size)
                if self.start:
                    f.seek(self.start)
                    self.at += len(f.readline())      # the rest of a line cut in two
            f.seek(self.at)
            for l in f:
                if not l.endswith(b"\n"):      # still being written
                    break
                self.at += len(l)
                try:
                    self.add(json.loads(l))
                except (ValueError, TypeError, AttributeError, KeyError):
                    continue

    def put(self, m, k, **more):
        self.items.append(dict(id=f"{m.get('uuid') or self.at}:{len(self.items)}", k=k, n=len(self.seq), **more))

    def add(self, m):
        kind = m.get("type")
        if m.get("uuid"):
            self.seq[m["uuid"]] = len(self.seq) + 1
        if m.get("isSidechain"):
            return
        if kind == "queue-operation":
            text = m.get("content")
            if m["operation"] == "enqueue":
                self.queued.append(text or "")
            elif self.queued:
                self.queued.pop(self.queued.index(text) if text in self.queued else 0)
        elif kind == "attachment" and m["attachment"].get("type") == "queued_command":
            a = m["attachment"]
            self.said(m, a.get("prompt"), a.get("origin") or {}, False)
        elif kind == "system" and m.get("subtype") == "compact_boundary":
            self.put(m, "line", text="Claude summed up everything above to make room")
        elif kind == "assistant":
            for p in m["message"]["content"]:
                if p["type"] == "text" and p["text"].strip():
                    self.put(m, "say", text=p["text"][:60000])
                elif p["type"] == "tool_use":
                    self.step(m, p["id"], p["name"], p.get("input") or {})
        elif kind == "user":
            content = m["message"]["content"]
            for p in content if isinstance(content, list) else []:
                if p.get("type") == "tool_result" and p.get("tool_use_id") in self.steps:
                    s, (text, pics) = self.steps[p["tool_use_id"]], words(p.get("content"))
                    s["out"] = (text + (f"\n[{pics} picture{'s' * (pics > 1)}]" if pics else ""))[:CUT]
                    s["item"]["done"] = "bad" if p.get("is_error") else "ok"
                    if s["item"]["k"] == "ask":
                        said = (m.get("toolUseResult") or {}).get("answers") if isinstance(m.get("toolUseResult"), dict) else None
                        s["item"]["answer"] = one(", ".join(map(str, said.values())) if isinstance(said, dict) and said else text, 600)
            if not m.get("isCompactSummary"):
                self.said(m, content, m.get("origin") or {}, bool(m.get("isMeta")))

    def said(self, m, content, origin, meta):
        text, pics = words(content)
        text, by = text.strip(), origin.get("kind")
        if by == "peer":
            return self.put(m, "line", text=one(f"Message from another chat: {origin.get('body') or ''}", 400))
        if by == "task-notification" or text.startswith("<task-notification"):
            return self.put(m, "line", text="A background job reported back")
        if meta or not (text or pics):
            return
        if text.startswith("[Request interrupted"):
            return self.put(m, "line", text="You stopped it")
        if by != "human" and (c := re.match(r"<(command-name|bash-input)>(.*?)</", text, re.S)):
            return self.put(m, "line", text=one(("! " if c[1] == "bash-input" else "") + c[2]))
        if by != "human" and re.match(r"<[a-z-]+>", text):
            return
        # after going back to an earlier message, what came after it no longer counts
        before = self.seq.get(m.get("parentUuid"))
        if m["type"] == "user" and before:
            gone = next((n for n, i in enumerate(self.items) if i["k"] == "me" and i["n"] > before), None)
            if gone is not None:
                del self.items[gone:]
        self.put(m, "me", text=text[:60000], pics=pics, at=m.get("timestamp", ""))

    def step(self, m, key, name, i):
        if name == "ExitPlanMode" and i.get("plan"):
            self.put(m, "say", text=str(i["plan"])[:60000])
        if name == "AskUserQuestion":
            self.put(m, "ask", text="\n".join(str(q.get("question", "")) for q in i.get("questions") or [] if isinstance(q, dict)), done="")
        else:
            self.put(m, "do", text=label(name, i), step=key, done="")
        did = i.get("command") if name == "Bash" else json.dumps(i, indent=1, ensure_ascii=False)
        self.steps[key] = dict(item=self.items[-1], did=str(did)[:CUT], out="")

    def last(self, want):
        with self.lock:
            waiting = [q for q in self.queued if not q.startswith("<")]
            return dict(items=[dict(i) for i in self.items[-want:]], more=self.start > 0 or len(self.items) > want, queued=waiting)

    def detail(self, key):
        with self.lock:
            s = self.steps.get(key)
            return dict(did=s["did"], out=s["out"]) if s else None


# --- Hermes Agent -----------------------------------------------------------------------------------------------------
def hermes_label(name, i):
    """What a step does, in one line."""
    if name == "terminal":
        return one(i.get("command"))
    if name in ("read_file", "write_file", "patch"):
        return {"read_file": "Read ", "write_file": "Wrote "}.get(name, "Changed ") + Path(str(i.get("path") or "a file")).name
    if name == "search_files":
        return one(f"Searched for {i.get('pattern', '')}")
    if name == "delegate_task":
        return one("Helper: " + " / ".join(str(t.get("goal", "")) for t in i.get("tasks") or [] if isinstance(t, dict)))
    if name in ("web_search", "web_extract"):
        return one(f"Web: {i.get('query') or ', '.join(map(str, i.get('urls') or []))}")
    if name == "vision_analyze":
        return one(f"Looked at {Path(str(i.get('image_url') or 'a picture')).name}")
    if name in ("execute_code", "browser_exec"):
        first = str(i.get("code") or "").strip().split("\n")[0]
        return one(first[1:] if first.startswith("#") else "Ran some Python")
    if name == "tool_call":
        return one(", ".join(label(str(c.get("name")), {}) for c in i.get("calls") or [] if isinstance(c, dict)) or "Used a tool")
    if name.startswith("mcp__"):
        return label(name, i)
    return one(f"{name.replace('_', ' ')} {i.get('name') or i.get('query') or ''}")


def hermes_said(text):
    """Your own words in a message, without what Hermes wraps around them, and how many pictures."""
    text = re.sub(r"^\[OUT-OF-BAND USER MESSAGE[^\n]*\]\n|\n?\[/OUT-OF-BAND USER MESSAGE\]\s*$", "", text)
    text, a = re.subn(r"(?s)\[The user attached an image\..*?\]\n\[If you need a closer look[^\n]*\]", "", text)
    text, b = re.subn(r"(?m)^\[Image attached at: [^\n]*\]$", "", text)
    text, c = re.subn(r"\S*/photos/photo-\d{8}-\d{6}-[0-9a-f]{8}\.(?:jpg|png)", "", text)      # ours, see mirror.store
    return re.sub(r"(?m)^\[screenshot\]$", "", text).strip(), a + b + c


class Hermes:
    """The same as Talk, from Hermes's database."""
    ROWS = 400

    def __init__(self, sid, home):
        self.sid, self.lock, self.rows = sid, threading.Lock(), self.ROWS
        self.db = sqlite3.connect(f"file:{quote(str(home / 'state.db'))}?mode=ro", uri=True, timeout=3, check_same_thread=False, isolation_level=None)
        self.key, self.more, self.items, self.steps = None, False, [], {}

    def turn(self):
        """When the turn that runs now began; 0 when none does."""
        with self.lock:
            return (self.db.execute("SELECT turn_started_at FROM sessions WHERE id=?", (self.sid,)).fetchone() or (0,))[0] or 0

    def fresh(self, want):
        with self.lock:
            # new messages move the highest id, going back to an earlier one the count, a change in place the revision
            key = self.db.execute("SELECT transcript_revision, (SELECT max(id) FROM messages WHERE session_id=s.id), "
                                  "(SELECT count(*) FROM messages WHERE session_id=s.id AND active=1) FROM sessions s WHERE id=?", (self.sid,)).fetchone()
            if key == self.key and (len(self.items) >= want or not self.more):
                return
            self.load()
            while len(self.items) < want and self.more:
                self.rows *= 4
                self.load()
            self.key = key

    def load(self):
        # What was summed up stays readable (compacted). A message can be there twice then, with the same place: the newest copy counts.
        # Of a tool's answer only the ends, to see if it worked; detail() gets the rest.
        rows = self.db.execute("""SELECT display_order, role, CASE WHEN role='tool' AND coalesce(tool_name,'')!='clarify' AND length(content)>800
            THEN substr(content,1,400)||substr(content,-400) ELSE content END, tool_calls, tool_call_id, display_kind, display_metadata, timestamp, _compressed_summary
            FROM messages WHERE session_id=? AND (active=1 OR compacted=1) ORDER BY display_order DESC, active DESC, id DESC LIMIT ?""", (self.sid, self.rows)).fetchall()
        self.more, self.items, self.steps, seen, keep = len(rows) == self.rows, [], {}, set(), []
        for place, role, text, calls, call, kind, meta, at, summary in rows:
            try:
                meta = json.loads(meta or "{}")
            except ValueError:
                meta = {}
            if place in seen or "compaction_inflight_task_restatement" in meta or meta.get("model_only"):
                continue
            seen.add(place)
            keep.append((place, role, text or "", calls, call, kind, meta, at, summary))
        for row in reversed(keep):
            try:
                self.add(*row)
            except (ValueError, TypeError, AttributeError, KeyError):
                continue

    def put(self, place, k, **more):
        self.items.append(dict(id=f"{place}:{k}:{more.get('step', '')}", k=k, **more))

    def add(self, place, role, text, calls, call, kind, meta, at, summary):
        if summary:
            if role == "user" and not (self.items and self.items[-1].get("sum")):
                self.put(place, "line", text="Hermes summed up everything above to make room", sum=True)
        elif role == "user":
            self.user(place, text, kind, meta, at)
        elif role == "assistant":
            if kind == "failed_turn":
                self.put(place, "line", text=one(text, 300))
                if meta.get("error"):
                    self.put(place, "line", text=one(meta["error"], 300), step="why")
            elif meta.get("interrupted"):
                self.put(place, "line", text="You stopped it")
            elif text.strip() and text.strip() != "[SILENT]":
                self.put(place, "say", text=text[:60000])
            for c in json.loads(calls or "[]"):
                self.step(place, c["id"], c["function"]["name"], c["function"].get("arguments"))
        elif role == "tool" and call in self.steps:
            item = self.steps[call]["item"]
            bad = re.search(r'"exit_code": (?!0\b)-?\d', text[-400:]) or re.match(r'\{"error": "|\{"success": false', text)
            item["done"] = "bad" if bad else "ok"
            if item["k"] == "ask":
                said = [r.get("user_response") for r in json.loads(text)["responses"]]
                item["answer"] = one(", ".join(", ".join(map(str, a)) if isinstance(a, list) else str(a) for a in said if a) or "No answer", 600)

    def user(self, place, text, kind, meta, at):
        typed = meta.get("presentation") == "user" or kind == "steer"
        if kind == "hidden":
            return
        if kind == "internal_notification":
            return self.put(place, "say", text=text[:60000])
        if skill := re.match(r'\[IMPORTANT: The user has invoked the "([^"]+)"', text):
            return self.put(place, "me", text="/" + skill[1], pics=0, at=int(at * 1000))
        if kind == "async_delegation_complete" or not typed and text.startswith("[ASYNC DELEGATION"):
            return self.put(place, "line", text="A helper reported back")
        if kind == "process_complete" or not typed and text.startswith("[IMPORTANT:"):
            return self.put(place, "line", text="A background job reported back")
        if kind not in (None, "steer") or not typed and text.startswith(("[System:", "[STILL IN PROGRESS")):
            return
        text, pics = hermes_said(str(meta.get("typed_ask") or text))
        if text or pics:
            self.put(place, "me", text=text[:60000], pics=pics, at=int(at * 1000))

    def step(self, place, key, name, args):
        try:
            i = json.loads(args or "{}")
        except ValueError:
            i = {}
        i = i if isinstance(i, dict) else {}
        if name == "clarify":
            self.put(place, "ask", text="\n".join(str(q.get("question", "")) for q in i.get("questions") or [] if isinstance(q, dict)), step=key, done="")
        else:
            self.put(place, "do", text=hermes_label(name, i), step=key, done="")
        did = i.get("command") if name == "terminal" else i.get("code") if name in ("execute_code", "browser_exec") else None
        self.steps[key] = dict(item=self.items[-1], did=str(did or json.dumps(i, indent=1, ensure_ascii=False))[:CUT])

    def last(self, want):
        with self.lock:
            return dict(items=[dict(i) for i in self.items[-want:]], more=self.more or len(self.items) > want, queued=[])

    def detail(self, key):
        with self.lock:
            s = self.steps.get(key)
            if not s:
                return None
            out = (self.db.execute("SELECT content FROM messages WHERE session_id=? AND tool_call_id=? AND role='tool' ORDER BY id DESC LIMIT 1", (self.sid, key)).fetchone() or ("",))[0] or ""
            try:
                d = json.loads(out)
                out = "\n".join(str(d[k]) for k in ("output", "content", "error") if d.get(k)) or out
            except (ValueError, TypeError, AttributeError):
                pass
            return dict(did=s["did"], out=out[:CUT])


talks, talks_lock = {}, threading.Lock()


def keep(key, make):
    """The last few chats stay read."""
    with talks_lock:
        if key not in talks:
            new = make()
            if not new:
                return None
            while len(talks) >= 4:
                talks.pop(next(iter(talks)))
            talks[key] = new
        return talks[key]


def of(sid):
    """The Claude chat with this id, or None before its first message."""
    if not re.fullmatch(r"[0-9a-f-]{36}", str(sid)):
        return None
    return keep(sid, lambda: (found := next(PROJECTS.glob(f"*/{sid}.jsonl"), None)) and Talk(found))


def hermes(sid, home):
    """The Hermes chat with this id in this profile. Raises sqlite3.Error when its database cannot be read."""
    return keep((sid, home), lambda: Hermes(sid, home)) if sid and home else None


def panel(text, asking=False):
    """The same as card(), for Hermes: a box just above its input line, with a hint and mostly a countdown under it. None when there is no such box.
    asking: Hermes itself says that it waits for you. free: it wants typed words, so a message is the answer."""
    lines = text.rstrip().splitlines()
    end = next((n for n in range(len(lines) - 1, -1, -1) if re.match(r"╰─{8,}╯", lines[n])), None)
    under = [l for l in lines[end + 1:] if l.strip()] if end is not None else []
    if not under or len(under) > 8 or not under[0].startswith("  ") or not (asking or re.search(r"\(\d+s\)\s*$", under[0])):
        return None
    top = next((n for n in range(end - 1, -1, -1) if lines[n].startswith("╭─")), None)
    rows = [re.sub(r"^│ ?|\s*│\s*$", "", l) for l in lines[0 if top is None else top + 1:end]]
    free = any(re.match(r"\s*✎", l) for l in under)
    starts = {n: c for n, l in enumerate(rows) if (c := re.match(r"(\s*(?:❯ )?\s*)(?:\[([ x])\] )?\[?(\d)[.\]] (.*)", l))}
    at = next((n for n in sorted(starts, reverse=True) if "❯" in starts[n][1]), None)
    options, first, past = [], len(rows), len(rows)
    if at is not None:
        # the row with the arrow is a choice; its neighbours are those that start in the same column and count on
        wide, mine = len(starts[at][1]), [at]
        same = [n for n in starts if len(starts[n][1]) == wide]
        for step in (-1, 1):
            n = at
            while (near := next((m for m in (reversed(same) if step < 0 else same) if (m - n) * step > 0), None)) is not None and int(starts[near][3]) == int(starts[n][3]) + step:
                mine.append(near)
                n = near
        mine.sort()
        first = mine[0]
        for n in mine:
            past, words = n + 1, [starts[n][4]]
            while past < len(rows) and past not in starts and rows[past].strip() and len(rows[past]) - len(rows[past].lstrip()) > wide:
                words.append(rows[past].strip())
                past += 1
            tick = starts[n][2]
            options.append(dict(key=starts[n][3], text=({"x": "☑ ", " ": "☐ "}.get(tick, "") + " ".join(w.strip() for w in words))[:300], more=""))
        if options[0]["key"] != "1":
            options = []
        elif any(starts[n][2] for n in mine):      # several can be ticked, Enter sends them
            options.append(dict(key="Enter", text="Done", more=""))
    body = "\n\n".join(p for p in ("\n".join(rows[:first]).strip("\n"), "\n".join(rows[past:]).strip("\n")) if p.strip())
    if free and options:      # "Other" was picked: the other choices still help to read the question, but no longer answer it
        body += "\n\n" + "\n".join(o["text"] for o in options if o["key"] != "Enter")
        options = []
    return dict(text=body, cut=top is None, options=options, free=free, tag=hashlib.sha256(json.dumps([body, options, free]).encode()).hexdigest()[:16])


def card(text):
    """The question Claude has on its screen: its words, its numbered choices, and a tag that changes with it. The box begins at a solid line;
    dashed ones are inside it, around the command or the change. All of it must be shown: nobody should say yes to half a question."""
    lines = [re.sub(r"^\s*[│┃]|[│┃]\s*$", "", l).rstrip() for l in text.splitlines()]
    solid = lambda l: bool(re.match(r"\s*[╭┌]?[─━═▔▁]{8,}", l))
    inner = lambda l: bool(re.fullmatch(r"\s*[─━═▔▁╌┄╍┅╭╮╰╯┌┐└┘-]{8,}\s*", l))
    pick = [(n, int(c[1]), c[2].strip()) for n, l in enumerate(lines) if (c := re.match(r"\s*(?:[❯›>]\s*)?(\d)\.\s+(\S.*)", l))]
    first = next((n for n in range(len(pick) - 1, -1, -1) if pick[n][1] == 1), None)
    top, options = len(lines), []
    if first is not None:
        top, pick = pick[first][0], pick[first:]
        for at, (n, number, said) in enumerate(pick):
            if number != len(options) + 1:
                break
            under = lines[n + 1:pick[at + 1][0] if at + 1 < len(pick) else len(lines)]
            under = under[:next((k for k, l in enumerate(under) if not l.strip() or inner(l)), len(under))]
            options.append(dict(key=str(number), text=said[:200], more=" ".join(l.strip() for l in under)[:300]))
    begin, cut = 0, True
    for n in range(top - 1, -1, -1):
        if solid(lines[n]) and sum(bool(l.strip()) and not inner(l) for l in lines[n:top]) >= 2:
            begin, cut = n + 1, False
            break
    body = "\n".join(l for l in lines[begin:top] if not inner(l)).strip("\n")
    return dict(text=body, cut=cut, options=options, tag=hashlib.sha256(json.dumps([body, options]).encode()).hexdigest()[:16])
