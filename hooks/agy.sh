#!/bin/sh
# Antigravity (agy) hooks for the message boards (skills/msg).
# $1: PreInvocation | Stop. Always prints a JSON object, as agy requires.
input=$(cat | tr '\n' ' ')
quit() { echo '{}'; exit 0; }
# PreInvocation runs before every model call; only the first of a turn matters.
printf '%s' "$input" | grep -q '"invocationNum" *: *"\{0,1\}[1-9]' && quit
members="${PASEO_MSG_HOME:-$HOME/.local/state/paseo-msg}/members"
if [ -n "$PASEO_AGENT_ID" ]; then
  id="agent-$PASEO_AGENT_ID"
  [ -f "$members/$id.json" ] || quit
else
  cid=$(printf '%s' "$input" | sed -n 's/.*"conversationId" *: *"\([^"]*\)".*/\1/p')
  [ -n "$cid" ] || quit
  id="agy-$cid"
fi
command -v python3 >/dev/null || quit
root=$(cd "$(dirname "$0")/.." && pwd)
printf '%s' "$input" | python3 "$root/skills/msg/scripts/msg.py" hook --agy "$1" "$id" || quit
