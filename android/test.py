#!/usr/bin/env python3
"""The Android app on an emulator, with a mirror of its own (port, tmux, home): android/test.py SERIAL [picture folder]
Build first with TERMAN_PORT=18557 android/build.sh. Installs over TerMan there and clears its settings, so not for your own phone."""
import json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
S = sys.argv[1]; assert S.startswith("emulator-"), "only on an emulator"
HERE = Path(__file__).resolve().parent; W = Path(tempfile.mkdtemp()); PIC = Path(sys.argv[2]) if len(sys.argv) > 2 else W; L = "terman-android"; A = "io.github.ucslabs.terman"; bad = 0
os.environ.pop("TMUX", None); os.environ.update(HOME=str(W), TERMAN_STATE=str(W / "state"), TERMAN_TMUX=f"tmux -L {L}", TERMAN_MIRROR_PORT="18557", TERMAN_QUOTA="off", TERMAN_MIRROR_BIND="127.0.0.1", ANDROID_USER_HOME=f"{Path.home()}/.android")
sys.path.insert(0, str(HERE.parent)); import core, mirror
def ok(c, what):
    global bad
    bad += not c; print("ok  " if c else "FAIL", what, flush=True); c or shot(f"fail{bad}")
def adb(*a, **k): return subprocess.run(["adb", "-s", S, *a], capture_output=True, text=k.get("text", True), errors="replace" if k.get("text", True) else None).stdout
def sh(c): return adb("shell", c)
def shot(n): (PIC / f"{n}.png").write_bytes(adb("exec-out", "screencap", "-p", text=False))
def ui(): sh("uiautomator dump /sdcard/t.xml"); return sh("cat /sdcard/t.xml")
def see(t, wait=15):
    t = t.replace(".*", '[^"]*')      # never past the end of its own label
    end = time.time() + wait
    while time.time() < end:
        page = ui()      # the whole text first, then a part of one
        m = next((m for x in (f"(?:{t})", f'[^"]*(?:{t})[^"]*') if (m := re.search(rf'(?:text|content-desc)="{x}"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', page))), None)
        if m: a = list(map(int, m.groups())); return (a[0] + a[2]) // 2, (a[1] + a[3]) // 2
def box(): m = re.search(r'EditText"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', ui()); return m and tuple((int(m[i]) + int(m[i + 2])) // 2 for i in (1, 2))
def tap(t, wait=15):
    at = see(t, wait) if isinstance(t, str) else until(t, wait) and t()
    if at: sh(f"input tap {at[0]} {at[1]}")
    return bool(at)
def until(f, wait=12):
    end = time.time() + wait
    while time.time() < end:
        if f(): return True
        time.sleep(0.4)
T = lambda *a: core.run("tmux", "-L", L, *a).stdout
def serve(): p = subprocess.Popen([sys.executable, "-B", str(HERE.parent / "mirror.py")]); time.sleep(1.5); return p
sid = ""
def state(s): (core.SESSIONS / f"{pid}.json").write_text(json.dumps(dict(name="Garden plan", status=s, sessionId=sid)))
notes = lambda: sh("dumpsys notification --noredact")
shutil.copy("/usr/bin/bash", W / "claude"); core.SESSIONS.mkdir(parents=True); srv = serve()
T("-f", "/dev/null", "new-session", "-d", "-s", "garden", "-x", "100", "-y", "30", "-c", "/tmp", f"exec {W}/claude --norc -c 'cat; true'"); time.sleep(0.5); pid = T("list-panes", "-a", "-F", "#{pane_pid}").strip(); state("idle")
try:
    sh(f"dumpsys deviceidle whitelist -{A}; dumpsys deviceidle enable"); adb("uninstall", A); adb("install", "-r", str(HERE / "build/terman-test.apk")); sh(f"pm clear {A}; pm grant {A} android.permission.POST_NOTIFICATIONS; input keyevent WAKEUP; wm dismiss-keyguard; logcat -c; am start -W -n {A}/.MainActivity")
    ok(tap("Connect this phone", 40), "finds the computer by itself, no warning"); ok(until(mirror.waiting), "asks to be let in"); w = mirror.waiting(); ok(see(w["number"]), "shows the same number"); shot("pair"); mirror.answer(w["id"], True)
    ok(tap("ALLOW", 15), "asks once to stay awake"); ok(see("Garden plan"), "lists the chats"); shot("list")
    ok(until(lambda: "Tells you when a chat needs you" in notes()), "watches for news")
    tap("Garden plan"); ok(tap(box), "opens the chat"); sh("input text hello-from-app"); time.sleep(1); shot("chat"); tap("Send"); ok(until(lambda: T("capture-pane", "-p", "-t", "garden").count("hello-from-app") >= 1), "typing arrives"); sh("input keyevent BACK"); time.sleep(1)
    if not see("ready", 3): sh("input keyevent BACK")      # the first one closes the keyboard
    ok(see("ready", 8), "Back goes to the list")
    adb("push", str(HERE.parent / "screenshots/window.png"), "/sdcard/Pictures/share.png"); sh("content call --uri content://media --method scan_volume --arg external_primary"); n = re.search(r"_id=(\d+)", sh("content query --uri content://media/external/images/media --projection _id --where \"_display_name='share.png'\""))
    uri = f"content://media/external/images/media/{n[1] if n else 0}"      # also as data, which carries the permission to read it like a real Share does
    sh(f"am start -a android.intent.action.SEND -d {uri} -t image/png --eu android.intent.extra.STREAM {uri} --grant-read-uri-permission -n {A}/.MainActivity")
    ok(until(lambda: list(mirror.PHOTOS.glob("*.jpg"))), "a shared photo arrives"); ok(see("Tap the chat it is for"), "asks for which chat"); shot("shared"); tap("Garden plan"); until(box); shot("shared2"); tap("Send"); ok(until(lambda: "/photos/photo-" in T("capture-pane", "-p", "-J", "-t", "garden"), 15), "and goes into that chat")
    ok(until(lambda: "Take this photo out" not in ui()), "and leaves the strip")
    had = len(list(mirror.PHOTOS.glob("*.jpg"))); ok(tap("Add a photo"), "the photo button"); time.sleep(3); shot("choose"); print("     choices:", re.findall(r'text="([^"]+)"', ui()))
    ok(tap("Files|Gallery|Photos|Media"), "offers the gallery"); time.sleep(3); shot("gallery"); print("     gallery:", re.findall(r'(?:text|content-desc)="([^"]+)"', ui())[:30])
    tap("Photo taken"); time.sleep(1); shot("chosen"); tap(r"Add \(\d+\)|Add|Done", 5); ok(until(lambda: len(list(mirror.PHOTOS.glob("*.jpg"))) > had), "a photo from the gallery arrives"); shot("picked")
    had += 1; tap("Add a photo"); tap("Camera"); time.sleep(4); [tap("Next|NEXT|While using the app|Continue", 1) for _ in range(2)]; shot("camera"); ok(tap("Shutter.*", 8), "opens the camera"); time.sleep(3); shot("taken"); tap("Done|OK|Accept", 8); ok(until(lambda: len(list(mirror.PHOTOS.glob("*.jpg"))) > had), "a new picture arrives"); time.sleep(2); shot("camera2"); ok(until(box, 5) and ui().count("Take this photo out") == 2, "and the chat shows both photos")
    if not until(box, 3): sh(f"am start -n {A}/.MainActivity")
    state("busy"); sh("input keyevent HOME"); time.sleep(7); state("waiting"); ok(until(lambda: "Needs you" in notes()), "tells when a chat needs you"); sh("cmd statusbar expand-notifications"); time.sleep(1.5); shot("note"); ok(tap("Garden plan"), "the notification shows"); ok(until(box), "a tap opens that chat"); sh("input keyevent HOME")
    sh("cmd notification cancel_all; dumpsys battery unplug; input keyevent SLEEP"); time.sleep(2); idle = sh("dumpsys deviceidle force-idle"); state("busy"); time.sleep(8); before = notes().count("Garden plan"); state("waiting"); ok(until(lambda: notes().count("Garden plan") > before, 20), f"also while the phone sleeps ({idle.strip()})"); sh("dumpsys deviceidle unforce; dumpsys battery reset; input keyevent WAKEUP; wm dismiss-keyguard")
    sid = "0" * 8 + "-0000-0000-0000-" + "0" * 12; f = Path(W) / ".claude/projects/-tmp" / f"{sid}.jsonl"; f.parent.mkdir(parents=True); f.write_text(json.dumps(dict(type="assistant", uuid="a", message=dict(content=[dict(type="text", text="See [the plan](https://example.org/plan)\n```\npaste-me-please\n```")]))) + "\n")
    state("idle"); sh(f"am force-stop {A}; am start -W -n {A}/.MainActivity"); tap("Garden plan"); ok(see("the plan"), "a Claude chat as messages"); shot("talk"); tap("Copy"); time.sleep(1); shot("copied"); time.sleep(9); tap(box); time.sleep(1); sh("input keyevent 279"); ok(until(lambda: ui().count("paste-me-please") >= 2, 6), "copy, then paste"); shot("copy"); sh("input keyevent BACK"); time.sleep(1); adb("logcat", "-c"); tap("the plan"); ok(until(lambda: re.search(r"START.*VIEW.*https://example.org", adb("logcat", "-d"))), "a link opens in the browser")
    sh(f"am force-stop {A}"); srv.terminate(); srv.wait(); [(mirror.DIR / f).unlink() for f in ("cert.pem", "key.pem")]; srv = serve(); sh(f"am start -W -n {A}/.MainActivity"); ok(see("was not found", 40), "another computer at the same address is refused"); shot("refused")
    crash = [l for l in adb("logcat", "-d", "-s", "AndroidRuntime:E").splitlines() if A in l or "Exception" in l]; ok(not crash, f"no crash {crash[:3]}")
finally:
    srv.terminate(); T("kill-server"); sh(f"am force-stop {A}")
print("ANDROID FAILED" if bad else "ANDROID PASS"); sys.exit(bool(bad))
