#!/bin/bash
# install.sh in a throwaway home, with stand-ins for systemctl and tmux: nothing real is touched.
set -u; d="$(dirname "$(dirname "$(readlink -f "$0")")")"; R=$(mktemp -d); [[ "$R" == /tmp/tmp.* ]] || exit 1; bad=0
mkdir -p "$R/bin" "$R/home/.claude" "$R/proj/My.App"; for c in systemctl tmux kbuildsycoca6; do printf '#!/bin/bash\necho "%s $*" >> %q\n[ "$1" = has-session ] && exit 1\nexit 0\n' $c "$R/log" > "$R/bin/$c"; done
printf '#!/bin/bash\necho "direct $(basename "$0") $*"\n' > "$R/bin/claude"; cp "$R/bin/claude" "$R/bin/agy"; chmod +x "$R"/bin/*
own='{"model": "x", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine.sh"}]}]}}'; echo "$own" > "$R/home/.claude/settings.json"; echo 'alias x=y' > "$R/home/.bashrc"; echo 'set -g mouse on' > "$R/home/.tmux.conf"
in_home() { env -u XDG_DATA_HOME -u XDG_CONFIG_HOME -u TMUX HOME="$R/home" PATH="$R/bin:$PATH" "$@"; }
ok() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; bad=1; fi; }
for i in 1 2; do for a in "" marks shell; do in_home "$d/install.sh" $a > "$R/out" 2>&1; ok $? "install.sh $a, run $i"; done; done
h="$R/home"; grep -q "Exec=\"$d/terman.py\"" "$h/.local/share/applications/terman.desktop"; ok $? "start menu entry"
grep -q "enable --now terman-autoclose.timer" "$R/log"; ok $? "auto-close check started"
[ -f "$R/home/.config/systemd/user/terman-mirror.service" ] && ! grep -q "enable.*terman-mirror" "$R/log"; ok $? "the phone mirror is there, and off"
[ "$(grep -c TerMan "$h/.bashrc")$(grep -c TerMan "$h/.tmux.conf")" = 11 ]; ok $? "one line each in .bashrc and .tmux.conf after two runs"
[ "$(jq '.hooks.Stop | length' "$h/.claude/settings.json")" = 2 ] && grep -q mine.sh "$h/.claude/settings.json"; ok $? "your own hooks stay"
/usr/bin/tmux -L termaninst -f "$h/.tmux.conf" new-session -d "sleep 5"; [ "$(/usr/bin/tmux -L termaninst show -gv set-titles)" = on ]; ok $? "tmux reads the added line"; /usr/bin/tmux -L termaninst kill-server
sh_() { in_home script -qec "bash --norc -c 'cd $R/proj/My.App; . $d/shell.sh; $1'" /dev/null < /dev/null; }
[[ "$(sh_ 'claude -p hi; claude mcp list; agy models; agy --print=x; TMUX=1 claude')" != *$'\n'*new-session* ]] && [ "$(sh_ 'claude -p hi; claude mcp list; agy models; agy --print=x' | grep -c direct)" = 4 ]; ok $? "scripted runs go straight through"
: > "$R/log"; sh_ 'claude --resume; agy hello' >/dev/null; grep -q 'new-session -d -s My_App .* claude --resume' "$R/log" && grep -q 'new-session -d -s My_App-agy .* agy hello' "$R/log"; ok $? "claude and agy start in tmux"
in_home "$d/install.sh" remove >/dev/null 2>&1; ok $? "remove"
[ "$(cat "$h/.bashrc")" = 'alias x=y' ] && [ "$(cat "$h/.tmux.conf")" = 'set -g mouse on' ] && [ "$(jq -S . "$h/.claude/settings.json")" = "$(jq -S . <<<"$own")" ] && [ ! -e "$h/.local/share/applications/terman.desktop" ] && ! grep -q agent-mark "$h/.gemini/config/hooks.json"; ok $? "everything is back as it was"
rm -rf --one-file-system "${R:?}"; [ $bad = 0 ] && echo "INSTALL PASS"; exit $bad
