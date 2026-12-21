#!/bin/sh
# Runs msg.py only for sessions that joined a message board. Every other
# session stops here, so the plugin costs them one short shell process.
# $1: listen | SessionStart | UserPromptSubmit
members="${PASEO_MSG_HOME:-$HOME/.local/state/paseo-msg}/members"
[ -d "$members" ] || exit 0
if [ -n "$PASEO_AGENT_ID" ]; then
  id="agent-$PASEO_AGENT_ID"
else
  id="claude-$(sed -n 's/.*"session_id" *: *"\([^"]*\)".*/\1/p' | head -1)"
fi
[ -f "$members/$id.json" ] || exit 0
exec python3 "$(dirname "$0")/../skills/msg/scripts/msg.py" hook "$1" "$id"
