#!/bin/bash
# Opens real WezTerm windows on a hidden desktop with a private runtime folder: first window, second window, showing a hidden one.
set -u; here="$(dirname "$(readlink -f "$0")")"; R=$(mktemp -d); chmod 700 $R; mkdir -m 700 $R/wezterm; export XDG_RUNTIME_DIR=$R TERMAN_TMUX="tmux -L termanwin" TERMAN_WARP=false; unset DISPLAY TMUX TMUX_PANE WEZTERM_UNIX_SOCKET WEZTERM_PANE
$TERMAN_TMUX -f /dev/null new-session -d -s hid -c /tmp "exec bash --norc"
cat > $R/t.py <<P
import sys,time; sys.path.insert(0,"$here/..")
import core
def ok(c,w): print("ok  " if c else "FAIL",w,flush=True)
ok(core.wez_env() is None,"no window yet"); core.open_window("/tmp")
for _ in range(60):
    if core.wez_panes(): break
    time.sleep(.25)
ok(len(core.wez_panes())==1,"first window opens"); core.open_window("/usr"); time.sleep(1.5)
p=core.wez_panes(); ok(len({x["window_id"] for x in p})==2 and any(x["cwd"].rstrip("/").endswith("/usr") for x in p),"second window, right folder")
h=next(t for t in core.terminals() if t["name"]=="hid"); ok(not h["shown"],"hidden one is hidden"); core.show(h); time.sleep(1.5)
ts=core.terminals(); ok(next(t for t in ts if t["name"]=="hid")["shown"],"Show brings it on screen"); ok(len(ts)==3,"each terminal listed once: %d"%len(ts))
w=next(t for t in ts if t["key"][0]=="w"); ok(core.close(w) and len(core.terminals())==2,"closes a plain window")
P
timeout 40 env WAYLAND_DISPLAY=tw dbus-run-session -- kwin_wayland --virtual --xwayland --width 1200 --height 900 --socket tw --no-lockscreen --exit-with-session "env WAYLAND_DISPLAY=tw python3 -B $R/t.py" > "$R/out" 2>&1 </dev/null
grep -E '^(ok|FAIL|Trace)|Error' "$R/out" 
$TERMAN_TMUX kill-server 2>/dev/null; "$here/stop-leftovers.sh" "$R"
