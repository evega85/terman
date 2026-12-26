# TerMan: notes for working on it
Public-bound project: no names, clients, private paths or real chat titles in code, docs, pictures or commits.
- `core.py`: everything without a window. `terman.py`: the window. `autoclose.py`: run every minute by a timer.
- Tests: see README. Independent suites can run at the same time, except two runs of `test/run.sh`, which share a tmux. Never test on the live desktop or the default tmux.
- `test/pictures.py` makes the README's pictures (`TERMAN_TEST=$PWD/test/pictures.py test/run.sh <folder>`).
- Hidden desktops need their own `XDG_RUNTIME_DIR`; with the real one, KDE helpers crash and can unmount the document portal.
- Add a terminal program: an entry in `OPENERS`, its process name in `HOSTS` and `tab_shells`, a branch in `goto`.
- `wezterm cli` outside a WezTerm window starts a stray server: always pass `--no-auto-start`.
- Idle or working comes from Claude's own session file; for agy only from the tmux option `@mark`. Unknown is never closed.
