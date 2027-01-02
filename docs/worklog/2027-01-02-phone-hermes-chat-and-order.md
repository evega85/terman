# Phone: Hermes chats as messages, and your own order (2027-01-02)

The owner: "the terman apk has two wrong things. it cant go chat mode for hermes convos yet. and you cant rearrange the terminals"

- Chat view for Hermes (`talk.Hermes`): read-only from the profile's `state.db`; which chat comes from `terminal-sessions` (`core.hermes_note`).
- Its questions are read from the box on the screen (`talk.panel`): approvals, choices, tick boxes, typed answers. A typed answer needs the tag of the question it was written for.
- Stop goes through `/stop`: Hermes stops on Ctrl+C, not Esc, and closes on Ctrl+C when idle. So only when a turn runs, once per 4 s, and never with text in its box.
- `core.unsent`: the hint Hermes shows while it works no longer counts as typed text.
- Order: drag the grip, `/order`, kept in `order.json` on the computer. New ones first. The window on the computer keeps its own order.
- Suggested next message above the box. The owner: "long press to paste it so I can edit single tap to send". Read from the grey text (`core.suggestion`); samples of a new chat are left out.
  Hermes cuts it to the line, so `/whole` takes it with Tab, reads it and empties the box with Ctrl+U. Not seen yet with a real Claude suggestion, only a stand-in.
- The owner: "Pressing the suggested text auto send and holding send selects the word send". So the suggestion only ever goes in the box; Send with an empty box sends it as it is, holding Send puts it in the box.
  The page handles those touches itself, so Android makes no selection of them. Checked in the real app on an emulator: `android/hint_test.py`.
- The app keeps its page while it is in memory, so the owner saw no change after an update. `/chats` now names the page's edition and the page loads itself again when that changes, never while something is typed.
- The owner: "I see the message after I send the other one, no way to edit or stop a qued message". Hermes takes a message sent mid-turn in at once, can cut its turn short for it, and shows it only later.
  Now `mirror.Later` holds it (`later.json`, survives a restart) and types it in when the turn is done; `/later` takes it back or sends it now. Commands (`/`, `!`) and the terminal view still go in at once.
- Plan figures: 5 hours and week for each agent; the mirror looks them up itself, before only the open TerMan window did and they were a day old.
- Signs for Claude, Hermes, Antigravity and plain terminals, own drawings, in the manner of Warp's tabs. Also in the window on the computer (`terman.SIGNS`, the same drawings as in `mirror.html`).
- "on both put it under a $ or i so you summon it, not always visible": the plan figures are behind a $ button, on the phone and in the window; it turns amber or red when one runs low.
- Page and server only; the Android app shows the same page and was not rebuilt.
- Checked: new `test/hermes_talk_test.py` (real Hermes 1.1.2, made-up model), mirror and talk with their pages, window, auto-close, Hermes marks.
- Open: not tried on the owner's own phone yet.
