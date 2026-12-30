#!/usr/bin/env bash
# Status mark in the tab name, so you can see from the side bar when an agent is done.
# Warp's own badge is about 8 pixels and has no size setting; the tab name is full size.
#   ⏳ working   🔴 needs you   🔵 its turn is over, background work still runs   ✅ done
# Run by hooks, with the event's JSON on stdin (installed by agent-mark-setup.py):
#   agent-mark.sh claude <event>   sets the tmux option @mark; tmux.conf shows it in the title
#   agent-mark.sh agy <event>      sets the title and sends Warp's badge message; in tmux (ccs --agy) @mark holds the mark
#   agent-mark.sh opencode|hermes <mark> <turn start>   only the sound; opencode/tui.ts and hermes/__init__.py set the title
# Always exits 0: a broken dot must never stop an agent.
in=$(cat)
get() { jq -r "$1" <<<"$in" 2>/dev/null; }

# Sound when an agent is done or needs you (on/off: Alerts in TerMan). Not after a quick turn: you are still there.
ding() { # mark, when the turn started
  [ $(($(date +%s) - ${2:-0})) -ge "${AGENT_MARK_QUIET:-15}" ] || return 0
  case "$1" in ✅) f=completion-success ;; 🔴) f=message-attention ;; *) return 0 ;; esac
  [ "$(jq -r .alert_sound "${TERMAN_STATE:-$HOME/.local/state/terman}/settings.json" 2>/dev/null)" = false ] && return 0
  setsid -f ${AGENT_MARK_PLAY:-pw-play} "/usr/share/sounds/ocean/stereo/$f.oga" >/dev/null 2>&1 </dev/null
}

[ "$1" = opencode ] || [ "$1" = hermes ] && { ding "$2" "$3"; exit 0; }

if [ "$1" = claude ]; then
  [ -n "${TMUX_PANE:-}" ] || exit 0
  opt() { tmux show-options -pqv -t "$TMUX_PANE" "$1" 2>/dev/null; }
  now() { opt @mark; }
  mark() {
    local was; was=$(now)
    tmux set-option -p -t "$TMUX_PANE" @mark "$1" 2>/dev/null
    [ "$was" = "$1" ] || ding "$1" "$(opt @mark_since)"
  }
  case "$2" in
    UserPromptSubmit) tmux set-option -p -t "$TMUX_PANE" @mark_since "$(date +%s)" 2>/dev/null; mark ⏳ ;;
    PreToolUse|PermissionRequest|Notification|StopFailure)
      # Remember who asked (empty = the chat itself), a notification does not say
      [ "$2" = Notification ] || tmux set-option -p -t "$TMUX_PANE" @mark_by "$(get '.agent_id // ""')" 2>/dev/null
      mark 🔴 ;;
    # Back to work. Not when a helper finishes something while the chat still waits for you
    PostToolUse) case "$(now)" in
        🔴) [ "$(get '.agent_id // ""')" = "$(opt @mark_by)" ] && mark ⏳ ;;
        '') mark ⏳ ;;   # the mark got lost mid-turn
      esac ;;
    Stop) if [ "$(get '.background_tasks // [] | length')" -gt 0 ] 2>/dev/null; then mark 🔵; else mark ✅; fi ;;
    # Stopped with Esc: no Stop event comes. You did that yourself, so no sound
    Idle) [ "$(now)" = ⏳ ] && tmux set-option -p -t "$TMUX_PANE" @mark ✅ 2>/dev/null ;;
    # A long chat being summarized also counts as a start, in the middle of the work
    SessionStart|SessionEnd) [ "$(get .source)" = compact ] || tmux set-option -pu -t "$TMUX_PANE" @mark 2>/dev/null ;;
  esac
  exit 0
fi

# agy waits for a JSON answer
echo '{}'
# Not when Claude runs agy as a helper, not for agy's own sub-agents. In tmux only the agy that the session was made for,
# so one started by another agent or script in there cannot change that chat's mark
[ -z "${CLAUDECODE:-}" ] || exit 0
if [ -n "${TMUX:-}" ]; then
  main=$(tmux display-message -p -t "${TMUX_PANE:-none}" '#{pane_pid}' 2>/dev/null) p=$PPID
  while [ "${p:-0}" -gt 1 ] && [ "$(cat "/proc/$p/comm" 2>/dev/null)" != agy ]; do p=$(ps -o ppid= -p "$p" | tr -d ' '); done
  [ -n "$main" ] && [ "$p" = "$main" ] || exit 0
fi
[ "$(get '(.rootConversationId // .conversationId) == .conversationId')" = true ] || exit 0
event="" extra='{}'
case "$2" in
  PreInvocation) [ "$(get '.invocationNum // 0')" = 0 ] || exit 0; dot=⏳ event=prompt_submit ;;
  Stop)
    if [ "$(get .terminationReason)" = ERROR ]; then dot=🔴 event=stop_failure
    elif [ "$(get .fullyIdle)" = false ]; then dot=🔵 event=stop extra='{"background_task_count":1}'
    else dot=✅ event=stop; fi ;;
  *) exit 0 ;;
esac
text=$(get '.lastUserInput // "" | gsub("[[:cntrl:]]+"; " ") | .[0:60]')
tab="$dot " open='' end='' esc='\033'
if [ -n "${TMUX:-}" ]; then      # @mark_at tells TerMan how long it has been idle
  tmux set-option -p -t "$TMUX_PANE" @mark "$dot" \; set-option -p -t "$TMUX_PANE" @mark_at "$(date +%s)" 2>/dev/null
  tab='' open='\033Ptmux;' end='\033\\' esc='\033\033'
fi
{
  printf '\033]2;%s%s\007' "$tab" "${text:-agy}"
  if [ -n "${WARP_CLI_AGENT_PROTOCOL_VERSION:-}" ]; then
    printf "$open$esc]777;notify;warp://cli-agent;%s\007$end" "$(jq -c --arg e "$event" --argjson x "$extra" \
      '{v:1, agent:"agy", event:$e, session_id:.conversationId, cwd, project:(.cwd // "" | split("/") | last), query:(.lastUserInput // "" | .[0:200])} + $x' <<<"$in")"
  fi
} 2>/dev/null > /dev/tty
since="${XDG_RUNTIME_DIR:-/tmp}/agent-mark-$(get '.conversationId // "" | gsub("[^A-Za-z0-9-]"; "")')"
if [ "$dot" = ⏳ ]; then date +%s > "$since"; else ding "$dot" "$(cat "$since" 2>/dev/null)"; fi 2>/dev/null
exit 0
