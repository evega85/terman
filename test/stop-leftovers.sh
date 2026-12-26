#!/bin/bash
# After a hidden-desktop test: stop the helpers that were started with its private runtime folder, then remove the folder.
R="${1:?folder}"; [[ "$R" == /tmp/tmp.* && -d "$R" ]] || { echo "stop-leftovers: not a test folder: $R" >&2; exit 1; }
for sig in TERM KILL; do
  for p in $(pgrep -u "$USER" .); do grep -qzxF "XDG_RUNTIME_DIR=$R" /proc/$p/environ 2>/dev/null && [ "$p" != $$ ] && [ "$p" != $PPID ] && kill -$sig "$p" 2>/dev/null; done; sleep 0.5
done
rm -rf --one-file-system "$R"
