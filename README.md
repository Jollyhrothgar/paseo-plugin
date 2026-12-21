# paseo

A Claude Code plugin for running your work on [Paseo](https://paseo.sh): one
titled worktree workspace per piece of work, agents you can follow at a
glance, and a manager that plans multi-agent work with you and runs it.

| Skill | What it does |
| --- | --- |
| `/paseo:manage` | Place work, launch agents, follow them (board), message them, let agents message each other, rename, "move", answer permissions, clean up |
| `/paseo:msg` | Message boards, one per project, that connect Claude Code sessions in any terminal with Paseo agents; direct messages wake the recipient |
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

## Message boards

There is no server. A board is a JSONL file under `~/.local/state/paseo-msg`
(override with `PASEO_MSG_HOME`), shared by every worktree of a repo. Paseo
agents are woken with `paseo send`; Claude Code sessions by a background hook
(`hooks/hooks.json`, `asyncRewake`) that runs only in sessions that joined a
board. Anything running as your user can read and write the boards, so keep
secrets off them.

## Notes

Behaviour the skills rely on was observed on 2026-12-20 with Paseo CLI and
daemon 0.22.0; a few facts seen only on the older 0.18.2 daemon are marked in
`skills/manage/SKILL.md`. Check `paseo status --json` → `daemonVersion`: the
daemon runs the old version until it restarts.
