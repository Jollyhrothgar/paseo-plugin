#!/usr/bin/env python3
"""One-call readout of the Paseo surface: every active workspace and its agents.

Each agent gets one status class, because Paseo's own `status` field hides the
two cases that matter most:

  blocked: <tool>      a permission request is pending. Paseo reports these as
                       `running`, and `paseo wait` returns at once.
  working              running, nothing pending
  idle: background     idle, but its own background job is still running
                       (`backgroundWork.count > 0` in `paseo ls -g --json`)
  idle                 finished its turn: done, or waiting for a person
  closed / error       as reported

An agent in mode `default` (Always Ask) is flagged: it will stall on its next
tool call.

Reads only. Sources:
  paseo workspace ls --json         workspaces (title, project, isolation, cwd)
  paseo ls -g --json                agents (status, backgroundWork, workspaceId)
  paseo inspect <id> --json         PendingPermissions and Mode, live agents only
  ~/.paseo/projects/workspaces.v2.json (or workspaces.json on older
                                    daemons) branch and base, when present
  gh pr list --head <branch>        PR state, only with --prs

Usage:
  board.py [--project <name>] [--prs] [--all] [--json]

  --all   also list closed agents (hidden by default; counted per workspace)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PASEO_HOME = Path(os.environ.get("PASEO_HOME", Path.home() / ".paseo"))
# Daemon 0.22 writes workspaces.v2.json; older daemons only workspaces.json.
WORKSPACES_JSON = next(
    (p for p in (PASEO_HOME / "projects" / "workspaces.v2.json",
                 PASEO_HOME / "projects" / "workspaces.json") if p.exists()),
    PASEO_HOME / "projects" / "workspaces.json",
)
LIVE = {"running", "idle", "error"}


def paseo_bin() -> str:
    found = shutil.which("paseo")
    if found:
        return found
    bundled = "/Applications/Paseo.app/Contents/Resources/bin/paseo"
    if Path(bundled).is_file():
        return bundled
    sys.exit("paseo CLI not found")


def run_json(cmd: list[str], cwd: str | None = None, timeout: int = 30):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=timeout, cwd=cwd)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        return None


def classify(agent: dict, detail: dict | None) -> str:
    """One status class per agent. `detail` is `paseo inspect --json` or None."""
    status = agent.get("status") or "unknown"
    pending = (detail or {}).get("PendingPermissions") or []
    if pending:
        tools = sorted({p.get("tool") or "?" for p in pending})
        return "blocked: " + ", ".join(tools)
    if status == "running":
        return "working"
    if status == "idle":
        bg = (agent.get("backgroundWork") or {}).get("count") or 0
        return "idle: background" if bg else "idle"
    return status


def stored_workspaces() -> dict[str, dict]:
    try:
        rows = json.loads(WORKSPACES_JSON.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return {r["workspaceId"]: r for r in rows if "workspaceId" in r}


def pr_state(cwd: str, branch: str | None) -> str | None:
    if not branch or not shutil.which("gh") or not Path(cwd).is_dir():
        return None
    rows = run_json(["gh", "pr", "list", "--head", branch, "--state", "all",
                     "--json", "number,state", "--limit", "1"], cwd=cwd)
    if not rows:
        return "no PR"
    return f"#{rows[0]['number']} {rows[0]['state']}"


def build(project: str | None, prs: bool, show_all: bool) -> list[dict]:
    exe = paseo_bin()
    workspaces = run_json([exe, "workspace", "ls", "--json"])
    agents = run_json([exe, "ls", "-g", "--json"])
    if workspaces is None or agents is None:
        sys.exit("paseo did not answer; is the daemon running? (paseo status)")
    stored = stored_workspaces()

    by_ws: dict[str, list[dict]] = {}
    for a in agents:
        by_ws.setdefault(a.get("workspaceId") or "?", []).append(a)

    board = []
    for w in workspaces:
        if project and (w.get("project") or "").lower() != project.lower():
            continue
        wid = w["workspaceId"]
        meta = stored.get(wid, {})
        rows = []
        closed = 0
        for a in sorted(by_ws.get(wid, []), key=lambda a: a.get("createdAt") or ""):
            detail = None
            if a.get("status") in LIVE:
                detail = run_json([exe, "inspect", a["id"], "--json"])
            cls = classify(a, detail)
            if cls == "closed":
                closed += 1
                if not show_all:
                    continue
            mode = (detail or {}).get("Mode")
            rows.append({
                "id": a["id"], "shortId": a.get("shortId") or a["id"][:7],
                "name": a.get("name"), "class": cls, "mode": mode,
                "always_ask": mode == "default",
                "provider": a.get("provider"), "labels": a.get("labels") or {},
            })
        entry = {
            "workspaceId": wid, "title": w.get("name"), "project": w.get("project"),
            "isolation": w.get("isolation"), "status": w.get("status"),
            "cwd": w.get("cwd"),
            "branch": meta.get("branch"), "base": meta.get("baseBranch"),
            "agents": rows, "closed_agents": closed,
        }
        if prs:
            entry["pr"] = pr_state(w.get("cwd") or "", meta.get("branch"))
        board.append(entry)
    board.sort(key=lambda e: ((e["project"] or "").lower(), (e["title"] or "").lower()))
    return board


def render(board: list[dict]) -> str:
    lines = []
    current = None
    for e in board:
        if e["project"] != current:
            current = e["project"]
            lines.append(f"\n{current or '(no project)'}")
        where = e["branch"] or e["cwd"]
        pr = f"  {e['pr']}" if e.get("pr") else ""
        flag = "  << needs you" if e.get("status") == "attention" else ""
        lines.append(f"  [{e['isolation']}] {e['title']}  ({e['workspaceId']}, {where}){pr}{flag}")
        if not e["agents"]:
            note = f"{e['closed_agents']} closed" if e["closed_agents"] else "no agents"
            lines.append(f"      - no live agents ({note})")
        for a in e["agents"]:
            flag = "  !! Always Ask" if a["always_ask"] else ""
            lines.append(f"      {a['shortId']}  {a['class']:<18} {a['name']}{flag}")
    return "\n".join(lines).lstrip("\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", help="only this project (name as Paseo shows it)")
    ap.add_argument("--prs", action="store_true", help="look up each branch's PR with gh")
    ap.add_argument("--all", action="store_true", help="include closed agents")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    board = build(args.project, args.prs, args.all)
    print(json.dumps(board, indent=2) if args.json else render(board))
    return 0


if __name__ == "__main__":
    sys.exit(main())
