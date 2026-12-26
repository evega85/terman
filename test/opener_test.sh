#!/bin/bash
# Show, Go to, Hide, plain window and Close with a real terminal program, on a hidden desktop with a throwaway home.
#   opener_test.sh konsole | kitty | wezterm      (TERMAN_KITTY=/path/to/kitty for one that is not installed)
set -u; here="$(dirname "$(readlink -f "$0")")"; export K="${1:?which terminal}"; R=$(mktemp -d); [[ "$R" == /tmp/tmp.* ]] || exit 1; chmod 700 "$R"; mkdir -m 700 "$R/run" "$R/run/wezterm"
export R TERMAN_TMUX="/usr/bin/tmux -S $R/tmux.sock" TERMAN_STATE=$R/state
$TERMAN_TMUX -f "$here/../tmux.conf" new-session -d -s hid -c /tmp "exec bash --norc"; $TERMAN_TMUX set -g focus-events on; $TERMAN_TMUX new-session -d -s "two b" -c /usr "exec bash --norc"
cat > $R/t.py <<P
import os,subprocess,sys,time; sys.path.insert(0,"$here/..")
import core
K=os.environ["K"]
def ok(c,w): print("ok  " if c else "FAIL",w,flush=True)
def get(n): return next(t for t in core.terminals() if t["name"]==n)
def until(f,s=8):
    end=time.time()+s
    while time.time()<end and not f(): time.sleep(.2)
    return f()
def focused(): return sorted(l.split("\\t")[0] for l in core.run(*core.TMUX,"list-clients","-F","#{session_name}\\t#{client_flags}").stdout.splitlines() if "focused" in l)
core.save("settings.json",{"terminal":K}); ok(core.openers()[0]==K,f"{K} is the chosen one")
for k in core.OPENERS:
    if k!=K: core.OPENERS[k]=(k,core.OPENERS[k][1],lambda *a,k=k: ok(False,f"fell back to {k}"))
table=core.proc_table; inside=lambda n: {core.host(int(p),table())[0] for p in core.clients(n)}
core.show(get("hid")); ok(until(lambda: get("hid")["shown"]),"Show"); ok(inside("hid")=={{"wezterm":"wezterm-gui"}.get(K,K)},f"it is in {inside('hid')}")
core.show(get("two b")); ok(until(lambda: get("two b")["shown"]),"a second one, name with a space"); time.sleep(1)
for n in ("hid","two b","hid"):
    r=core.goto(get(n)); ok(r is True and until(lambda: focused()==[n],4),f"Go to {n}: {r} {focused()}")
if K=="wezterm": ok(until(lambda: all("TerMan" not in w["title"] for w in core.wez_panes()),3),f"titles are put back: {[w['title'] for w in core.wez_panes()]}")
front=subprocess.Popen([sys.executable,"-c","from PyQt6.QtWidgets import *; a=QApplication([]); w=QLabel('in front'); w.resize(700,500); w.show(); a.exec()"],env={**os.environ,"QT_QPA_PLATFORM":"wayland"},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
ok(until(lambda: focused()==[]),"another window is in front"); core.goto(get("two b")); ok(until(lambda: focused()==["two b"],4),"Go to brings it forward again"); front.kill(); front.wait()
old={t["key"] for t in core.terminals()}; core.open_window("/usr/lib"); new=lambda: [t for t in core.terminals() if t["key"] not in old]
ok(until(lambda: len(new())==1) and new()[0]["folder"]=="/usr/lib","a plain window is listed once, right folder"); p=new()[0]; ok(until(lambda: focused()==[]) and core.goto(get("hid")) is True and until(lambda: focused()==["hid"],4) and core.goto(p) is True and until(lambda: focused()==[],4),"Go to a plain window")
env=core.env_of(p["pid"]); ok("WARP_FOCUS_URL" not in env and env.get("TERM_PROGRAM")!="WarpTerminal","nothing of Warp leaks in")
ok(core.close(p) and until(lambda: not new()),"Close a plain window"); ok(core.hide(get("hid")) is True and until(lambda: not get("hid")["shown"]) and get("two b")["shown"],"Hide: only that one, it still runs")
P
timeout 58 env -u DISPLAY -u TMUX -u TMUX_PANE -u XDG_DATA_HOME -u XDG_CONFIG_HOME -u WEZTERM_UNIX_SOCKET HOME=$R XDG_RUNTIME_DIR=$R/run WARP_FOCUS_URL=warp://session/no TERM_PROGRAM=WarpTerminal WAYLAND_DISPLAY=topen dbus-run-session -- kwin_wayland --virtual --xwayland \
  --width 1100 --height 800 --socket topen --no-lockscreen --exit-with-session "env WAYLAND_DISPLAY=topen python3 -B $R/t.py" > "$R/out" 2>&1 </dev/null
grep -E '^(ok|FAIL|Trace)|^[A-Za-z]+Error|^  File' "$R/out"; n=$(grep -c '^ok' "$R/out"); bad=$(grep -cE '^(FAIL|Trace)' "$R/out"); [ "$n" -ge 14 ] || tail -5 "$R/out"
$TERMAN_TMUX kill-server 2>/dev/null
"$here/stop-leftovers.sh" "$R/run" 2>/dev/null; for p in $(pgrep -u "$USER" .); do grep -qzxF "HOME=$R" /proc/$p/environ 2>/dev/null && kill $p 2>/dev/null; done; sleep 0.5; rm -rf --one-file-system "${R:?}"
[ "$n" -ge 14 ] && [ "$bad" = 0 ] && echo "OPENER PASS $K"
