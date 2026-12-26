#!/bin/bash
# Tests TerMan with stand-in chats in its own tmux, on a hidden desktop. Real terminals are not touched.
#   test/run.sh <empty work folder>     pictures: one.png two.png there
set -u; here="$(dirname "$(readlink -f "$0")")"; mkdir -p "$1"; export W="$(readlink -f "$1")"
export TERMAN_TMUX="tmux -L termantest" TERMAN_STATE="$W/state" TERMAN_WEZ="$W/wez" TERMAN_WARP=false TERMAN_WARP_CONF="$W/warp.toml" TERMAN_SOCK=terman-test.sock TERMAN_TEST="${TERMAN_TEST:-$here/gui.py}"
rm -rf "$W/state" "$W/wez.log"; printf '[general]\nrestore_session = true\n\n[agents.warp_agent.other]\nshow_agent_notifications = true\n' > "$W/warp.toml"; T="tmux -L termantest"; $T kill-server 2>/dev/null; sleep 0.5; cp /usr/bin/bash "$W/claude"
printf '#!/bin/bash\necho "$*" >> %q\n[[ "$*" == *" list "* ]] && echo "[]"\nexit 0\n' "$W/wez.log" > "$W/wez"; chmod +x "$W/wez"
C="$W/Projects"; mkdir -p "$W/state" "$C"/{Shop,Web,Garden,Tools/Camera}; printf '{"projects": "%s", "groups": ["Tools"], "idle_min": 120, "low_mem": true}' "$C" > "$W/state/settings.json"
$T -f /dev/null new-session -d -s Shop-2 -x 120 -y 30 -c $C/Shop "printf '\033[39m❯\u00a0half a message'; exec $W/claude --norc -c 'sleep 900; true'"
$T new-session -d -s Web -x 120 -y 30 -c $C/Web "printf '\033[39m❯\u00a0\033[2mjust a suggestion\033[0m'; exec $W/claude --norc -c 'sleep 900; true'"
$T new-session -d -s stuck -x 120 -y 30 -c $C/Garden "trap '' TERM; exec $W/claude --norc -c 'sleep 900; true'"      # ignores a polite close
$T new-session -d -s plain -c /tmp "exec bash --norc"
$T new-session -d -s job -c /tmp "bash --norc -c 'sleep 900; true'"
sleep 1
python3 -B "$here/core_test.py" || exit 1
# Private runtime folder: with the real one, KDE helpers crash, stay behind, and can unmount the real document portal.
unset DISPLAY; export QT_QPA_PLATFORM=wayland; R=$(mktemp -d); chmod 700 "$R"
timeout 50 env XDG_RUNTIME_DIR="$R" WAYLAND_DISPLAY=terman-test dbus-run-session -- kwin_wayland --virtual --width 1000 --height 800 --socket terman-test --no-lockscreen \
  --exit-with-session "env WAYLAND_DISPLAY=terman-test QT_QPA_PLATFORMTHEME=kde python3 -B $here/../terman.py" > "$W/gui.log" 2>&1 </dev/null
"$here/stop-leftovers.sh" "$R"
$T kill-server 2>/dev/null; grep -E '^(ok|FAIL|Trace|  File|[A-Za-z]*Error|terman:|GUI)' "$W/gui.log"; grep -q '^GUI PASS' "$W/gui.log"
