# Source this from ~/.bashrc (`install.sh shell` does it): `claude`, `agy` and `hermes` typed in a terminal then start inside tmux,
# so TerMan can hide and show them and they survive a closed tab. Scripted runs (-p) and commands like `claude mcp` go straight through.
# Skip it once with `command claude`, `command agy` or `command hermes`.
_terman_ccs="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/bin/ccs"

_terman_start() { # agent, session name, arguments
  local agent=$1 n=$2 base=$2 i=1; shift 2
  while tmux has-session -t "=$n" 2>/dev/null; do i=$((i+1)); n="$base-$i"; done
  if [ "$agent" != claude ]; then "$_terman_ccs" "--$agent" "$n" "$@"; else "$_terman_ccs" "$n" "$@"; fi
}

_terman_direct() { # is this a scripted run?
  local a
  { [ -t 0 ] && [ -t 1 ] && [ -z "${TMUX:-}" ] && [ -x "$_terman_ccs" ]; } || return 0
  for a in "$@"; do
    case "$a" in -p|-p=*|-print|-print=*|--print|--print=*|-prompt|--prompt|--prompt=*|--hub|-h|-help|--help|-v|-version|--version) return 0;; esac
  done
  return 1
}

claude() {
  case "${1:-}" in mcp|config|update|doctor|install|plugin|plugins|setup-token|migrate-installer|agents|auth) command claude "$@"; return;; esac
  if _terman_direct "$@"; then command claude "$@"; return; fi
  local n; n="$(basename "$PWD")"; _terman_start claude "${n//[.: ]/_}" "$@"
}

agy() {
  case "${1:-}" in acp|agent|agents|agentview|changelog|conversations|help|install|login|logout|mcp|mic-serve|models|plugin|plugins|remote-control|server|update|usage) command agy "$@"; return;; esac
  if _terman_direct "$@"; then command agy "$@"; return; fi
  local n; n="$(basename "$PWD")"; _terman_start agy "${n//[.: ]/_}-agy" "$@"
}

hermes() { # only a chat goes in tmux; commands like `hermes model`, one-off questions and another profile (-p) go straight through
  local a
  case "${1:-chat}" in chat|-*) ;; *) command hermes "$@"; return;; esac
  for a in "$@"; do case "$a" in -z|-q|-Q|-V|--query|--query=*|--quiet|--oneshot|--oneshot=*|--profile|--profile=*) command hermes "$@"; return;; esac; done
  if _terman_direct "$@"; then command hermes "$@"; return; fi
  local n; n="$(basename "$PWD")"; _terman_start hermes "${n//[.: ]/_}-hermes" "$@"
}
