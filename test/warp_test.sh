#!/bin/bash
# Show and Hide with the real Warp, on a hidden desktop with a throwaway home. Your own Warp is not touched.
#   warp_test.sh warm    Warp is already open        warp_test.sh cold    Warp is not running
set -u; here="$(dirname "$(readlink -f "$0")")"; mode="${1:-warm}"; R=$(mktemp -d); chmod 700 $R; mkdir -p $R/run $R/.config/warp-terminal; chmod 700 $R/run
mkdir $R/bin; printf '#!/bin/bash\nexec /usr/bin/tmux -S %s/tmux.sock "$@"\n' $R > $R/bin/tmux
printf '#!/bin/bash\necho "$*" >> %s/claude.log\nwhile sleep 1; do :; done\n' $R > $R/bin/claude; chmod +x $R/bin/*
echo "PATH=$R/bin:\$PATH" | tee $R/.profile > $R/.bashrc; mkdir -p $R/.claude/projects/p; echo '{"cwd": "/usr"}' > $R/.claude/projects/p/a.jsonl
export TMUX_TMPDIR=$R TERMAN_TMUX="$R/bin/tmux" TERMAN_STATE=$R/state OUTER="${DISPLAY:-none}" MODE=$mode R
printf '{"prefs": {"HasCompletedOnboarding": "true", "HasCompletedHOAOnboarding": "true"}}\n' > $R/.config/warp-terminal/user_preferences.json
$TERMAN_TMUX -f /dev/null new-session -d -s hid -c /tmp "exec bash --norc"; $TERMAN_TMUX new-session -d -s "two b" -c /usr "exec bash --norc"; $TERMAN_TMUX set -g focus-events on
cat > $R/t.py <<P
import os,subprocess,sys,time; sys.path.insert(0,"$here/..")
import core
def ok(c,w): print("ok  " if c else "FAIL",w,flush=True)
if os.environ.get("DISPLAY","") in ("",os.environ["OUTER"]): ok(False,"has its own display"); sys.exit()
def get(n): return next(t for t in core.terminals() if t["name"]==n)
def ours(p):
    try: return os.environ["R"].encode() in open(f"/proc/{p}/environ","rb").read()
    except OSError: return False      # just ended
def shells():
    t=core.proc_table(); return {p for p,(up,name,_) in t.items() if name=="bash" and t.get(up,(0,""))[1]=="warp" and ours(p)}
def until(f,s=8):
    end=time.time()+s
    while time.time()<end and not f(): time.sleep(.2)
    return f()
core.wez_window=lambda *a: ok(False,"fell back to WezTerm")
if os.environ["MODE"]=="warm":
    subprocess.Popen(["warp-terminal"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); ok(until(shells,15),"Warp is open"); time.sleep(1)
start=shells(); s=time.time(); core.show(get("hid")); ok(get("hid")["shown"],f"Show opens it in Warp ({time.time()-s:.1f} s)")
core.show(get("two b")); ok(get("two b")["shown"],"a second one, name with a space")
def focused():
    return sorted(l.split("\\t")[0] for l in core.run(*core.TMUX,"list-clients","-F","#{session_name}\\t#{client_flags}").stdout.splitlines() if "focused" in l)
n=len(shells())
for name in ("hid","two b","hid"):
    r=core.goto(get(name)); ok(r is True and until(lambda: focused()==[name]),f"Go to: {name} is in front {r} {focused()}")
ok(len(shells())==n,"Go to opens no extra tab")
front=subprocess.Popen([sys.executable,"-c","from PyQt6.QtWidgets import *; a=QApplication([]); w=QLabel('in front'); w.resize(700,500); w.show(); a.exec()"],env={**os.environ,"QT_QPA_PLATFORM":"wayland"},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
ok(until(lambda: focused()==[]),"another window is in front of Warp")
core.goto(get("two b")); ok(until(lambda: focused()==["two b"]),"Go to brings Warp's window forward too"); front.kill(); front.wait()
ok(core.host(os.getpid(),core.proc_table())==("",0),"knows it is not in a terminal program itself")
ok(not core.WARP_TAB.exists(),"the saved tab is cleaned up"); mine=shells()-start; print("     shells in Warp:",len(start),"before,",len(start|mine),"after")
hosts={core.proc_table()[int(c)][0] for n in ("hid","two b") for c in core.clients(n)}
ok(core.hide(get("hid")) is True and core.hide(get("two b")) is True,"Hide"); ok(until(lambda: not hosts & shells()) and not get("hid")["shown"] and not get("two b")["shown"],"their Warp tabs are gone, the terminals still run")
core.show(get("hid")); ok(get("hid")["shown"],"Show again after Hide")
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(2) as x: a=[x.submit(core.new_chat,"/usr"),x.submit(core.new_chat,"/usr","abc")]; a=[f.result() for f in a]
ts=[t for t in core.terminals() if t["name"] in ("usr","usr-2")]; ok(all(a) and len(ts)==2 and all(t["shown"] and t["kind"]=="chat" for t in ts),"New chat and Reopen at the same moment: two chats in Warp")
ok("--resume abc" in open(os.environ["R"]+"/claude.log").read(),"Reopen passes the chat's id")
ok(core.open_window("/usr/share",core.CCS_RESUME) and core.running(core.CCS_RESUME),"Older chats opens")
old={t["key"] for t in core.terminals()}; core.open_window("/usr/lib"); new=[t for t in core.terminals() if t["key"] not in old]
ok(len(new)==1 and new[0]["key"][0]=="p" and new[0]["folder"]=="/usr/lib","a plain Warp tab opens and is listed with its folder")
ok(len({t["key"] for t in core.terminals()})==len(core.terminals()) and core.close(new[0]) and until(lambda: new[0]["key"] not in {t["key"] for t in core.terminals()}),"closing it from the list works")
P
PATH="$R/bin:$PATH" timeout 55 env -u DISPLAY -u TMUX -u TMUX_PANE -u XDG_DATA_HOME -u XDG_CONFIG_HOME HOME=$R XDG_RUNTIME_DIR=$R/run WAYLAND_DISPLAY=twarp dbus-run-session -- kwin_wayland --virtual --xwayland \
  --width 1100 --height 800 --socket twarp --no-lockscreen --exit-with-session "env WAYLAND_DISPLAY=twarp python3 -B $R/t.py" > "$R/out" 2>&1 </dev/null
grep -E '^(ok|FAIL|Trace|     shells)|^[A-Za-z]+Error|^  File' "$R/out"; n=$(grep -c '^ok' "$R/out"); bad=$(grep -cE '^(FAIL|Trace)' "$R/out")
$TERMAN_TMUX kill-server 2>/dev/null
for p in $(pgrep -u "$USER" .); do grep -qzF "HOME=$R" /proc/$p/environ 2>/dev/null && kill $p 2>/dev/null; done; sleep 0.5; rm -rf "$R" 2>/dev/null
[ "$n" -ge 18 ] && [ "$bad" = 0 ] && echo "WARP PASS $mode"
