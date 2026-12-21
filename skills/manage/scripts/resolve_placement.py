#!/usr/bin/env python3
"""Resolve where a Paseo worker should run: host, project, workspace, cwd.

Placement in Paseo is an exact-match lookup over two JSON files plus a small
priority ladder. Getting it wrong is silent -- the agent runs anyway, under the
wrong project or in a duplicate workspace -- so the lookup is done here rather
than re-derived in prose by each calling skill.

The default shape is one unit of work = one Paseo-owned worktree workspace:
pass the repo trunk as --path and a human title, and the script resolves the
trunk's project and creates a fresh worktree workspace under it. An existing
local workspace sitting on the trunk is never reused for a new unit.

Reads (read-only):
  `paseo project ls --json`                projectId, name, path (live)
  ~/.paseo/projects/projects.json          fallback when the CLI is unusable
  ~/.paseo/projects/workspaces.v2.json     workspaceId, projectId, cwd, kind
                                           (workspaces.json on older daemons)
  `paseo workspace ls --json`              live cross-check (best effort)

Writes nothing unless --create is passed, and then only a workspace, never a
project. Paseo 0.22 can delete a project (`paseo project delete`), but that
also deletes its workspaces, so the script still refuses to invent one.

Usage:
  resolve_placement.py --path <dir> [--project <name>] [--host <host:port>]
                       [--create] [--title <t>]
                       [--isolation worktree|local]
                       [--new-branch <slug>] [--base <ref>]
                       [--json]

Exit codes:
  0  resolved   -- placement is known (reused, or created with --create)
  3  needs a human decision -- ambiguous or no project; nothing was created
  2  usage or environment error
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

PASEO_HOME = Path(os.environ.get("PASEO_HOME", Path.home() / ".paseo"))
PROJECTS_JSON = PASEO_HOME / "projects" / "projects.json"
# Daemon 0.22 writes workspaces.v2.json and leaves workspaces.json frozen at
# the migration; older daemons write only workspaces.json.
WORKSPACES_JSON = next(
    (p for p in (PASEO_HOME / "projects" / "workspaces.v2.json",
                 PASEO_HOME / "projects" / "workspaces.json") if p.exists()),
    PASEO_HOME / "projects" / "workspaces.json",
)


# --------------------------------------------------------------------------- io


def _load(path: Path, default):
    try:
        with path.open() as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as exc:
        die(f"{path} is not valid JSON: {exc}")


def die(msg: str) -> None:
    print(json.dumps({"status": "error", "reason": msg}, indent=2))
    sys.exit(2)


def paseo_bin() -> str | None:
    found = shutil.which("paseo")
    if found:
        return found
    bundled = "/Applications/Paseo.app/Contents/Resources/bin/paseo"
    return bundled if Path(bundled).is_file() else None


def paseo_workspaces(host: str | None) -> list[dict] | None:
    """Live workspace list from the daemon. None if the CLI is unusable.

    Carries no projectId -- through CLI 0.22.0 it reports a project *name* only --
    so it is a liveness cross-check locally, and the sole source for a remote
    host.
    """
    exe = paseo_bin()
    if not exe:
        return None
    cmd = [exe, "workspace", "ls", "--json"]
    if host:
        cmd += ["--host", host]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        return None


def live_projects() -> list[dict] | None:
    """Active projects from `paseo project ls --json`, in the on-disk shape.

    The CLI is the live source (`projectId`, `name`, `path`); the name it
    reports is the one Mike sees, so it maps to `customName`. None when the
    CLI is unusable, so the caller can fall back to projects.json.
    """
    exe = paseo_bin()
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "project", "ls", "--json"],
                             capture_output=True, text=True, timeout=30)
        rows = json.loads(out.stdout) if out.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return None
    if not isinstance(rows, list):
        return None
    return [{"projectId": r["projectId"], "rootPath": r["path"],
             "customName": r.get("name"), "displayName": Path(r["path"]).name}
            for r in rows if r.get("projectId") and r.get("path")]


# ------------------------------------------------------------------- git identity


def git_common_dir(path: Path) -> str | None:
    """Identity of the repo containing `path`, shared by all its worktrees.

    A Paseo-owned worktree and its trunk return the same value; two unrelated repos
    never do. This is what makes "same repo" a fact rather than a path-shape
    guess. None when the path is not in a git work tree.
    """
    try:
        out = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--path-format=absolute",
             "--git-common-dir"],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    val = out.stdout.strip()
    if not val:
        return None
    try:
        return str(Path(val).resolve())
    except OSError:
        return val


# ---------------------------------------------------------------------- matching


def norm(p: str | Path) -> str:
    """Absolute, symlink-resolved, no trailing slash. Matching is exact."""
    return str(Path(p).expanduser().resolve())


def active(records: list[dict]) -> list[dict]:
    return [r for r in records if not r.get("archivedAt")]


def project_label(proj: dict) -> str:
    return proj.get("customName") or proj.get("displayName") or proj["projectId"]


def match_project_by_name(projects: list[dict], name: str) -> list[dict]:
    """customName, then displayName, then rootPath. First tier with hits wins.

    The human-facing name is `customName`; `displayName` is the folder name
    ("Personal AI Config" vs "main"). Matching displayName first finds the
    wrong project or nothing.
    """
    lowered = name.strip().lower()
    for field in ("customName", "displayName", "rootPath"):
        hits = [p for p in projects
                if (p.get(field) or "").strip().lower() == lowered]
        if hits:
            return hits
    return []


# --------------------------------------------------------------------- resolving


class Resolution:
    def __init__(self) -> None:
        self.warnings: list[str] = []
        self.notes: list[str] = []


def resolve_project(cwd: str, projects: list[dict],
                    explicit: str | None, res: Resolution):
    """Return (project_dict, reason) or (None, candidates) needing a decision.

    Ladder, in the order the rules demand:
      0. explicit --project name
      1. the path IS a project root
      2. the project whose root is the same git repo   (worktrees of a repo)
      3. an enclosing project *in the same git repo*
    Anything else stops. A project cannot be deleted from the CLI, so guessing
    here is unrecoverable; asking costs one round trip.
    """
    if explicit:
        hits = match_project_by_name(projects, explicit)
        if not hits:
            return None, {
                "why": f"no active project matches --project {explicit!r}",
                "candidates": [
                    {"projectId": p["projectId"], "name": project_label(p),
                     "rootPath": p["rootPath"]} for p in projects
                ],
            }
        if len(hits) > 1:
            return None, {
                "why": f"--project {explicit!r} is ambiguous",
                "candidates": [
                    {"projectId": p["projectId"], "name": project_label(p),
                     "rootPath": p["rootPath"]} for p in hits
                ],
            }
        proj = hits[0]
        target_repo = git_common_dir(Path(cwd))
        proj_repo = git_common_dir(Path(proj["rootPath"]))
        if target_repo and proj_repo and target_repo != proj_repo:
            res.warnings.append(
                f"--project {explicit!r} ({proj['rootPath']}) is a different "
                f"git repo from {cwd}; honouring the explicit request"
            )
        return proj, "explicit --project"

    for p in projects:
        if norm(p["rootPath"]) == cwd:
            return p, "path is the project root"

    target_repo = git_common_dir(Path(cwd))

    if target_repo:
        # A worktree shares its trunk's git common dir, wherever it lives
        # (~/.paseo/worktrees/<hash>/<slug> included), so the project whose
        # root is the same repo owns it. Exactly one such project is required.
        same_repo = [p for p in projects
                     if git_common_dir(Path(p["rootPath"])) == target_repo]
        if len(same_repo) == 1:
            p = same_repo[0]
            return p, f"project rooted in the same git repo ({p['rootPath']})"
        if len(same_repo) > 1:
            return None, {
                "why": (f"{cwd} belongs to a git repo claimed by "
                        f"{len(same_repo)} projects"),
                "candidates": [
                    {"projectId": p["projectId"], "name": project_label(p),
                     "rootPath": p["rootPath"]} for p in same_repo
                ],
            }

    enclosing = []
    for p in projects:
        root = norm(p["rootPath"])
        if cwd == root or cwd.startswith(root + os.sep):
            # An ancestor directory is not evidence of ownership: ~/workspace
            # is a project and encloses every repo under it. Require the
            # enclosing project to be the same git repo.
            if target_repo and git_common_dir(Path(root)) == target_repo:
                enclosing.append((len(root), p))
    if enclosing:
        enclosing.sort(key=lambda t: -t[0])
        p = enclosing[0][1]
        return p, f"enclosing project in the same git repo ({p['rootPath']})"

    return None, {
        "why": (f"{cwd} does not resolve to an existing project, and creating "
                f"one implicitly is the bug this avoids"),
        "candidates": [
            {"projectId": p["projectId"], "name": project_label(p),
             "rootPath": p["rootPath"]} for p in projects
        ],
    }


def create_args(cwd: str, project_id: str, title: str, isolation: str,
                new_branch: str | None, base: str | None) -> list[str]:
    cmd = ["workspace", "create", "--isolation", isolation,
           "--path", cwd, "--project", project_id, "--title", title]
    if isolation == "worktree":
        if new_branch:
            cmd += ["--new-branch", new_branch]
        if base:
            cmd += ["--base", base]
    return cmd + ["--json"]


def create_workspace(args_list: list[str], host: str | None) -> dict:
    exe = paseo_bin()
    if not exe:
        die("paseo CLI not found; cannot create a workspace")
    cmd = [exe] + args_list
    if host:
        cmd += ["--host", host]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        die(f"workspace create failed: {out.stderr.strip() or out.stdout.strip()}")
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        die(f"workspace create returned non-JSON: {out.stdout.strip()[:400]}")


# -------------------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--path", required=True, help="directory the worker will run in")
    ap.add_argument("--project", help="project name (customName), when the path is ambiguous")
    ap.add_argument("--host", help="remote daemon: host:port or tcp://...")
    ap.add_argument("--create", action="store_true",
                    help="create the workspace when none exists (never a project)")
    ap.add_argument("--title", help="human workspace title when creating, "
                    "e.g. 'Speed up resume workflow runtime'")
    ap.add_argument("--isolation", default="worktree", choices=["worktree", "local"],
                    help="worktree (default): a new Paseo-owned worktree per unit, "
                         "cut from --path; local: run in --path itself")
    ap.add_argument("--new-branch", help="branch (and worktree dir) name for a "
                    "worktree workspace; Paseo uses a random animal name without it")
    ap.add_argument("--base", help="base ref for a worktree workspace, e.g. "
                    "origin/main; without it Paseo cuts from the local trunk branch")
    ap.add_argument("--json", action="store_true", help="JSON only, no human summary")
    args = ap.parse_args()

    res = Resolution()
    target = Path(args.path).expanduser()
    if not target.is_dir():
        die(f"--path {args.path} is not a directory")
    cwd = norm(target)
    host_label = args.host or "local"

    live = paseo_workspaces(args.host)

    # ---- remote hosts: projects and workspace IDs are per-host and not portable
    if args.host:
        if live is None:
            die(f"cannot reach host {args.host}; no placement can be resolved "
                f"(paseo hub status was not_connected on this machine)")
        hits = [w for w in live if norm(w.get("cwd", "/nonexistent")) == cwd]
        if hits:
            w = hits[0]
            out = {
                "status": "resolved", "host": host_label, "cwd": cwd,
                "workspaceId": w["workspaceId"],
                "projectId": None, "projectName": w.get("project"),
                "action": "reuse", "created": None,
                "reason": "existing active workspace on the remote host",
                "warnings": res.warnings + [
                    "remote hosts report a project name, not a projectId; "
                    "never carry a local projectId or workspaceId to another host"
                ],
                "launch": f"paseo run --host {args.host} --no-wait --mode auto --workspace {w['workspaceId']} \"<prompt>\"",
            }
            print(json.dumps(out, indent=2))
            return 0
        out = {
            "status": "needs_decision", "host": host_label, "cwd": cwd,
            "action": "ask", "workspaceId": None, "projectId": None,
            "reason": (f"no active workspace for {cwd} on {args.host}, and the "
                       f"remote project list is not readable from here "
                       f"(workspace ls reports names, not projectIds). Ask for "
                       f"the target projectId on that host before creating."),
            "warnings": res.warnings,
            "candidates": sorted({w.get("project") for w in live if w.get("project")}),
        }
        print(json.dumps(out, indent=2))
        return 3

    # ---- local host
    projects = live_projects() or active(_load(PROJECTS_JSON, []))
    workspaces = active(_load(WORKSPACES_JSON, []))
    if not projects:
        die(f"no active projects from `paseo project ls` or {PROJECTS_JSON}")

    by_id = {p["projectId"]: p for p in projects}

    matches = [w for w in workspaces if norm(w.get("cwd", "/nonexistent")) == cwd]

    if live is not None:
        live_ids = {w["workspaceId"] for w in live}
        stale = [w["workspaceId"] for w in matches if w["workspaceId"] not in live_ids]
        if stale:
            res.warnings.append(
                f"on-disk records {stale} are not in the daemon's live list; "
                f"ignoring them as stale"
            )
            matches = [w for w in matches if w["workspaceId"] in live_ids]
        live_only = [w["workspaceId"] for w in live
                     if norm(w.get("cwd", "/nonexistent")) == cwd
                     and w["workspaceId"] not in {m["workspaceId"] for m in matches}]
        if live_only:
            res.warnings.append(
                f"daemon reports workspace(s) {live_only} at this path that the "
                f"on-disk cache does not; re-run after the daemon flushes, or "
                f"use one of those IDs"
            )

    # A new unit gets its own worktree. A local workspace sitting on the trunk
    # (kind directory/local_checkout) is somebody's earlier session, not a place
    # to stack another unit as a tab -- so it is not a reuse candidate here.
    # A path that is itself a worktree workspace is reused: the caller is
    # joining that unit.
    if args.isolation == "worktree":
        skipped = [w for w in matches if w.get("kind") != "worktree"]
        if skipped:
            res.warnings.append(
                "not reusing local workspace(s) at this path for a new unit: "
                + ", ".join(f"{w['workspaceId']} ({w.get('title') or w.get('displayName')!r})"
                            for w in skipped)
            )
            matches = [w for w in matches if w.get("kind") == "worktree"]

    # Rule 1: never mint a second workspace for a path that already has one.
    if matches:
        matches.sort(key=lambda w: w.get("updatedAt") or "", reverse=True)
        chosen = matches[0]
        if len(matches) > 1:
            res.warnings.append(
                "pre-existing duplicate workspaces for this path: "
                + ", ".join(w["workspaceId"] for w in matches[1:])
                + " -- reusing the most recently active; archive the rest by hand"
            )
        proj = by_id.get(chosen.get("projectId"))
        out = {
            "status": "resolved", "host": host_label, "cwd": cwd,
            "workspaceId": chosen["workspaceId"],
            "projectId": chosen.get("projectId"),
            "projectName": project_label(proj) if proj else None,
            "action": "reuse", "created": None,
            "reason": "existing active workspace for this exact path",
            "warnings": res.warnings,
            "launch": f"paseo run --no-wait --mode auto --workspace {chosen['workspaceId']} \"<prompt>\"",
        }
        print(json.dumps(out, indent=2))
        return 0

    # Rule 2/3: resolve a project, or stop. Never create one.
    proj, reason = resolve_project(cwd, projects, args.project, res)
    if proj is None:
        detail = reason
        out = {
            "status": "needs_decision", "host": host_label, "cwd": cwd,
            "action": "ask", "workspaceId": None, "projectId": None,
            "reason": detail["why"],
            "warnings": res.warnings,
            "candidates": detail["candidates"],
            "hint": ("re-run with --project '<name>' naming one of the candidates, "
                     "or get the user to create the project deliberately -- "
                     "there is no CLI to remove one"),
        }
        print(json.dumps(out, indent=2))
        return 3

    if args.isolation == "worktree" and not args.title:
        if args.create:
            die("--title is required to create a worktree workspace: the title is "
                "what the Paseo sidebar shows (e.g. 'Speed up resume workflow runtime')")
        res.warnings.append("no --title given; pass a human title before creating")
    title = args.title or "<human title>"
    cargs = create_args(cwd, proj["projectId"], title, args.isolation,
                        args.new_branch, args.base)
    create_cmd = "paseo " + " ".join(shlex.quote(a) for a in cargs)

    if not args.create:
        out = {
            "status": "resolved", "host": host_label, "cwd": cwd,
            "workspaceId": None,
            "projectId": proj["projectId"], "projectName": project_label(proj),
            "action": "create_workspace", "created": None,
            "reason": f"no workspace for this path; project resolved by {reason}",
            "warnings": res.warnings,
            "create_command": create_cmd,
            "launch": "paseo run --no-wait --mode auto --workspace <id-from-create> \"<prompt>\"",
        }
        print(json.dumps(out, indent=2))
        return 0

    created = create_workspace(cargs, args.host)
    wid = created.get("workspaceId") or created.get("id")
    out = {
        "status": "resolved", "host": host_label,
        "cwd": created.get("cwd") or cwd,
        "workspaceId": wid,
        "projectId": proj["projectId"], "projectName": project_label(proj),
        "action": "created", "created": {"workspaceId": wid, "projectId": proj["projectId"]},
        "reason": f"created under existing project, resolved by {reason}",
        "warnings": res.warnings,
        "launch": f"paseo run --no-wait --mode auto --workspace {wid} \"<prompt>\"",
    }
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
