#!/usr/bin/env python3
"""TerMan: see every open terminal and Claude chat with its memory, also the hidden ones; open, close, reopen.
Closing this window quits TerMan and leaves the terminals alone. The working parts are in core.py."""
import os, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core, mirror, quota

HERE = Path(__file__).resolve().parent
GREEN, AMBER, GREY, BLUE, RED = "#3fb950", "#d4a72c", "#8a8f98", "#2f81f7", "#f85149"
STYLE = """
QFrame#card { background: palette(base); border: 1px solid palette(midlight); border-radius: 10px; }
QLabel#dim { color: palette(placeholder-text); }
QLabel#big { font-size: 20pt; font-weight: 600; }
QLabel#title { font-size: 15pt; font-weight: 600; }
QLabel#name { font-weight: 600; }
QLabel#cardtitle { color: palette(placeholder-text); font-size: 9pt; }
QPushButton { padding: 7px 16px; border-radius: 8px; border: 1px solid palette(mid); background: palette(button); }
QPushButton:hover { background: palette(midlight); }
QPushButton:disabled { color: palette(placeholder-text); border-color: palette(midlight); }
QPushButton#primary { background: #2f81f7; color: white; border: none; font-weight: 600; }
QPushButton#primary::menu-indicator, QPushButton#plain::menu-indicator { image: none; width: 0; }
QPushButton#icon { padding: 7px 9px; }
QScrollArea, QWidget#list { background: transparent; border: none; }
QScrollBar:vertical { background: palette(window); border: none; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #5b6068; border-radius: 4px; min-height: 30px; margin: 0 1px; }
QScrollBar::handle:vertical:hover { background: palette(placeholder-text); }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: palette(window); }
"""

ICONS = {       # 24 x 24 line drawings
    "pin": '<path d="M12 17v5M9 3h6M10 3v7l-4 4v3h12v-3l-4-4V3"/>',
    "eye": '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "closed eye": '<path d="M2 8a10.6 10.6 0 0 0 20 0M15 18l-.7-3.2M20 15l-1.7-2M4 15l1.7-2M9 18l.7-3.2"/>',
    "goto": '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    "close": '<path d="M5 5l14 14M19 5L5 19"/>',
    "usage": '<path d="M12 2v20M17 6.5C16 5 14.3 4.5 12 4.5c-3 0-5 1.3-5 3.6 0 5 10.5 2.5 10.5 7.8 0 2.3-2.3 3.6-5.5 3.6-2.7 0-4.7-.8-5.7-2.6"/>',
    "phone": '<rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M11 18h2"/>',
    "compact": '<path d="M4 12h16M12 2v6M9 5.5l3 3 3-3M12 22v-6M9 18.5l3-3 3 3"/>',
}

NAMES = {"claude": "Claude", "hermes": "Hermes", "agy": "Antigravity", "codex": "Codex"}
SIGNS = {       # whose chat it is: circle, drawing, line width, path. The same as in mirror.html; "" is a plain terminal
    "claude": ("#d97757", "#ffffff", 2.2, "M14.6 12.0L22.0 12.0M14.3 13.3L19.4 16.3M13.3 14.3L17.0 20.7M12.0 14.6L12.0 20.6M10.7 14.3L7.0 20.7M9.7 13.3L4.6 16.3M9.4 12.0L2.0 12.0M9.7 10.7L4.6 7.7M10.7 9.7L7.0 3.3M12.0 9.4L12.0 3.4M13.3 9.7L17.0 3.3M14.3 10.7L19.4 7.7"),
    "hermes": ("#e0b64a", "#1d1a10", 1.7, "M12 4v18M12 5.5C9 2.5 5.5 3 3 5c2.5 2.5 6 2.5 9 .5M12 5.5C15 2.5 18.5 3 21 5c-2.5 2.5-6 2.5-9 .5M8.5 10.5c0 3 7 3 7 6 0 2-3.5 2.5-3.5 2.5M15.5 10.5c0 3-7 3-7 6 0 2 3.5 2.5 3.5 2.5"),
    "agy": ("#4b7bec", "#ffffff", 2.2, "M4 20C8 17 9 4 12 4s4 13 8 16M8.5 14.5h7"),
    "codex": ("#e6e8eb", "#15171b", 1.8, "M12 3l7.8 4.5v9L12 21l-7.8-4.5v-9zM8.5 9.5l3 2.5-3 2.5M13 15h3"),
    "": ("#4a505b", "#ffffff", 2.2, "M5 7l5 5-5 5M12.5 17H19"),
}


def size(b):
    return f"{b / 1e9:.1f} GB" if b >= 0.95e9 else f"{b / 1e6:.0f} MB"


def ago(t):
    s = max(time.time() - t, 0)
    n, unit = (s / 60, "minute") if s < 3600 else (s / 3600, "hour") if s < 86400 else (s / 86400, "day")
    return "used just now" if s < 90 else f"used {n:.0f} {unit}{'' if round(n) == 1 else 's'} ago"


def span(m):
    return "off" if not m else f"{m / 60:g} h" if m >= 60 else f"{m:g} min"


def label(folder):
    if Path(folder) == Path.home():
        return "Home"
    try:
        return " / ".join(Path(folder).relative_to(core.root()).parts) or core.root().name
    except ValueError:
        return folder


def main():
    from PyQt6.QtCore import QObject, QRectF, QSize, Qt, QTimer, pyqtSignal
    from PyQt6.QtGui import QActionGroup, QColor, QIcon, QPainter, QPalette, QPen, QPixmap
    from PyQt6.QtNetwork import QLocalServer, QLocalSocket
    from PyQt6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QMenu, QMessageBox, QPushButton,
                                 QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

    app = QApplication(sys.argv)
    app.setApplicationName("terman")
    app.setApplicationDisplayName("TerMan")
    app.setDesktopFileName("terman")

    # launching it again brings up the window that is already there
    sock = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), os.environ.get("TERMAN_SOCK", "terman.sock"))
    other = QLocalSocket()
    other.connectToServer(sock)
    if other.waitForConnected(300):
        return 0
    QLocalServer.removeServer(sock)
    server = QLocalServer()
    server.listen(sock)

    class Signals(QObject):
        listed = pyqtSignal(object)
        done = pyqtSignal(object)
        quota = pyqtSignal(object)

    def icon(name, color="", fill="none"):
        """A drawing from ICONS in the text colour, grey when the button is off."""
        out = QIcon()
        for mode, c in ((QIcon.Mode.Normal, color or app.palette().buttonText().color().name()), (QIcon.Mode.Disabled, "#6b7078")):
            pic = QPixmap()
            pic.loadFromData((f'<svg xmlns="http://www.w3.org/2000/svg" width="72" height="72" viewBox="0 0 24 24" fill="{fill}" stroke="{c}" '
                              f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>').encode(), "SVG")
            out.addPixmap(pic, mode)
        return out

    signs = {}

    def sign(agent, wide):
        """The round sign of an agent, drawn twice as large for sharp screens."""
        key = (agent if agent in SIGNS else "", wide)
        if key not in signs:
            back, line, width, path = SIGNS[key[0]]
            pic = QPixmap()
            pic.loadFromData((f'<svg xmlns="http://www.w3.org/2000/svg" width="{wide * 2}" height="{wide * 2}" viewBox="0 0 38 38"><circle cx="19" cy="19" r="19" fill="{back}"/>'
                              f'<g transform="translate(7 7)" fill="none" stroke="{line}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"><path d="{path}"/></g></svg>').encode(), "SVG")
            pic.setDevicePixelRatio(2)
            signs[key] = pic
        return signs[key]

    class Elided(QLabel):
        """One line that shortens with … instead of widening the window."""
        def __init__(self, name):
            super().__init__()
            self.setObjectName(name)
            self.full = ""
            self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

        def set(self, text):
            self.full = text
            self.fit()

        def fit(self):
            self.setText(self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideRight, self.width()))

        def resizeEvent(self, e):
            super().resizeEvent(e)
            self.fit()

    class Ring(QWidget):
        """Circle graph: parts are (share of the whole 0-1, colour), the rest stays an empty track; text goes in the middle."""
        def __init__(self):
            super().__init__()
            self.parts, self.text = [], ""
            self.setFixedSize(62, 62)

        def set(self, parts, text, tip):
            self.parts, self.text = [(min(max(v, 0), 1), c) for v, c in parts if v > 0], text
            self.setToolTip(tip)
            self.setAccessibleName(tip)
            self.update()

        def paintEvent(self, e):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            box = QRectF(self.rect()).adjusted(4.5, 4.5, -4.5, -4.5)
            pen = QPen(self.palette().color(QPalette.ColorRole.Midlight), 7)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.drawEllipse(box)
            at, gap = 90.0, 5 if len(self.parts) > 1 else 0
            for v, c in self.parts:
                pen.setColor(QColor(c))
                p.setPen(pen)
                p.drawArc(box, round((at - gap / 2) * 16), -round(max(v * 360 - gap, 2) * 16))
                at -= v * 360
            if self.text:
                f = self.font()
                f.setPointSizeF(9.5)
                f.setBold(True)
                p.setFont(f)
                p.setPen(self.palette().color(QPalette.ColorRole.Text))
                p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text)

    class Row(QFrame):
        def __init__(self, win):
            super().__init__()
            self.setObjectName("card")
            self.dot, self.name, self.info, self.mem = QLabel(), Elided("name"), Elided("dim"), QLabel()
            self.sign = QLabel()
            self.sign.setFixedSize(36, 34)
            self.sign.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            self.dot.setParent(self.sign)      # how it is, on the corner of whose it is
            self.dot.setGeometry(21, 19, 15, 15)
            self.mem.setMinimumWidth(70)
            self.mem.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.b_keep, self.b_show, self.b_close = QPushButton(), QPushButton(), QPushButton()
            self.b_compact, self.b_goto = QPushButton(), QPushButton()
            self.pins = {False: icon("pin"), True: icon("pin", "#2f81f7", "#2f81f7")}
            for b, pic, name in ((self.b_goto, "goto", "Go to"), (self.b_compact, "compact", "Compact"), (self.b_keep, "pin", "Keep open"),
                                 (self.b_show, "eye", "Show"), (self.b_close, "close", "Close")):
                b.setObjectName("icon")
                b.setIcon(icon(pic))
                b.setIconSize(QSize(18, 18))
                b.setAccessibleName(name)
            self.b_goto.clicked.connect(lambda: win.act(core.goto, self.t))
            self.b_compact.clicked.connect(lambda: win.compact(self.t))
            self.b_keep.setCheckable(True)
            self.b_keep.setToolTip("Keep open: Auto-close, Close hidden and Close all leave this chat alone")
            self.b_keep.clicked.connect(lambda on: win.act(core.pin, self.t, on))
            self.eyes = {True: icon("eye"), False: icon("closed eye")}      # the eye tells how it is now; a click flips it
            self.b_show.clicked.connect(lambda: win.act(core.hide if self.t["shown"] else core.show, self.t))
            self.b_close.setToolTip("Close")
            self.b_close.clicked.connect(lambda: win.close_some([self.t]))
            text = QVBoxLayout()
            text.setSpacing(2)
            text.addWidget(self.name)
            text.addWidget(self.info)
            row = QHBoxLayout(self)
            row.setContentsMargins(14, 9, 10, 9)
            row.setSpacing(12)
            row.addWidget(self.sign)
            row.addLayout(text, 1)
            for w in (self.mem, self.b_goto, self.b_compact, self.b_keep, self.b_show, self.b_close):
                row.addWidget(w)
            keep = self.b_show.sizePolicy()
            keep.setRetainSizeWhenHidden(True)
            self.b_show.setSizePolicy(keep)

        def mouseDoubleClickEvent(self, e):
            if self.b_goto.isEnabled():
                win.act(core.goto, self.t)

        def set(self, t, closing):
            self.t = t
            self.b_goto.setEnabled(not closing)
            self.b_goto.setToolTip("Go to it: brings its tab to the front" if t["shown"] else f"Go to it: opens it in {win.opener()}")
            color = AMBER if t["busy"] else GREEN if t["shown"] else GREY
            self.dot.setStyleSheet(f"background: {color}; border: 2px solid palette(base); border-radius: 7px;")
            self.sign.setPixmap(sign(t.get("agent", ""), 32))
            self.sign.setAccessibleName(NAMES.get(t.get("agent"), "Terminal"))
            self.name.set(t["title"])
            bits = [NAMES[t["agent"]]] if t.get("agent") in NAMES else []
            bits += ["On screen" if t["shown"] else "Hidden", label(t["folder"])]
            if closing:
                bits.insert(-1, "closing…")
            elif t["busy"]:
                bits.insert(-1, "working now")
            elif t["state"] in ("shell", "waiting"):
                bits.insert(-1, "background job running" if t["state"] == "shell" else "waiting for your answer")
            if t["used"] and not t["shown"]:
                bits.append(ago(t["used"]))
            if t["unsent"]:
                bits.append("has an unsent message")
            self.info.set("  ·  ".join(bits))
            self.setToolTip(f"{t['title']}\n{t['folder']}\ntmux session: {t['name']}" + (f"\nUnsent: {t['unsent']}" if t["unsent"] else ""))
            self.mem.setText(size(t["mem"]))
            self.b_show.setVisible(t["key"].startswith("t:"))       # plain tabs cannot be hidden
            self.b_show.setIcon(self.eyes[t["shown"]])
            self.b_show.setAccessibleName("Hide" if t["shown"] else "Show")
            self.b_show.setToolTip("On screen. Click to hide it; it keeps running" if t["shown"]
                                   else f"Hidden. Click to show it in {win.opener()}")
            self.b_keep.setVisible(t["kind"] == "chat")
            self.b_keep.setChecked(t["keep"])
            can = t["state"] == "idle" and not t["unsent"]
            self.b_compact.setVisible(t["kind"] == "chat")
            self.b_compact.setEnabled(can and not closing)
            self.b_compact.setToolTip("Compact: shorten this chat's history to a summary, so it is lighter to pick up later" if can
                                      else "Compact: only when the chat is idle and has no unsent message")
            self.b_keep.setIcon(self.pins[bool(t["keep"])])
            self.b_close.setEnabled(not closing)

    class Window(QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("TerMan")
            self.setWindowIcon(QIcon(str(HERE / "terman.svg")))
            self.setStyleSheet(STYLE)
            self.setMinimumWidth(620)
            self.resize(760, 640)
            self.items, self.rows, self.closing, self.busy_listing = [], {}, set(), False
            self.first = next(iter(core.openers()), "")      # the terminal program in use
            self.pool, self.sig = ThreadPoolExecutor(8), Signals()
            self.sig.listed.connect(self.on_listed)
            self.sig.done.connect(self.on_done)
            self.sig.quota.connect(self.on_quota)
            self.quota_at, self.quota_busy = 0, False

            title = QLabel("TerMan")
            title.setObjectName("title")
            self.b_new = QPushButton("New terminal")
            self.b_new.setObjectName("primary")
            self.new_menu = QMenu(self)
            self.new_menu.aboutToShow.connect(self.fill_new)
            self.b_new.setMenu(self.new_menu)
            self.b_old = QPushButton("Reopen")
            self.b_old.setObjectName("plain")
            self.old_menu = QMenu(self)
            self.old_menu.aboutToShow.connect(self.fill_old)
            self.b_old.setMenu(self.old_menu)
            head = QHBoxLayout()
            head.addWidget(title)
            head.addStretch()
            self.b_phone = QPushButton()
            self.b_phone.setObjectName("icon")
            self.b_phone.setIcon(icon("phone"))
            self.b_phone.setIconSize(QSize(18, 18))
            self.b_phone.setAccessibleName("Phone")
            self.b_phone.setToolTip("Your chats on your phone")
            self.phone_menu = QMenu(self)
            self.phone_menu.aboutToShow.connect(self.fill_phone)
            self.b_phone.clicked.connect(lambda: self.phone_menu.popup(self.b_phone.mapToGlobal(self.b_phone.rect().bottomLeft())))
            self.asked = ""
            self.b_quota = QPushButton()
            self.b_quota.setObjectName("icon")
            self.b_quota.setIcon(icon("usage"))
            self.b_quota.setIconSize(QSize(18, 18))
            self.b_quota.setAccessibleName("Quota left")
            self.b_quota.clicked.connect(lambda: self.quota.setVisible(self.quota.isHidden()))
            self.b_quota.hide()
            head.addWidget(self.b_quota)
            head.addWidget(self.b_phone)
            head.addWidget(self.b_old)
            head.addWidget(self.b_new)

            cards = QHBoxLayout()
            self.values, self.rings = {}, {}
            for key, name in (("count", "OPEN TERMINALS"), ("mem", "THEIR MEMORY"), ("used", "MEMORY USED ON THIS PC")):
                card, a, b, c = QFrame(), QLabel(name), QLabel("-"), QLabel(" ")
                card.setObjectName("card")
                a.setObjectName("cardtitle")
                b.setObjectName("big")
                c.setObjectName("dim")
                col, line, ring = QVBoxLayout(), QHBoxLayout(card), Ring()
                for w in (a, b, c):
                    col.addWidget(w)
                line.addLayout(col, 1)
                line.addWidget(ring, 0, Qt.AlignmentFlag.AlignBottom)
                self.rings[key] = ring
                cards.addWidget(card, 1)
                self.values[key] = (b, c)

            self.quota = QFrame()      # only there when you ask for it with the $ button
            self.quota.setObjectName("card")
            grid = QGridLayout(self.quota)
            grid.setContentsMargins(14, 10, 14, 10)
            grid.setHorizontalSpacing(14)
            grid.setColumnStretch(2, 1)
            grid.setColumnStretch(3, 1)
            for n, text in enumerate(("QUOTA LEFT", "5 HOURS", "WEEK")):
                w = QLabel(text)
                w.setObjectName("cardtitle")
                grid.addWidget(w, 0, n and n + 1, 1, 1 if n else 2)
            self.quotas = {}
            for n, k in enumerate(("claude", "codex", "agy"), 1):
                pic, *cells = self.quotas[k] = [QLabel(), QLabel(NAMES[k]), QLabel(), QLabel()]
                pic.setPixmap(sign(k, 22))
                for at, w in enumerate((pic, *cells)):
                    grid.addWidget(w, n, at)
                    w.hide()
            self.quota.hide()

            box = QWidget()
            box.setObjectName("list")
            self.list = QVBoxLayout(box)
            self.list.setContentsMargins(0, 0, 4, 0)
            self.list.setSpacing(8)
            self.list.addStretch()
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            area.setWidget(box)

            self.note = QLabel()
            self.note.setObjectName("dim")
            self.b_hidden, self.b_all = QPushButton("Close hidden"), QPushButton("Close all")
            self.b_hidden.setToolTip("Close every terminal that is not on your screen")
            self.b_hidden.clicked.connect(lambda: self.close_some([t for t in self.items if not t["shown"]], True))
            self.b_all.clicked.connect(lambda: self.close_some(list(self.items), True))
            foot = QHBoxLayout()
            foot.addWidget(self.note, 1)
            self.b_auto = QPushButton()
            self.b_auto.setObjectName("plain")
            self.auto_menu = QMenu(self)
            self.auto_menu.aboutToShow.connect(self.fill_auto)
            self.b_auto.setMenu(self.auto_menu)
            self.b_alert = QPushButton()
            self.b_alert.setObjectName("plain")
            self.b_alert.setToolTip("How you hear that an agent is done or needs you")
            self.alert_menu = QMenu(self)
            self.alert_menu.aboutToShow.connect(self.fill_alert)
            self.b_alert.setMenu(self.alert_menu)
            foot.addWidget(self.b_alert)
            foot.addWidget(self.b_auto)
            foot.addWidget(self.b_hidden)
            foot.addWidget(self.b_all)

            col = QVBoxLayout(self)
            col.setSpacing(12)
            col.setContentsMargins(18, 16, 18, 16)
            col.addLayout(head)
            col.addLayout(cards)
            col.addWidget(self.quota)
            col.addWidget(area, 1)
            col.addLayout(foot)
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.refresh)
            self.timer.start(3000)
            self.refresh()

        # --- list
        def refresh(self):
            if self.busy_listing or self.isMinimized():
                return
            self.busy_listing = True
            self.pool.submit(self.list_now)
            if not self.quota_busy and time.time() - self.quota_at > 60 and quota.on():
                self.quota_busy = True
                self.pool.submit(self.quota_now)

        # --- how much of each plan is left
        def quota_now(self):
            try:
                self.sig.quota.emit(quota.get())
            except Exception as e:      # the list matters more; the next round tries again
                print("terman: quota", repr(e), file=sys.stderr)
                self.sig.quota.emit(None)

        def on_quota(self, agents):
            self.quota_at, self.quota_busy = time.time(), False
            if agents is None:
                return
            now = time.time()
            low = 100
            for k, cells in self.quotas.items():
                a = agents.get(k)
                for w in cells:
                    w.setVisible(bool(a))
                if not a:
                    continue
                tip, parts = [f"{NAMES[k]}: what is left"], [quota.current(q, now) for q in a["parts"]]
                own = [q for q in parts if k != "agy" or "Gemini" in q.get("group", "")] or parts      # the one its chats use by default
                for w, name in zip(cells[2:], ("5 hours", "Week")):
                    p = next((q for q in own if q["name"] == name), None)
                    if not p:
                        w.setText("–")
                        continue
                    low = min(low, p["left"])
                    color = RED if p["left"] < 10 else AMBER if p["left"] < 25 else GREEN
                    resets = f"resets {quota.clock(p['resets'], now)}" if p["resets"] and p["left"] < 99.5 else ""
                    w.setText(f'<span style="color:{color}"><b>{p["left"]:.0f}%</b></span>&nbsp; <span style="color:{GREY}">{resets}</span>')
                for q in parts:
                    tip.append(" ".join(x for x in (q.get("group", ""), f"{q['name']}: {q['left']:.0f}%") if x)
                               + (f", resets {quota.clock(q['resets'], now)}" if q["resets"] else ""))
                for w in cells:
                    w.setToolTip("\n".join(tip + [f"As of {quota.clock(a['at'], now)}"]))
            self.b_quota.setVisible(bool(agents))
            self.b_quota.setIcon(icon("usage", RED if low < 10 else AMBER if low < 25 else ""))
            self.b_quota.setToolTip("How much of each plan is left" + (f". One is down to {low:.0f}%" if low < 25 else ""))
            if not agents:
                self.quota.hide()

        def list_now(self):
            try:
                self.sig.listed.emit((core.terminals(), core.system_memory()))
            except Exception as e:      # keep the window alive; the next round tries again
                self.sig.listed.emit((None, repr(e)))

        def on_listed(self, data):
            self.busy_listing = False
            items, ram = data
            if items is None:
                self.note.setText("Could not read the terminals, trying again.")
                print("terman:", ram, file=sys.stderr)
                return
            QTimer.singleShot(0, self.ask_phone)
            self.items = items
            self.first = next(iter(core.openers()), "")
            self.auto_label()
            self.alert_label()
            for key in [k for k in self.rows if k not in {t["key"] for t in items}]:
                self.rows.pop(key).deleteLater()
            for i, t in enumerate(items):
                row = self.rows.get(t["key"])
                if row is None:
                    row = self.rows[t["key"]] = Row(self)
                if self.list.indexOf(row) != i:
                    self.list.removeWidget(row)
                    self.list.insertWidget(i, row)
                row.set(t, t["key"] in self.closing)
            hidden = [t for t in items if not t["shown"]]
            used, total = ram
            self.put("count", str(len(items)), f"{len(hidden)} hidden" if hidden else "none hidden")
            self.put("mem", size(sum(t["mem"] for t in items)), f"{size(sum(t['mem'] for t in hidden))} hidden" if hidden else " ")
            self.put("used", size(used), f"{(total - used) / 1e9:.1f} of {size(total)} free")
            working = [t for t in items if t["busy"]]
            still = [t for t in items if t["shown"] and not t["busy"]]
            rest, n = len(items) - len(working) - len(still), max(len(items), 1)
            self.rings["count"].set([(len(working) / n, AMBER), (len(still) / n, GREEN), (rest / n, GREY)], "",
                                    f"{len(working)} working, {len(still)} on screen, {rest} hidden")
            mem, low = sum(t["mem"] for t in items), sum(t["mem"] for t in hidden)
            self.rings["mem"].set([((mem - low) / total, BLUE), (low / total, GREY)], f"{100 * mem / total:.0f}%",
                                  f"{100 * mem / total:.0f}% of this PC's memory. Grey: the hidden ones")
            free, limit = total - used, core.settings()["low_gb"] * 1e9
            self.rings["used"].set([(used / total, RED if free < limit else AMBER if free < 2 * limit else GREEN)], f"{100 * used / total:.0f}%",
                                   f"{100 * used / total:.0f}% used. Yellow under {size(2 * limit)} free, red under {size(limit)} free")
            self.b_hidden.setEnabled(bool(hidden) and not self.closing)
            self.b_all.setEnabled(bool(items) and not self.closing)
            if not items:
                self.note.setText("No terminals are open.")
            elif not self.closing and self.note.text() == "No terminals are open.":
                self.note.setText("")

        def put(self, key, big, small):
            self.values[key][0].setText(big)
            self.values[key][1].setText(small)

        # --- open
        def fill_new(self):
            m = self.new_menu
            m.clear()
            have = core.openers()
            if have:
                sub = m.addMenu(f"Open in: {self.opener()}" + " " * 6)      # room for the arrow
                one = QActionGroup(sub)      # round buttons: one at a time
                for k in core.OPENERS:
                    if k in have:
                        a = sub.addAction(core.OPENERS[k][0], lambda k=k: self.set_opener(k))
                        a.setCheckable(True)
                        a.setChecked(k == have[0])
                        one.addAction(a)
            m.addAction("Plain terminal", lambda: self.act(core.open_window, Path.home()))
            m.addSection("Claude chat in")
            groups, top = {}, core.root()
            for f in core.folders():
                rel = f.relative_to(top).parts
                if len(rel) == 2:
                    if rel[0] not in groups:
                        groups[rel[0]] = m.addMenu(f"{rel[0]} projects")
                    groups[rel[0]].addAction(rel[1], lambda f=f: self.act(core.new_chat, f))
                else:
                    m.addAction(rel[0] if rel else "Home" if top == Path.home() else f"{top.name} (everything)", lambda f=f: self.act(core.new_chat, f))

            m.addSeparator()
            m.addAction("Choose project folder…", self.ask_projects)

        def ask_projects(self):
            d = QFileDialog.getExistingDirectory(self, "The folder your projects are in", str(core.root()))
            if d:
                core.save("settings.json", {**core.settings(), "projects": d})
                self.refresh()

        def opener(self):
            return core.OPENERS[self.first][0] if self.first else "a terminal"

        def set_opener(self, k):
            core.save("settings.json", {**core.settings(), "terminal": k})
            self.first = k
            self.note.setText(f"New and hidden terminals now open in {self.opener()}. Open ones stay where they are.")
            self.refresh()

        def fill_old(self):
            m = self.old_menu
            m.clear()
            running = {t["sid"] for t in self.items if t["sid"]}
            old = [c for c in core.closed() if c["sid"] not in running][:30]
            m.addSection("Closed from TerMan" if old else "Nothing closed from here yet")
            for c in old:
                when = time.strftime("%b %-d, ", time.localtime(c["at"])) + core.clock(c["at"])
                m.addAction(f"{c['title']}   ({label(c['folder'])}, {when})".replace("&", "&&"), lambda c=c: self.act(core.new_chat, c["folder"], c["sid"], c.get("agent", "claude")))
            m.addSeparator()
            m.addAction("Older chats…", lambda: self.act(core.open_window, core.root(), core.CCS_RESUME))

        # --- alerts when an agent is done or needs you
        def alert_label(self):
            on = [name for name, x in (("sound", core.settings()["alert_sound"]), ("pop-up", core.popup())) if x]
            self.b_alert.setText("Alerts: " + (" + ".join(on) or "off"))

        def fill_alert(self):
            m, sound, popup = self.alert_menu, core.settings()["alert_sound"], core.popup()
            m.clear()
            m.addSection("When an agent is done or needs you")
            a = m.addAction("Sound")
            a.setCheckable(True)
            a.setChecked(sound)
            a.triggered.connect(lambda *_: self.set_alert(sound=not sound))
            b = m.addAction("Pop-up in Warp")
            b.setCheckable(True)
            b.setChecked(bool(popup))
            b.setEnabled(popup is not None)
            b.triggered.connect(lambda *_: self.set_alert(popup=not popup))

        def set_alert(self, sound=None, popup=None):
            if sound is not None:
                core.save("settings.json", {**core.settings(), "alert_sound": sound})
            if popup is not None and not core.set_popup(popup):
                self.note.setText("Warp's settings could not be changed.")
            self.alert_label()

        # --- your chats on your phone (the work is done by mirror.py, a service)
        def fill_phone(self):
            m, on = self.phone_menu, mirror.switch() is True
            m.clear()
            m.addSection("Your chats on your phone")
            a = m.addAction("Phone mirror")
            a.setCheckable(True)
            a.setChecked(on)
            a.triggered.connect(lambda *_: self.set_phone(not on))
            if on:
                m.addAction(f"On the phone, open  {mirror.address()}", lambda: app.clipboard().setText(mirror.address()))
            n = len(mirror.phones())
            m.addSeparator()
            m.addAction(f"Forget phones ({n} connected)" if n else "No phone connected yet", self.forget_phones).setEnabled(bool(n))

        def set_phone(self, on):
            ok = mirror.switch(on)
            self.note.setText(ok if isinstance(ok, str) else f"On your phone, open {mirror.address()}. The first time the browser warns about the certificate." if ok
                              else "The phone mirror could not start." if on else "The phone mirror is off.")

        def forget_phones(self):
            mirror.forget()
            self.note.setText("All phones are forgotten. A phone has to ask again.")

        def ask_phone(self):
            """A phone asks to connect: only you, here, can let it in."""
            a = mirror.waiting()
            if not a or a["id"] == self.asked:
                return
            self.asked = a["id"]
            box = QMessageBox(self)
            box.setWindowTitle("TerMan")
            box.setIcon(QMessageBox.Icon.Question)
            box.setText(f"Let this phone in? Its screen must show {a['number']}.")
            box.setInformativeText(f"{a['name']}, at {a['ip']}. It will see your chats and can type in them, like you at this computer.")
            yes = box.addButton("Allow", QMessageBox.ButtonRole.AcceptRole)
            no = box.addButton("Don't allow", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(no)
            box.exec()
            mirror.answer(a["id"], box.clickedButton() is yes)

        # --- auto-close (the work is done by autoclose.py, started by a timer)
        def auto_label(self):
            s = core.settings()
            on = s["idle_min"] or s["low_mem"]
            text = "Auto-close: " + (span(s["idle_min"]) if s["idle_min"] or not on else "low memory")
            try:
                stale = time.time() - (core.STATE / "auto.json").stat().st_mtime > 300
            except OSError:
                stale = True
            self.b_auto.setText(text + (" (not running)" if on and stale else " (trial)" if on and s["trial_until"] > time.time() else ""))

        def set_auto(self, **change):
            core.save("settings.json", {**core.settings(), **change})
            self.auto_label()

        def fill_auto(self):
            m, s = self.auto_menu, core.settings()
            m.clear()

            def add(text, on, fn):
                a = m.addAction(text)
                a.setCheckable(True)
                a.setChecked(bool(on))
                a.triggered.connect(lambda *_: fn())
            m.addSection("Close chats hidden and idle for")
            times = sorted({0, 15, 30, 60, 120, 240, s["idle_min"]})
            for n in times:
                add(span(n).capitalize(), n == s["idle_min"], lambda n=n: self.set_auto(idle_min=n))
            m.addAction("Other time…", self.ask_auto)
            m.addSeparator()
            add(f"Close sooner when memory is low (under {s['low_gb']:g} GB free)", s["low_mem"], lambda: self.set_auto(low_mem=not s["low_mem"]))
            if s["trial_until"] > time.time():
                until = time.strftime("%b %-d, ", time.localtime(s["trial_until"])) + core.clock(s["trial_until"])
                add(f"Trial: only report, until {until}", True, lambda: self.set_auto(trial_until=0))
            m.addSeparator()
            m.addAction("What it did…", self.auto_log)

        def ask_auto(self):
            n, ok = QInputDialog.getInt(self, "TerMan", "Close hidden chats after this many idle minutes:", core.settings()["idle_min"] or 120, 5, 10080, 5)
            if ok:
                self.set_auto(idle_min=n)

        def auto_log(self):
            try:
                lines = (core.STATE / "autoclose.log").read_text().splitlines()[-20:]
            except OSError:
                lines = []
            QMessageBox.information(self, "TerMan", "\n".join(reversed(lines)) or "Auto-close has not closed anything yet.")

        def act(self, fn, *args):
            def work():
                ok = fn(*args)
                time.sleep(0.8)
                self.sig.done.emit(ok if isinstance(ok, str) else None if ok else "The terminal could not be opened.")
            self.pool.submit(work)

        def compact(self, t):
            self.note.setText(f"Compacting “{t['title']}”…")
            self.act(lambda: "Compact sent. The chat shows as working until it is done." if (r := core.compact(t)) is True else r)

        # --- close
        def close_some(self, ts, many=False):
            ts = [t for t in ts if t["key"] not in self.closing]
            kept = [t for t in ts if many and t["keep"]]
            ts = [t for t in ts if t not in kept]
            if not ts:
                if kept:
                    self.note.setText("Nothing closed: these are set to Keep open.")
                return
            busy, typed = [t for t in ts if t["busy"]], [t for t in ts if t["unsent"]]
            box = QMessageBox(self)
            box.setWindowTitle("TerMan")
            box.setIcon(QMessageBox.Icon.Question)
            keep = None
            if many:
                box.setText(f"Close {len(ts)} terminal{'s' if len(ts) > 1 else ''}?")
                lines = [f"•  {t['title']}" + (" (working now)" if t["busy"] else "") for t in ts[:15]]
                if len(ts) > 15:
                    lines.append(f"…and {len(ts) - 15} more")
            else:
                box.setText(f"Close “{ts[0]['title']}”?")
                lines = ["It is working right now, and closing stops that work."] if busy else []
            if any(t["kind"] == "chat" for t in ts):
                lines += [""] * bool(lines) + ["Chats stay saved. Use Reopen to get them back."]
            if kept:
                lines += ["", f"Staying open (Keep open): {', '.join(t['title'] for t in kept)}"]
            if typed:
                lines += ["", "These have a message you typed but did not send, and it will be lost:"] + [f"•  {t['title']}: {t['unsent'][:80]}" for t in typed[:5]]
            box.setInformativeText("\n".join(lines))
            if many and busy:
                keep = QCheckBox("Keep the ones that are working")
                keep.setChecked(True)
                box.setCheckBox(keep)
            yes = box.addButton("Close", QMessageBox.ButtonRole.AcceptRole)
            box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
            if many or busy or typed or ts[0]["kind"] == "chat":
                box.exec()
                if box.clickedButton() is not yes:
                    return
            if keep is not None and keep.isChecked():
                ts = [t for t in ts if not t["busy"]]
            if not ts:
                return
            self.closing |= {t["key"] for t in ts}
            self.note.setText("Closing…")
            for t in ts:
                if t["key"] in self.rows:
                    self.rows[t["key"]].set(t, True)

            def work():
                before = core.system_memory()[0]
                left = [t["title"] for t, gone in zip(ts, self.pool.map(core.close, ts)) if not gone]
                freed = before - core.system_memory()[0]
                self.closing -= {t["key"] for t in ts}
                text = f"Closed {len(ts) - len(left)}." + (f" Freed about {size(freed)}." if freed > 5e7 else "")
                self.sig.done.emit(text if not left else text + " Still open: " + ", ".join(left[:3]))
            closer.submit(work)

        def on_done(self, text):
            if text:
                self.note.setText(text)
            self.refresh()

        def changeEvent(self, e):
            super().changeEvent(e)
            if not self.isMinimized():
                QTimer.singleShot(0, self.refresh)

    closer = ThreadPoolExecutor(1)
    win = Window()

    def again():
        c = server.nextPendingConnection()
        if c:
            c.close()
        win.showNormal()
        win.raise_()
        win.activateWindow()
    server.newConnection.connect(again)
    win.show()
    if os.environ.get("TERMAN_TEST"):
        exec(compile(Path(os.environ["TERMAN_TEST"]).read_text(), "test", "exec"), {"app": app, "win": win, "QTimer": QTimer, "core": core})
    code = app.exec()
    os._exit(code)


if __name__ == "__main__":
    sys.exit(main())
