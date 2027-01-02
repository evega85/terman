# runs inside the window (TERMAN_TEST): drives the buttons and takes pictures of the window only
from PyQt6.QtWidgets import QApplication, QMessageBox, QCheckBox
import os
W = os.environ["W"]; res = []
def ok(c, what): res.append(bool(c)); print("ok  " if c else "FAIL", what, flush=True)
def dialog(press, shot=None, look=None):
    def go():
        b = QApplication.activeModalWidget()
        if not isinstance(b, QMessageBox): ok(False, "question appeared"); return
        if shot: b.grab().save(f"{W}/{shot}")
        if look: look(b)
        next(x for x in b.buttons() if x.text().replace("&", "") == press).click()
    QTimer.singleShot(500, go)
def names(): return {t["name"] for t in core.terminals()}
def one():
    ok(set(win.rows) == {"t:Shop-2", "t:plain", "t:job"}, "rows match"); win.grab().save(f"{W}/one.png")
    G = 1e9; fake = [{**win.items[0], "key": f"t:f{i}", "title": f"Example chat {i + 1}", "kind": "chat", "unsent": "", "state": "idle", "busy": i < 2, "shown": i < 5, "mem": 0.41 * G} for i in range(9)]
    real_items = win.items; win.on_listed((fake, (7.1 * G, 33.3 * G))); ring = win.rings
    ok([round(v * 9) for v, _ in ring["count"].parts] == [2, 3, 4] and ring["mem"].text == "11%" and ring["used"].text == "21%", "rings show the right shares")
    col = lambda free: (win.on_listed((fake, ((33.3 - free) * G, 33.3 * G))), ring["used"].parts[0][1])[1]
    ok(len({col(20), col(6), col(3)}) == 3, "used memory ring changes colour as it fills up"); QApplication.processEvents(); win.grab().save(f"{W}/low.png"); col(26.2); QApplication.processEvents(); pic = win.grab(); pic.save(f"{W}/rings.png"); im = pic.toImage(); ok(im.pixelColor(im.width() - 21, 560) == im.pixelColor(4, 560), "no black strip behind the scrollbar")
    win.on_listed(([], (7 * G, 33.3 * G))); ok(not ring["count"].parts and ring["mem"].text == "0%", "rings with nothing open"); win.on_listed((real_items, core.system_memory()))
    import time, mirror; now = time.time(); ok(win.quota.isHidden(), "no quota bar without figures"); P = lambda l, r, **k: dict(name="Week", left=l, resets=r, **k)
    F = lambda l, r, **k: {**P(l, r, **k), "name": "5 hours"}; win.on_quota({"claude": {"at": now, "parts": [F(83, now + 9000), P(8, now + 90000)]}, "agy": {"at": now, "parts": [F(73, now + 9000, group="Gemini Models"), P(5, 0, group="Claude and GPT models")]}})
    ok(win.quota.isHidden() and not win.b_quota.isHidden() and "8%" in win.b_quota.toolTip(), "quota: out of sight, its button warns"); win.b_quota.click(); q = {k: [w.text() for w in v] for k, v in win.quotas.items()}
    ok(not win.quota.isHidden() and "83%" in q["claude"][2] and "8%" in q["claude"][3] and "#f85149" in q["claude"][3] and "73%" in q["agy"][2] and q["agy"][3] == "–" and win.quotas["codex"][1].isHidden(), f"quota: 5 hours and week, red when low {q}")
    ok({r.sign.accessibleName() for r in win.rows.values()} >= {"Claude", "Terminal"}, "each row has the sign of its agent"); QApplication.processEvents(); win.grab().save(f"{W}/quota.png"); win.b_quota.click(); ok(win.quota.isHidden(), "quota: and away again")
    mirror.switch = lambda on=None: True; mirror.address = lambda: "https://192.0.2.7:8557"; win.fill_phone(); pick = [x.text() for x in win.phone_menu.actions()]; ok(any("192.0.2.7" in x for x in pick) and "No phone connected yet" in pick, "phone menu: the address, no phones")
    asks = lambda i: mirror.write("ask.json", dict(id=i, number="4821", at=time.time(), ip="192.0.2.9", name="Android 16")); asks("a1"); dialog("Don't allow", "phone.png", lambda b: ok("4821" in b.text(), "a phone asks, with its number")); win.ask_phone()
    ok(mirror.read("answer.json", {}) == {"id": "a1", "yes": False}, "not allowed"); asks("a2"); dialog("Allow"); win.ask_phone(); ok(mirror.read("answer.json", {}) == {"id": "a2", "yes": True} and mirror.waiting() is None, "allowed")
    win.fill_new(); ok(any(a.text() == "Plain terminal" for a in win.new_menu.actions()) and {"Shop", "Projects (everything)", "Tools projects"} <= {a.text() for a in win.new_menu.actions()}, "new menu, with the project folders")
    sub = lambda: (win.fill_new(), {a.text(): a for a in next(a for a in win.new_menu.actions()[:1] if a.text().startswith("Open in")).menu().actions()})[1]
    first, want = win.opener(), {n for n, c, _ in core.OPENERS.values() if core.shutil.which(c[0])}
    ok(first == "Warp" and set(sub()) == want and sub()["Warp"].isChecked(), f"terminal choice: installed ones only, Warp first: {sorted(sub())}")
    sub()["WezTerm"].trigger(); ok(core.settings()["terminal"] == "wezterm" and core.openers()[0] == "wezterm" and sub()["WezTerm"].isChecked() and not sub()["Warp"].isChecked() and win.opener() == "WezTerm", "picking another one saves it")
    win.new_menu.popup(win.mapToGlobal(win.rect().topLeft())); QApplication.processEvents(); win.new_menu.grab().save(f"{W}/new.png"); m = next(a for a in win.new_menu.actions()[:1]).menu(); m.popup(win.mapToGlobal(win.rect().center())); QApplication.processEvents(); m.grab().save(f"{W}/openin.png"); ok(sum(a.isChecked() for a in m.actions()) == 1 and all(a.actionGroup() and a.actionGroup().isExclusive() for a in m.actions()), "one terminal program at a time"); m.close(); win.new_menu.close(); sub()["Warp"].trigger(); ok(core.settings()["terminal"] == "warp" and core.settings()["idle_min"] == 120, "and back, other settings kept")
    win.fill_old(); ok(sum("Garden" in a.text() or "Web" in a.text() for a in win.old_menu.actions()) >= 2, "reopen menu")
    win.fill_auto(); pick = {x.text(): x for x in win.auto_menu.actions()}
    ok(pick["2 h"].isChecked() and any("memory is low" in x and pick[x].isChecked() for x in pick), "auto-close menu: 2 h and low memory on")
    win.auto_menu.popup(win.mapToGlobal(win.rect().center())); QApplication.processEvents(); win.auto_menu.grab().save(f"{W}/menu.png"); win.auto_menu.close(); pick = {x.text(): x for x in win.auto_menu.actions()}
    pick["30 min"].trigger(); ok(core.settings()["idle_min"] == 30 and win.b_auto.text().startswith("Auto-close: 30 min"), "picking a time saves it")
    win.set_auto(idle_min=45); win.fill_auto(); ok(any(x.text() == "45 min" and x.isChecked() for x in win.auto_menu.actions()), "own time shows in the menu")
    toml = core.WARP_CONF.read_text(); act = lambda n: (win.fill_alert(), {x.text(): x for x in win.alert_menu.actions()}[n])[1]
    ok(str(core.WARP_CONF).startswith(W) and win.b_alert.text() == "Alerts: sound + pop-up", "alerts: both on at first")
    act("Pop-up in Warp").trigger(); ok(win.b_alert.text() == "Alerts: sound" and core.popup() is False and not act("Pop-up in Warp").isChecked(), "pop-up off, sound stays")
    act("Sound").trigger(); ok(win.b_alert.text() == "Alerts: off" and core.settings()["alert_sound"] is False and core.settings()["idle_min"] == 45, "sound off, auto-close kept")
    win.alert_menu.popup(win.mapToGlobal(win.rect().center())); QApplication.processEvents(); win.alert_menu.grab().save(f"{W}/alerts.png"); win.alert_menu.close(); win.grab().save(f"{W}/foot.png")
    act("Pop-up in Warp").trigger(); act("Sound").trigger(); ok(win.b_alert.text() == "Alerts: sound + pop-up" and core.popup() is True and core.settings()["alert_sound"], "both on again")
    ok(core.WARP_CONF.read_text().startswith(toml.rstrip()), "the rest of Warp's settings is untouched")
    core.WARP_CONF.write_text("[agents.warp_agent.other]\nx = 1\nshow_agent_notifications = true # note\n\n[z]\ny = 2\n"); core.set_popup(False)
    ok(core.WARP_CONF.read_text() == "[agents.warp_agent.other]\nx = 1\nshow_agent_notifications = false\n\n[z]\ny = 2\n", "changes a line that is already there")
    odd = 'agents = {warp_agent = {other = {}}}\n'; core.WARP_CONF.write_text(odd); ok(core.set_popup(False) is False and core.WARP_CONF.read_text() == odd, "a file it cannot change safely is left alone")
    core.WARP_CONF.write_text("broken = "); ok(core.popup() is None and core.set_popup(True) is False and not act("Pop-up in Warp").isEnabled(), "broken file: switch greyed out"); core.WARP_CONF.write_text(toml)
    core.pin(win.rows["t:Shop-2"].t, True); ok(next(t for t in core.terminals() if t["name"] == "Shop-2")["keep"], "Keep open sticks"); ok(win.rows["t:plain"].b_keep.isHidden(), "no Keep open on plain terminals")
    ok(not win.rows["t:Shop-2"].b_compact.isEnabled() and win.rows["t:plain"].b_compact.isHidden(), "Compact only for idle chats")
    ok(isinstance(core.compact(win.rows["t:Shop-2"].t), str) and core.unsent("Shop-2") == "half a message", "compact leaves an unsent message alone")
    win.items = core.terminals(); pinned = [t for t in win.items if t["keep"]]; win.close_some(pinned, True)
    ok(win.note.text().startswith("Nothing closed") and "Shop-2" in names(), "Close all and Close hidden skip Keep open")
    r = win.rows["t:Shop-2"]; real = r.t; r.set({**r.t, "keep": True, "state": "idle", "unsent": ""}, False); r.b_compact.setEnabled(True); q = win.rows["t:plain"]; was = q.t; q.set({**was, "shown": True}, False); ok("Click to hide" in q.b_show.toolTip() and "Click to show" in r.b_show.toolTip(), "open ones can be hidden, hidden ones shown"); win.grab().save(f"{W}/pinned.png")
    ok(all(not b.icon().isNull() and b.toolTip() for b in (r.b_goto, r.b_compact, r.b_keep, r.b_show, r.b_close)), "every symbol has a picture and a hover name"); r.set(real, False); q.set(was, False)
    core.pin(win.rows["t:Shop-2"].t, False); win.items = core.terminals()
    dialog("Cancel", "ask1.png", lambda b: ok("half a message" in b.informativeText(), "warns about the unsent message"))
    win.rows["t:Shop-2"].b_close.click(); ok("Shop-2" in names(), "cancel keeps it")
    dialog("Close", "ask2.png", lambda b: ok(b.checkBox() and b.checkBox().isChecked(), "offers to keep working ones"))
    win.b_hidden.click(); QTimer.singleShot(5000, two)
def two():
    ok(names() == {"job"}, "close hidden keeps the working one"); ok(set(win.rows) == {"t:job"}, "list updated"); ok(win.note.text().startswith("Closed 2."), win.note.text())
    win.grab().save(f"{W}/two.png")
    dialog("Close", None, lambda b: b.checkBox().setChecked(False)); win.b_all.click(); QTimer.singleShot(5000, three)
def three():
    ok(names() == set() and not win.rows, "close all closes everything"); win.grab().save(f"{W}/three.png")
    print("GUI PASS" if all(res) else "GUI FAILED", flush=True); os._exit(0)
QTimer.singleShot(2500, one)
