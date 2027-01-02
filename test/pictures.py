# TERMAN_TEST=test/pictures.py test/run.sh <folder>: the README's pictures, with made-up chats
from PyQt6.QtWidgets import QApplication
import os, time
W, G, now = os.environ["W"], 1e9, time.time(); P = str(core.root())
def chat(i, title, folder, mem, **k): return {**dict(key=f"t:c{i}", kind="chat", agent="claude", name=f"c{i}", title=title, folder=f"{P}/{folder}", pid=1, start="1", shown=True, busy=False, unsent="", mem=mem * G, used=now - 60, sid="x", state="idle", since=now, keep=False), **k}
fake = [chat(1, "Checkout page: card fields", "Shop", .62, busy=True, state="busy"), chat(2, "Tidy the photo gallery", "Web", .31, agent="agy"),
        chat(3, "Plan the raised beds", "Garden", .48, state="waiting", agent="hermes"), {**chat(4, "Plain terminal", "Shop", .012), "kind": "shell", "agent": "", "state": ""},
        chat(5, "Camera colour profiles", "Tools/Camera", .55, shown=False, used=now - 5400, keep=True), chat(6, "Old invoices import", "Shop", .44, shown=False, used=now - 9000, unsent="also check the totals")]
def go():
    win.timer.stop()
    if win.busy_listing: return QTimer.singleShot(200, go)      # a listing under way would bring the test's own rows back
    win.on_listed((fake, (9.4 * G, 33.3 * G))); win.on_quota({k: {"at": now, "parts": [dict(name="5 hours", left=l, resets=now + r), dict(name="Week", left=l - 9, resets=now + 50 * r)]} for k, l, r in (("claude", 62, 7000), ("codex", 91, 12000), ("agy", 18, 4000))}); win.b_auto.setText("Auto-close: 2 h"); QTimer.singleShot(700, shoot)      # the old rows go first
def shoot():
    assert set(win.rows) == {t["key"] for t in fake}
    win.grab().save(f"{W}/window.png")
    win.fill_new(); win.new_menu.popup(win.mapToGlobal(win.rect().topLeft())); QApplication.processEvents(); win.new_menu.grab().save(f"{W}/new-menu.png")
    print("GUI PASS", flush=True); os._exit(0)
QTimer.singleShot(1500, go)
