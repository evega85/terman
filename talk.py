"""A Claude chat as messages, for the phone: read from the file Claude Code keeps of it (~/.claude/projects/*/<id>.jsonl), never written to.
That file is Claude Code's own and may change with any version: what is not understood is left out, and the terminal view always works."""
import hashlib, json, os, re, threading
from pathlib import Path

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


talks, talks_lock = {}, threading.Lock()


def of(sid):
    """The chat with this id, or None before its first message."""
    if not re.fullmatch(r"[0-9a-f-]{36}", str(sid)):
        return None
    with talks_lock:
        if sid not in talks:
            found = next(PROJECTS.glob(f"*/{sid}.jsonl"), None)
            if not found:
                return None
            while len(talks) >= 4:
                talks.pop(next(iter(talks)))
            talks[sid] = Talk(found)
        return talks[sid]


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
