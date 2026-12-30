# Hermes Agent in TerMan (2026-12-30)

- `hermes` typed in bash starts in tmux (`shell.sh`, `ccs --hermes`); TerMan lists, hides, shows and closes those chats.
- Tab marks come from a plugin (`marks/hermes`): Hermes runs chats in a background service, so it writes to the chat's terminal.
- Hermes loads plugins again, also mid-turn: chat state lives in `sys.modules`, or the needs-you mark sticks.
- Checked: `test/hermes_mark_test.py` 9 of 9 full runs; window, installer, mirror, talk, OpenCode, auto-close, quota and mark tests pass.
- Run tests with the system `python3` (not an agent's own, which has no PyQt6) and the normal `/tmp`.
- Open: not pushed. A running Hermes may need its background service restarted to load the newest plugin.
