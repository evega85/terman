# TerMan

A small terminal manager for Linux, made for people who run many AI coding chats. It lists every open terminal and every [Claude Code](https://claude.com/claude-code) and Antigravity (`agy`) chat, also the hidden ones, with the memory each one uses.

![TerMan](screenshots/window.png)

## What it does
- **Hide and show:** chats run in [tmux](https://github.com/tmux/tmux), so closing a tab only hides them. Bring one back with a click.
- **Go to:** brings the tab or window of that terminal to the front. Double-clicking the row does the same.
- **Close and Reopen:** a closed chat can be opened again where you left off.
- **Compact:** has an idle chat shorten its own history.
- **Auto-close (off at first):** closes hidden chats that have been idle for a time you choose, or sooner when memory runs low. Never one that is on screen, working, waiting for you, has an unsent message, or is set to Keep open.
- **On your phone (off at first):** see your chats on your phone and type in them, see below.
- **Quota left ($ button):** how much of your Claude Code, Codex and agy plans is left, and when it resets.
- **Your terminal program:** Warp, WezTerm, Konsole or Kitty. New terminal > Open in.
- **Marks in tab names (optional):** ⏳ working, ✅ done, 🔴 needs you, 🔵 done but background work still runs. With a sound if you like.

## Install
Needs Python 3.11 or newer, PyQt6 with SVG pictures, tmux, and one of the four terminal programs. On Debian and Ubuntu:
```
sudo apt install tmux jq python3-pyqt6 qt6-svg-plugins
```
Then download it to a folder where it can stay:
```
git clone https://github.com/evega85/terman.git
cd terman
./install.sh          # start menu entry and the auto-close check
./install.sh shell    # optional: typing `claude`, `agy` or `hermes` in bash starts the chat in tmux
./install.sh marks    # optional: marks in the tab names; adds hooks to Claude Code and agy, a plugin to OpenCode 2 and Hermes Agent
```
Without `shell`, only chats started from TerMan can be hidden and shown. `./install.sh remove` takes everything out again.

**What it changes:** `shell` adds one line to `~/.bashrc`. `marks` adds one line to `~/.tmux.conf` and hooks to `~/.claude/settings.json` and `~/.gemini/config/hooks.json`, and keeps a copy of those two files first. Your own hooks stay. If OpenCode 2 is installed, it also links a small plugin into `~/.config/opencode/plugins`. The same for Hermes Agent, in the profile that plain `hermes` opens (`terman-marks` in `hermes plugins list`).

## Project folders
![New terminal menu](screenshots/new-menu.png)

Use New terminal > Choose project folder, and pick the folder your projects are in. Each folder in it is then listed.
If some of those hold projects themselves, name them under `groups` in `~/.local/state/terman/settings.json`:
```
"projects": "/home/you/Projects", "groups": ["Tools"]
```

## On your phone
Press the phone button, turn on Phone mirror, and open the address it shows on your phone, on the same Wi-Fi. The browser warns the first
time, because the page has its own certificate. Press Connect on the phone, and Allow in TerMan if both show the same number.

You see the live screen of every chat and terminal that runs in tmux, with a box to type in and keys like Esc and the arrows. **Fit** makes
the chat as wide as the phone while you look at it, also on the computer; it goes back when you leave it or type at the computer.

- Swipe to scroll back, also in Claude Code; **Newest** jumps back to the end.
- **Claude and Hermes chats open as messages:** your messages in bubbles, answers as normal text, and what was done in one line you can open. When it asks
  something, you see the whole question and press your choice. The Terminal button shows the real screen; other agents and terminals always open there.
  TerMan reads this from what Claude Code and Hermes Agent keep of their chats and never changes it.
- When the chat suggests your next message, it stands above the box: tap it to edit it in the box, or press Send with an empty box to send it as it is.
- What you send while a chat works waits on the computer until that turn is done. Until then you can edit it, remove it or send it now.
- Each chat has the sign and colour of its agent. The $ button shows what is left of each plan, for 5 hours and for the week; it turns red when one runs low.
- Swipe a chat to the right to let it sleep: its program ends and frees its memory, and it stays under Sleeping until you tap it to go on. Swipe to the left to close it.
  You have 5 seconds to undo, and it asks first when something would be lost. What auto-close closes is under Sleeping too.
- Drag the two lines at the right of a chat to put the list in your own order. New ones come first.
- The copy icon is on your own messages, on every answer, and on each box with code or a prompt.
- The camera button adds photos to a message for Claude Code, Antigravity or Hermes Agent. They are made smaller first, which also leaves out where they
  were taken, and TerMan deletes its copies after about a month.
- A phone you allow can do everything you can do in those terminals. Lost it? Phone button > Forget phones.
- Only devices on your own network can reach it, over https. It does not go through anyone's server, so it does not work away from home.
- With a firewall, open TCP port 8557 for your own network. For ufw: `sudo ufw allow from 192.168.1.0/24 to any port 8557 proto tcp` (with your network's numbers).

### The Android app
The same page without the browser: no certificate warning, it finds the computer by itself, and you get a notification when a chat needs
you or is done after more than 15 seconds of work (not while you type at the computer). Photos and text can be shared to it from other apps.
Build it with `android/build.sh` (Android SDK and a JDK, no Gradle) and install it with `adb install -r android/build/terman.apk`.
- It remembers the certificate of the computer it first connects to and talks to no other one. After a new certificate, press Connect to another computer.
- Notifications need one quiet connection on Wi-Fi, so it asks to keep running in the background. On a locked phone the chat's name is hidden if you
  hide sensitive content there. "Off until I open TerMan" in its silent notification stops it.

## Known limits
- Made and tested on KDE Plasma 6 with Wayland. On other desktops, Go to picks the right tab but may not bring its window to the front.
- Terminals started without tmux can be listed, gone to and closed, but not hidden.
- agy chats are only known to be idle when the marks are installed; without them, auto-close and Compact leave agy alone.
- OpenCode gets the marks only; TerMan does not hide, show or auto-close its chats.
- Hermes Agent chats are only known to be idle when the marks are installed; without them, auto-close leaves them alone.
- A chat stopped with Esc in Claude Code or agy can keep ⏳ until your next message.
- English only for now.
- Shared as is. Bug reports are welcome, but answers may be slow.

TerMan itself sends nothing to the internet: it talks to tmux, your terminal program and your desktop, and to your phone if you turn that on.
For Quota left it runs `claude /usage` and `agy usage` every ten minutes while the window or the list on the phone is open; those ask Anthropic and Google, as the
programs always do. Turn it off with `"quota": false` in `~/.local/state/terman/settings.json`.
It is not made by or connected to Anthropic, Google or the makers of the terminal programs.

## Tests
They use stand-in chats, their own tmux and a hidden desktop (`test/hidden-test`, needs `kwin_wayland` and systemd), so your terminals are left alone.
```
test/run.sh /tmp/terman-test        # the window
python3 test/auto_test.py           # auto-close rules
python3 test/quota_test.py          # quota figures
TERMAN_PORT=18557 android/build.sh && python3 android/test.py emulator-5554      # the Android app, on an emulator only
TERMAN_PORT=18557 android/build.sh && python3 android/hint_test.py emulator-5554 # the suggested next message there
python3 test/talk_test.py           # chats as messages; with a folder and Playwright also the page
python3 test/hermes_talk_test.py    # the same with the real Hermes Agent
python3 test/mirror_test.py         # phone mirror; with a folder and Playwright also its page
python3 test/agent_mark_test.py     # tab marks
python3 test/opencode_mark_test.py  # tab marks in the real OpenCode
python3 test/hermes_mark_test.py    # tab marks in the real Hermes Agent
test/install_test.sh                # installer, in a throwaway home
test/warp_test.sh warm              # with the real Warp
test/opener_test.sh konsole         # or kitty, wezterm
test/window_test.sh                 # WezTerm windows
```

## License
GPL-3.0-or-later. See [LICENSE](LICENSE).
