#!/usr/bin/env python3
"""The suggested next message in the Android app, with a real finger: android/hint_test.py SERIAL [picture folder]. On an emulator only, see test.py."""
import json, os, re, shutil, subprocess, sys, tempfile, time, uuid
from pathlib import Path
S = sys.argv[1]; assert S.startswith("emulator-"), "only on an emulator"
HERE = Path(__file__).resolve().parent; W = Path(tempfile.mkdtemp()); PIC = Path(sys.argv[2]) if len(sys.argv) > 2 else W; L = "terman-android-hint"; A = "io.github.ucslabs.terman"; bad = 0
os.environ.pop("TMUX", None); os.environ.update(HOME=str(W), TERMAN_STATE=str(W / "state"), TERMAN_TMUX=f"tmux -L {L}", TERMAN_MIRROR_PORT="18557", TERMAN_QUOTA="off", TERMAN_MIRROR_BIND="127.0.0.1", ANDROID_USER_HOME=f"{Path.home()}/.android")
sys.path.insert(0, str(HERE.parent)); import core, mirror, talk
def ok(c, what):
    global bad
    bad += not c; print("ok  " if c else "FAIL", what, flush=True)
def adb(*a, text=True): return subprocess.run(["adb", "-s", S, *a], capture_output=True, text=text).stdout
sh = lambda c: adb("shell", c)
def shot(n): (PIC / f"{n}.png").write_bytes(adb("exec-out", "screencap", "-p", text=False))
def ui(): sh("uiautomator dump /sdcard/t.xml"); return sh("cat /sdcard/t.xml")
def until(f, wait=20):
    end = time.time() + wait
    while not (r := f()) and time.time() < end: time.sleep(0.3)
    return r
def see(t, wait=20):
    def look():
        m = re.search(rf'(?:text|content-desc)="[^"]*{t}[^"]*"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', ui()); return m and ((int(m[1]) + int(m[3])) // 2, (int(m[2]) + int(m[4])) // 2)
    return until(look, wait)
def tap(t): at = see(t); at and sh(f"input tap {at[0]} {at[1]}"); return bool(at)
T = lambda *a: core.run("tmux", "-L", L, *a).stdout
HINT = "draw the second roof option with the lower slope and compare both"; keyboard = lambda: "mInputShown=true" in sh("dumpsys input_method")
box = lambda: (m := re.search(r'text="([^"]*)"[^>]*EditText', ui()) or re.search(r'EditText[^>]*text="([^"]*)"', ui())) and m[1]
sid = str(uuid.uuid4()); f = talk.PROJECTS / "-tmp" / f"{sid}.jsonl"; f.parent.mkdir(parents=True); f.write_text(json.dumps(dict(type="assistant", uuid="a", parentUuid=None, timestamp="2026-12-29T20:00:00Z", message=dict(content=[dict(type="text", text="Roof done.")]))) + "\n")
shutil.copy("/usr/bin/bash", W / "claude"); core.SESSIONS.mkdir(parents=True); (W / "box.py").write_text(f"print('\\x1b[2J\\x1b[39m❯\\u00a0\\x1b[2m{HINT}\\x1b[0m', flush=True)\nsaid = input()\nopen({str(W / 'got')!r}, 'w').write(said)\nimport time; time.sleep(999)\n")
T("-f", "/dev/null", "new-session", "-d", "-s", "garden", "-x", "100", "-y", "30", "-c", "/tmp", f"exec {W}/claude --norc -c 'python3 {W}/box.py; true'"); time.sleep(0.8); pid = T("list-panes", "-a", "-F", "#{pane_pid}").strip()
(core.SESSIONS / f"{pid}.json").write_text(json.dumps(dict(name="Garden plan", status="idle", sessionId=sid))); srv = subprocess.Popen([sys.executable, "-B", str(HERE.parent / "mirror.py")]); time.sleep(1.5)
try:
    sh(f"dumpsys deviceidle whitelist +{A}"); adb("uninstall", A); adb("install", "-r", str(HERE / "build/terman-test.apk")); sh(f"dumpsys deviceidle whitelist +{A}; pm grant {A} android.permission.POST_NOTIFICATIONS; input keyevent WAKEUP; wm dismiss-keyguard"); adb("reverse", "tcp:18557", "tcp:18557")
    sh(f"am start -n {A}/.MainActivity"); tap("Connect this phone"); until(mirror.waiting) and mirror.answer(mirror.waiting()["id"], True); tap("Garden plan"); at = see("second roof"); ok(at, "the suggestion stands above the box"); shot("app1")
    sh(f"input swipe {at[0]} {at[1]} {at[0]} {at[1]} 1200"); time.sleep(1.5); shot("app2"); page = ui()
    ok(box() == HINT, f"a long press puts it in the box {box()!r}"); ok(keyboard(), "with the keyboard open"); ok(not re.search('"(Copy|Select all|Share)"', page), "and nothing gets selected"); ok(not (W / "got").exists(), "nothing was sent")
    for ms in (400, 600, 3000):
        sh("input keycombination 113 29"); sh("input keyevent DEL"); at = see("second roof"); sh(f"input swipe {at[0]} {at[1]} {at[0]} {at[1]} {ms}"); time.sleep(1.5); ok(box() == HINT and not (W / "got").exists(), f"held for {ms} ms: in the box, not sent")
    sh("input text X"); time.sleep(0.7); ok(box() == HINT + "X", "typing goes on at its end"); sh("input keycombination 113 29"); sh("input keyevent DEL"); at = see("second roof"); ok(at and not box().startswith("draw"), "emptied, it comes back")
    clear = lambda: (sh("input keycombination 113 29"), sh("input keyevent DEL"), see("second roof"))[2]
    sh(f"input tap {at[0]} {at[1]}"); time.sleep(1.5); ok(box() == HINT and not (W / "got").exists() and keyboard(), "a tap puts it in the box too, nothing sent")
    clear(); b = see("Send"); sh(f"input swipe {b[0]} {b[1]} {b[0]} {b[1]} 1200"); time.sleep(1.5); shot("app4"); page = ui(); ok(box() == HINT and not (W / "got").exists(), f"holding Send puts it in the box {box()!r}"); ok(not re.search('"(Copy|Select all|Share)"', page), "and does not select the word Send")
    clear(); b = see("Send"); sh(f"input tap {b[0]} {b[1]}"); ok(until(lambda: (W / "got").exists()) and (W / "got").read_text() == HINT, "Send with an empty box sends it as it is"); shot("app3")
    sh("input text Y"); time.sleep(0.7); b = see("Send"); sh(f"input swipe {b[0]} {b[1]} {b[0]} {b[1]} 900"); time.sleep(1); ok(not re.search('"(Copy|Select all|Share)"', ui()), "also not with your own text in the box")
    T("new-session", "-d", "-s", "spare", "-c", "/usr", "bash --norc"); sh("input keyevent BACK"); w = int(re.search(r"(\d+)x", sh("wm size"))[1]); at = see("usr"); left = lambda: "spare" in T("list-sessions")
    sh(f"input swipe {w * 3 // 4} {at[1]} {w // 6} {at[1]} 300"); ok(see("Undo", 4) and left(), "swiped to the left: not closed yet"); shot("app5"); ok(until(lambda: not left(), 15), "and then closed")
    at = see("Garden plan"); sh(f"input swipe {w // 4} {at[1]} {w * 5 // 6} {at[1]} 300"); ok(see("Undo", 4), "swiped to the right: going to sleep"); ok(see("Sleeping", 20) and "garden" not in T("list-sessions"), "and asleep"); shot("app6")
finally:
    srv.terminate(); srv.wait(5); T("kill-server"); shutil.rmtree(W, ignore_errors=True) if PIC != W else None
print("APP HINT FAILED" if bad else "APP HINT PASS"); sys.exit(bool(bad))
