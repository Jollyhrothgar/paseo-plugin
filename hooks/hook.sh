#!/bin/sh
# Claude Code hooks for the message boards (skills/msg).
# $1: SessionStart | UserPromptSubmit | SessionEnd | listen
# Only SessionStart may add a session to a board. For the rest, a session that
# is not on one stops at the file check below.
input=$(cat)
members="${PASEO_MSG_HOME:-$HOME/.local/state/paseo-msg}/members"
if [ -n "$PASEO_AGENT_ID" ]; then
  id="agent-$PASEO_AGENT_ID"     # Paseo already names and lists these
else
  sid=$(printf '%s' "$input" | tr '\n' ' ' | sed -n 's/.*"session_id" *: *"\([^"]*\)".*/\1/p')
  [ -n "$sid" ] || exit 0
  id="claude-$sid"
fi
case "$id$input" in
  claude-*'"SessionStart"'*) ;;
  *) [ -f "$members/$id.json" ] || exit 0 ;;
esac
command -v python3 >/dev/null || exit 0
root=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp) && printf '%s' "$input" > "$tmp" && exec 3< "$tmp" && rm -f "$tmp"
exec python3 "$root/skills/msg/scripts/msg.py" hook "$1" "$id" <&3
