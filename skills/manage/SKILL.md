---
name: manage
description: >-
  Manage Mike's Paseo workspace: place new work in its own titled worktree
  workspace, launch agents into it, follow what every agent is doing, message
  agents and let agents message each other, rename, "move" an agent, answer
  permission prompts, and clean up finished workspaces. Use when the user says
  "/paseo:manage", "launch an agent for X", "put this in its own workspace",
  "what are my agents doing", "show me the board", "check on <agent>", "tell
  <agent> to…", "rename that workspace", "move this agent to…", "who's
  blocked", "clean up paseo", or when any skill is about to start a Paseo
  agent. Do NOT use to plan and run a multi-agent initiative (that is
  `paseo:lumbergh`), or for Paseo setup and troubleshooting (that is the
  upstream `paseo-help` skill).
---

# Manage Paseo

Mike's Paseo layout: **one piece of work = one workspace**, a Paseo-owned
worktree under `~/.paseo/worktrees/<hash>/<slug>`, titled for a human ("Speed
up resume workflow runtime", "[Feat] Email Only Auth", "[Research] Split
ETL"), filed under the repo's project. Projects are rooted at trunk checkouts
(`~/workspace/resume/main`); agents never live on a trunk.

Reference for the full Paseo surface is the upstream **`paseo`** skill
(installed from `getpaseo/paseo`). This skill adds Mike's conventions and the
behaviour observed on his machine. Inside a Paseo agent, prefer the built-in
Paseo tools the upstream skill describes (`create_agent`, `send_agent_prompt`,
subscriptions); from Claude Code or a terminal, use the CLI below.

Check versions first: `paseo --version` (CLI) and `paseo status --json` →
`daemonVersion`. The daemon only picks up an app update when it restarts (see
"Recover after a daemon restart"). Behaviour below was observed on 2026-12-20
with CLI and daemon 0.22.0 unless marked *(0.18.2)*, which means it was seen
only on the older daemon.

## Follow: the board

```bash
python3 <skill-dir>/scripts/board.py [--project '<name>'] [--prs] [--all] [--json]
```

One line per live agent, grouped by project and workspace, with a status
class Paseo's own `status` hides:

| Class | Meaning | Do |
| --- | --- | --- |
| `blocked: <tool>` | A permission request is pending. Paseo shows these as `running`, and `paseo wait` returns at once with `status: permission` | Answer it (below) |
| `working` | Running, nothing pending | Leave it |
| `idle: background` | Turn ended but its own background job still runs (`backgroundWork.count > 0`) | Not done; check later |
| `idle` | Done, or waiting for a person | Read `paseo logs <id> --tail 20` and the deliverable |
| `closed` | Session not loaded (after a daemon restart, or finished long ago) | A message resumes it with its conversation |
| `!! Always Ask` | Agent is in mode `default` | `paseo agent mode <id> auto` |

`<< needs you` on a workspace line is Paseo's own `attention` state. Never
call a unit done from its status. Check the deliverable: the PR, the
report file, the diff.

## Place and launch

New unit of work, from the repo's trunk:

```bash
python3 <skill-dir>/scripts/resolve_placement.py --path <repo-trunk> \
  --title "<Human title>" --new-branch <kebab-slug> --base origin/main --create
paseo run --no-wait --workspace <workspaceId> \
  --provider claude/claude-opus-5-5 --mode auto \
  --title "<readable agent title>" --label unit=<slug> "<prompt>"
```

- The resolver finds the trunk's project (by git repo, no config file), never
  creates a project, and never reuses a local workspace sitting on a trunk
  for new work. Exit `3` means ask Mike; exit `2` means stop and report.
- Without `--new-branch` the branch and folder are a random animal name;
  without `--base` Paseo cuts from local `main` *(0.18.2)*. `--base main`
  meant local main on 0.18.2 and `origin/main` on 0.22, so always write the
  ref out: `origin/main`, or `refs/heads/<parent>` for a stack.
- **Always pass `--mode auto`.** Without it a Claude agent starts in Always
  Ask and stalls on its first tool call. The `claude-opus-auto` profile
  (Settings → Host → Agent profiles) carries the same settings for the app
  and for `list_profiles`; `paseo run` has no profile flag.
- `--workspace <id>` is the only placement that sticks. A bare
  `paseo run --cwd` from your terminal mints a new local workspace; from
  inside an agent it lands in the caller's workspace.
- Follow-up agent on the same unit: pass the unit's worktree path to the
  resolver (it reuses that workspace), or reuse the `workspaceId`.

Title conventions: a plain sentence for a task, `[Feat]`, `[Research]`,
`[Plan]`, `[Handoff]` prefixes where they help. Report placement in one line:
project, workspace title and ID, path, branch, whether it was created.

## Message

**Mike → an agent.** Show Mike the exact message and target and get his yes
before sending. Then:

```bash
paseo send <agent-id> --behavior queue --prompt-file <file> --no-wait
```

From a person, `paseo send` defaults to `--behavior interrupt`, which throws
away the agent's running turn. Use `queue` (after the turn) or `steer` (read
at its next step; lost if the turn stops). Inside Paseo, `send_agent_prompt`
defaults to `steer`.

**Agent → agent.** An agent runs the same command; from inside an agent the
default is `steer`. Observed *(0.18.2)*: a worker's
`paseo send <manager-id> --behavior queue --no-wait --prompt '…'` woke an idle
manager, whose log shows `[Message received] <worker title>`. To set up a
reporting line, put the receiver's agent ID in the sender's prompt with the
exact report format you want back.

**Terminal sessions, and notes for a whole project.** `paseo send` reaches
only Paseo agents, by ID. To find an agent by name, reach a Claude Code or `agy`
session in a terminal, or leave a note every agent on a project will see, use
`paseo:msg`.

**Parent and child.** An agent that runs `paseo run` (or `create_agent`)
gets a native child: `ParentAgentId` is the caller, the child lands in the
caller's workspace unless `--workspace` says otherwise, and with
`create_agent` the parent is notified when the child settles, errors or needs
input. `paseo agent detach <id>` makes a child independent.

## Rename, show, move

- Rename a workspace: `paseo workspace rename <workspace-id> "<title>"`
  (`--reset` reverts to the branch name). A project:
  `paseo project rename <project-id> "<name>"`. An agent:
  `paseo agent update <id> --name "<name>"`.
- Show an agent to Mike: `paseo agent open <agent-id>` opens it in Paseo
  Desktop.
- **Move** an agent to another workspace: not possible. `paseo import`
  refuses a provider session into a different folder *(0.18.2)*. Instead:
  write a briefing in the upstream `paseo-handoff` format from
  `paseo logs <id>` (task, state, what was tried, decisions, acceptance),
  launch a fresh agent with it in the target workspace, confirm it started,
  then archive the original with `paseo archive <id>`.
  Re-importing into the *same* folder does keep the conversation.

## Permissions

```bash
paseo permit ls
paseo permit allow <agent-id> <request-id>
paseo permit deny <agent-id> <request-id> --message "<reason>"
paseo agent mode <agent-id> auto        # --list shows plan, default, acceptEdits, auto, bypassPermissions
```

Switching mode does not answer a request that is already pending. Allow only
what the agent's task needs; anything touching credentials, other repos,
global config or destructive commands goes to Mike.

## Clean up

Report first; act only when Mike says to apply.

1. Run the board with `--prs --all`.
2. Archive candidates: a worktree workspace whose PR is `MERGED`, or that has
   had no live agent for over an hour and no PR. Keep: anything with a
   `working`, `blocked` or `idle: background` agent, an `OPEN` PR, a trunk
   workspace, and the workspace you are running in. A `CLOSED` unmerged PR
   goes to Mike.
3. Before archiving a worktree workspace, in its folder:
   `git status --porcelain` must be empty and `git rev-list --count @{u}..HEAD`
   must be `0` (or the PR merged). **Archiving deletes the worktree
   directory**; only the local branch survives. Daemon 0.22 refuses when files
   are uncommitted (`WORKSPACE_ARCHIVE_BLOCKED`, lists them, changes nothing)
   but does not warn about unpushed commits. Daemon 0.18.2 deleted dirty trees
   with no warning. Never pass `--force` without Mike's word.
4. Apply: `paseo workspace archive <workspace-id>` (takes its agents with it),
   then `paseo archive <agent-id>` for stray closed agents.
5. Re-run the board; the survivors should be exactly the keeps.

Leftover local branches of merged PRs: delete with
`git -C <trunk> branch -D <branch>` only when the tip equals the PR's
`headRefOid`, and only on Mike's word.

## Recover after a daemon restart

`paseo daemon restart` keeps the supervisor and replaces the worker. Observed
going from 0.18.2 to 0.22.0: every agent with a live process came back
`closed` (not archived), their workspaces turned `attention`, and background
jobs those agents had started were killed. Conversations survive.

1. Before restarting, save the board (`board.py --json`) and note every
   `working`, `blocked` and `idle: background` agent, with the command of any
   background job (`paseo logs <id> --filter tools --tail 10`).
2. After, run the board. For each agent that was mid-task, check its
   deliverable and `paseo logs <id> --tail 3`: an agent that had already
   written its final report needs nothing.
3. Resume an interrupted one with a queued message saying what was killed and
   what to re-run: `paseo send <id> --behavior queue --prompt-file <f>
   --no-wait`. A closed agent starts a new turn with its old conversation.
   Confirm on the board that it shows `idle: background` or `working` again.

## Stop and ask

- The resolver exits `3`, or a project would have to be created.
- A message to an agent that Mike hasn't seen.
- A permission you can't judge from the agent's task.
- Any archive with uncommitted or unpushed work.
- Restarting the daemon: it closes running agents and kills their
  background jobs. Mike decides when; then recover as above.
