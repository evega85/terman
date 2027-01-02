# Phone: swipe to sleep or close (2027-01-02)

The owner: "make swipe lef tto right suspend, right to left close"; "yes, aautoclose can still work based on desktop settings".

- Sleep ends the program like Close does, but marks it `asleep` in `closed.json`; the phone lists those under Sleeping (newest 30). Tap: `/wake` resumes it without a window (`core.new_hidden`, `CCS_HIDDEN` in `bin/ccs`).
- Unsent and waiting messages go to sleep with it and come back in the phone's box. Plain terminals only close.
- `/end` looks first (`mirror.doubts`) and asks when it works, waits for an answer, has a background job, a planned wake-up, an unsent message or Keep open. The 5 seconds of Undo run on the phone, before anything ends; leaving the app ends them at once.
- A Hermes turn runs in Hermes's own service, so it is stopped first. With no tmux running, the first woken chat starts it in a scope of its own, or a restart of the mirror would end it.
- Auto-close keeps its settings from the window; what it closes is asleep.
- Checked: auto-close, mirror, talk, window, the real Hermes (sleep mid-turn, wake, answer), and real swipes in the Android app on an emulator.
- Open: waking a real Claude or Antigravity chat from the phone was not tried; it uses the same resume as Reopen.
