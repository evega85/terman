# TerMan: notes for working on it
Public-bound project: no names, clients, private paths or real chat titles in code, docs, pictures or commits.
- `core.py`: everything without a window. `terman.py`: the window. `autoclose.py`: run every minute by a timer.
- `quota.py`: what is left of each plan; never read a sign-in or token for it. `mirror.py` + `mirror.html`: the phone page, its own service, off until
  turned on. It types in terminals, so every new address in it needs the pairing check, and the page shows text only with `textContent`.
- Tests: see README. They can all run at the same time (`test/run.sh` with a different folder each). Never test on the live desktop or the default tmux.
- `test/pictures.py` makes the README's pictures (`TERMAN_TEST=$PWD/test/pictures.py test/run.sh <folder>`).
- Window tests start themselves again inside `test/hidden-test`: private runtime folder, throwaway home, memory and time limit, everything stopped at the end. Do not start `kwin_wayland` by hand: with the real runtime folder, KDE helpers crash and can unmount the document portal.
- Add a terminal program: an entry in `OPENERS`, its process name in `HOSTS` and `tab_shells`, a branch in `goto`.
- `wezterm cli` outside a WezTerm window starts a stray server: always pass `--no-auto-start`.
- Idle or working comes from Claude's own session file; for agy only from the tmux option `@mark`. Unknown is never closed.
- Photos: `/photo` keeps them in the state folder under our own names; `/type` pastes each path by itself, waits until the agent shows it as attached, then the text.
- `android/`: the phone app, plain Java and SDK tools. `Link.java` = finding the computer and accepting only its certificate (keep it that strict), `Watch.java` =
  notifications through `/news`, `MainActivity.java` = the page, sharing, photo picker. The page's `shared()` and `goPane()` are called by the app.
  Test builds use another port (`TERMAN_PORT`), so they never meet the real mirror. targetSdk stays 36: 37 needs a new local-network permission.
- `talk.py`: a Claude chat as messages, from `~/.claude/projects/*/<id>.jsonl`, read only. Leave out what is not understood. `card()` reads a question off the screen: the
  phone must get all of it (with the command), a choice is sent only while that same question is up, and a message is refused then, because Enter would answer it.
