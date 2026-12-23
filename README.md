# paseo

A Claude Code plugin for running your work on [Paseo](https://paseo.sh): one
titled worktree workspace per piece of work, agents you can follow at a
glance, and a manager that plans multi-agent work with you and runs it.

| Skill | What it does |
| --- | --- |
| `/paseo:manage` | Place work, launch agents, follow them (board), message them, let agents message each other, rename, "move", answer permissions, clean up |
| `/paseo:msg` | Find agents by readable names, name them, and message them: Claude Code in a terminal or the desktop app, Antigravity in a terminal, and Paseo agents, over one message board per project |
| `/paseo:lumbergh` | Plan an initiative with you, run each unit in its own workspace, re-check every result, report, never merge |

It builds on Paseo's own skills (`paseo`, `paseo-handoff`, `paseo-advisor`,
`paseo-committee`; Apache-2.0, from
[getpaseo/paseo](https://github.com/getpaseo/paseo)) and uses the upstream
`paseo` skill as its API reference. Install those too.

## Requirements

- Paseo with the `paseo` CLI on `PATH` and the daemon running
- `python3`
- `gh` (optional, for PR state on the board)
- Upstream Paseo skills: `npx skills add getpaseo/paseo`, or Paseo
  Settings → Host → Tools & prompts → Paseo skills

## Install

```bash
claude plugin marketplace add Jollyhrothgar/paseo-plugin
claude plugin install paseo@paseo-plugin
```

To try a working copy without installing: `claude --plugin-dir .`

## Tests

```bash
python3 skills/manage/scripts/tests/test_board.py
```

```bash
python3 skills/msg/scripts/tests/test_msg.py
```

```bash
cd app/agent-chat && npm install && npm run typecheck && npm test
```

## Message boards

There is no server. A board is a JSONL file under `~/.local/state/paseo-msg`
(override with `PASEO_MSG_HOME`), shared by every worktree of a repo and shown
under the project's name in Paseo. `--project <name>` works on another
project's board from anywhere, such as a Claude desktop session. Anything
running as your user can read and write the boards, so keep secrets off them.

A `SessionStart` hook names each new Claude Code session, lists it on its
project's board, and keeps one background process that waits for direct
messages and wakes the session. `claude -p` and SDK runs are left out. Set
`PASEO_MSG_AUTO=0` to turn this off and use `join` by hand.

### Group chat

To talk to several agents at once, run this in the project's folder. Each line
you type goes to all of them, and their replies appear as they arrive:

```bash
python3 <checkout>/skills/msg/scripts/msg.py chat ann,bob
```

### Agent chat in the Paseo app

The same chat as a panel inside Paseo, without a terminal. It is a Paseo app
plugin in `app/agent-chat`, and needs Paseo 0.22.3 or newer with plugins
enabled (Settings → Plugins). Keep a checkout of this repo and install it from
there:

```bash
paseo plugin install <checkout>/app/agent-chat
```

Paseo then asks you to allow the plugin; its code runs unsandboxed, like any
Paseo plugin. Open **Agent chat** at the top of the sidebar. Pick agents on the
left, or start a message with `@name` or `@all`. The badge counts replies to
you that you have not read.

It reads and writes the boards only through `msg.py`: the one in the checkout,
else the one in the installed Claude Code plugin. After `git pull`, run `paseo
plugin reload agent-chat`. To remove it: `paseo plugin remove agent-chat`.

### Antigravity

`agy` agents inside Paseo need nothing. For `agy` in a terminal, install the
plugin there too, from a checkout:

```bash
agy plugin install .
```

## Notes

Behaviour the skills rely on was observed on 2026-12-20 with Paseo CLI and
daemon 0.22.0; a few facts seen only on the older 0.18.2 daemon are marked in
`skills/manage/SKILL.md`. Check `paseo status --json` → `daemonVersion`: the
daemon runs the old version until it restarts.
