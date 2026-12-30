#!/usr/bin/env bash
# Safe to run again. Nothing here needs root.
#   install.sh           TerMan in the start menu, and the auto-close check (does nothing until you turn auto-close on)
#   install.sh marks     working / done / needs you marks in tab names, for Claude Code, agy, OpenCode and Hermes
#   install.sh shell     `claude`, `agy` and `hermes` typed in bash start inside tmux
#   install.sh remove    takes all of it out again; your settings and chats stay
set -eu
d=$(cd "$(dirname "$0")" && pwd)
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications" units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
tmuxline="source-file \"$d/tmux.conf\"  # TerMan" shellline="[ -f \"$d/shell.sh\" ] && . \"$d/shell.sh\"  # TerMan"
addline() { grep -qxF -- "$2" "$1" 2>/dev/null || printf '%s\n' "$2" >> "$1"; }
dropline() { # only the exact line; a linked file stays a link
  [ -f "$1" ] && grep -qxF -- "$2" "$1" || return 0
  local rest; rest=$(grep -vxF -- "$2" "$1" || true); printf '%s\n' "$rest" > "$1"
}
menu() { ! command -v kbuildsycoca6 >/dev/null || kbuildsycoca6 >/dev/null 2>&1 || true; }

case "${1:-}" in
  "")
    command -v tmux >/dev/null || { echo "TerMan needs tmux."; exit 1; }
    python3 -c 'import sys, PyQt6.QtWidgets, PyQt6.QtNetwork; from PyQt6.QtGui import QImageReader as r; sys.exit(sys.version_info < (3, 11) or b"svg" not in [bytes(x) for x in r.supportedImageFormats()])' 2>/dev/null || { echo "TerMan needs Python 3.11 or newer with PyQt6 (Debian, Ubuntu: python3-pyqt6 and qt6-svg-plugins)."; exit 1; }
    mkdir -p "$apps"
    cat > "$apps/terman.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=TerMan
GenericName=Terminal manager
Comment=See, open and close terminals and AI chats, with the memory they use
Exec="$d/terman.py"
Icon=$d/terman.svg
Categories=Utility;
Keywords=terminal;claude;agy;memory;close;tmux;
DESK
    menu
    if command -v systemctl >/dev/null; then
      mkdir -p "$units"
      cat > "$units/terman-autoclose.service" <<UNIT
[Unit]
Description=TerMan: close chats that are hidden and idle

[Service]
Type=oneshot
ExecStart=/usr/bin/env python3 -B "$d/autoclose.py"
TimeoutStartSec=3min
Nice=5
UNIT
      cat > "$units/terman-autoclose.timer" <<UNIT
[Unit]
Description=TerMan: auto-close check every minute

[Timer]
OnActiveSec=1min
OnUnitInactiveSec=1min
AccuracySec=10s

[Install]
WantedBy=timers.target
UNIT
      cat > "$units/terman-mirror.service" <<UNIT
[Unit]
Description=TerMan: your chats on your phone (turn it on or off in TerMan)

[Service]
ExecStart=/usr/bin/env python3 -B "$d/mirror.py"
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
UNIT
      systemctl --user daemon-reload && systemctl --user enable --now terman-autoclose.timer || echo "Auto-close could not be set up; the rest works."
    fi
    echo "TerMan is in your start menu." ;;
  marks) command -v jq >/dev/null || { echo "The marks need jq."; exit 1; }
    addline ~/.tmux.conf "$tmuxline"; python3 -B "$d/marks/agent-mark-setup.py" ;;
  shell) addline ~/.bashrc "$shellline"; echo "Open a new terminal for it to start working." ;;
  remove)
    ! command -v systemctl >/dev/null || systemctl --user disable --now terman-autoclose.timer terman-mirror.service 2>/dev/null || true
    rm -f "$units/terman-autoclose.service" "$units/terman-autoclose.timer" "$units/terman-mirror.service" "$apps/terman.desktop"; menu
    python3 -B "$d/marks/agent-mark-setup.py" off
    dropline ~/.tmux.conf "$tmuxline"; dropline ~/.bashrc "$shellline"; echo "TerMan is removed. You can delete this folder." ;;
  *) sed -n '2,6p' "$0"; exit 1 ;;
esac
