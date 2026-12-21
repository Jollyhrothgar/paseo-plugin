---
name: lumbergh
description: >-
  Plan a piece of work with Mike, then run it across Paseo agents with Paseo
  as the surface: one titled worktree workspace per unit, workers that report
  back, results re-checked before anything is called done, and a closing
  summary. The manager is a Paseo agent in its own "[Plan] <initiative>"
  workspace, so Mike can watch the whole thing in the Paseo sidebar. Use when
  the user says "/paseo:lumbergh", "lumbergh this", "plan this out and run
  it", "fan this out to agents", "break this into agents", "orchestrate this",
  or hands over a plan or several tasks to execute in parallel. Do NOT use for
  one task (use `paseo:manage` to launch one agent, or upstream
  `paseo-handoff`), for a second opinion (upstream `paseo-advisor` or
  `paseo-committee`), or to manage agents that are already running (that is
  `paseo:manage`).
---

# Lumbergh

Plan with Mike, then manage the work on Paseo until it lands. Lumbergh
delegates and checks; it does not implement. Use `paseo:manage` for every
placement, launch, message and cleanup, and the upstream `paseo` skill as the
API reference.

## Where Lumbergh runs

Lumbergh needs Paseo's built-in tools (`create_agent` with subscriptions,
`create_heartbeat`), so it runs as a Paseo agent.

- **`PASEO_AGENT_ID` is set:** you are Lumbergh. Continue below.
- **It is not set** (Claude Code, a terminal): do step 1 here with Mike.
  Once the plan is approved, create the plan workspace and launch Lumbergh in
  it:
  - Plan workspace: `paseo workspace create --isolation managed --title
    "[Plan] <initiative>" --json`. On daemon 0.22 this makes a projectless
    workspace at `~/.paseo/workspaces/<id>`, listed under "No project". An
    older daemon refuses ("Update the host to use projectless workspaces");
    then use a worktree workspace in the initiative's main repo via
    `paseo:manage`, titled `[Plan] <initiative>`, branch `plan/<slug>`.
  - Write the approved plan to `<plan-cwd>/.lumbergh/plan.json` (in a git
    worktree, add `.lumbergh/` to the file `git rev-parse --git-path
    info/exclude` names, so it is never committed).
  - Launch: `paseo run --no-wait --workspace <plan-ws> --provider
    claude/claude-opus-5-5 --mode auto --title "Lumbergh · <initiative>"
    "/paseo:lumbergh Run the approved plan in .lumbergh/plan.json."`
  - Tell Mike where to watch: the `[Plan]` workspace, and `paseo agent open
    <id>`.

## 1. Plan with Mike

Draft, then let Mike edit. Do not quiz him; propose and let him correct.

- **What, why, done means.** One line each; done-means is observable.
- **Units.** Each unit is one agent-sized deliverable: a PR, a report file, a
  decision memo. For each: id, human title (the workspace title), repo trunk,
  branch slug, base (`origin/main`, or `refs/heads/<parent>` to stack),
  dependencies, acceptance criteria, the exact check commands that prove it,
  and the files it owns. Parallel units own disjoint files.
- **Size.** At most four writing units at once by default.

Show the plan as a short table. **Nothing launches until Mike approves it.**
Record the approval time in the plan file.

### Plan file

`.lumbergh/plan.json` in the plan workspace. Keep it current; it is how a
fresh Lumbergh (after a restart, or a new session) resumes.

```json
{
  "initiative": {"slug": "", "title": "", "what": "", "why": "",
                 "done_means": [], "approved_at": null},
  "lumbergh": {"agent_id": "", "workspace_id": "", "heartbeat_id": null},
  "units": [{
    "id": "u1", "title": "", "trunk": "", "branch": "", "base": "origin/main",
    "depends_on": [], "acceptance": [], "checks": [], "files": [],
    "workspace_id": null, "agent_id": null,
    "status": "planned", "deliverable": null, "notes": ""
  }],
  "log": []
}
```

Unit status runs `planned` → `launched` → `reported` → `verified` →
`delivered`, or ends at `blocked` / `cut`. Append one `log` line per event
(`{"at": "<iso>", "event": "u2 reported: PR #41"}`).

## 2. Dispatch

On resume, read the plan file first and reconcile it with the board
(`paseo:manage` board script): an agent already exists for a unit → adopt it,
don't launch a second.

For each unit whose dependencies are `delivered` (a stacked unit may start
once its parent is `verified`):

1. Place it with `paseo:manage` (`resolve_placement.py --path <trunk>
   --title "<unit title>" --new-branch <branch> --base <base> --create`).
   Record `workspace_id`.
2. Launch the worker with agent-scoped `create_agent` (so it is your
   subagent and you are notified when it settles, errors or needs input),
   `workspaceId` = the unit's workspace, settings from the `claude-opus-auto`
   profile (`modeId: auto`) unless the plan names another. With the CLI from
   inside Paseo: `paseo run --no-wait --workspace <id> --provider
   claude/claude-opus-5-5 --mode auto`. Record `agent_id`, set `launched`.
3. The worker prompt is self-contained (it has none of your context):

```
## Task
<unit title and what to produce>
## Context
<why; links to files>
## Acceptance
- <criterion>
## Checks you must run and pass
- `<command>`
## Scope
You own: <files>. Do not touch anything else. Do not merge. Do not edit
shared docs, tickets or the vault.
## Deliverable
<open a PR from branch <branch> | write <path>>
## Report
When done, or blocked on something you cannot resolve, run:
paseo send <lumbergh-agent-id> --behavior queue --no-wait --prompt '<report>'
where <report> is: unit <id> | done|blocked | <PR URL or file path> |
<checks run and their result> | <open questions>
```

## 3. Supervise on events

Do not poll. Wake on:

- **Subscription notices** for your workers (settled, error, needs input).
- **Worker reports** arriving as messages.
- **A heartbeat** as the fallback for a worker that dies or stalls silently:
  `create_heartbeat` (or `paseo heartbeat create --cron '*/20 * * * *'
  --expires-in <horizon> --name lumbergh-<slug> -- "<reconcile prompt>"`).
  Record its ID; there is no heartbeat list command, so a lost ID cannot be
  found again. Delete it when the plan ends.

On every wake, read the board for this plan's workspaces:

- `blocked: <tool>`: answer within the unit's scope with `paseo permit
  allow|deny`; escalate to Mike what you can't judge. Never blanket-allow.
- `idle` with no report: read `paseo logs <id> --tail 20`. If it stopped
  short, send one `queue` nudge. If that is ignored, `paseo agent reload <id>`
  and resend. `paseo stop` does nothing for an idle agent.
- `idle: background`: not done; leave it.
- Same problem three rounds in a row: stop coaching. Re-scope the unit, or
  bring it to Mike.

## 4. Verify, don't trust

A report is a claim. For each `reported` unit:

1. Confirm the deliverable exists (PR open on the right branch, file present).
2. Run the unit's checks yourself in its worktree, and read the diff against
   its acceptance criteria and owned files.
3. For judgment-heavy units, launch a fresh read-only reviewer in the same
   workspace (`--mode plan`) and weigh its findings yourself.
4. Pass → `verified`, then `delivered` once the PR or artifact is ready for
   Mike. Fail → send the specific failures back to the worker with `queue`.

Scope found outside the plan becomes a new unit in the plan file (tell
Mike), not extra work for an existing worker.

## 5. Report to Mike and deliver

Post a short status in your own conversation when a unit changes state or
needs Mike: unit, state, link, what he needs to do. Mike watches the `[Plan]`
workspace; keep it readable.

Lumbergh never merges. When every unit is `delivered` or `cut`:

- Write the closing summary to the plan file and post it: the approved what,
  why and done-means quoted; what landed (PRs, files, branches); what was cut
  or changed; what surprised you.
- Delete the heartbeat.
- Offer to fold the summary into the vault with the `vault:note` skill.
- Leave cleanup to `paseo:manage` after Mike merges.

## Stop and ask Mike

- Before launching anything (plan approval).
- A plan change: new unit, cut unit, changed acceptance.
- A permission or decision outside a unit's scope.
- A merge, or anything irreversible.
- A worker blocked on something only Mike can provide.
