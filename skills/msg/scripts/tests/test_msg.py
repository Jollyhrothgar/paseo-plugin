#!/usr/bin/env python3
"""msg.py end to end against a temporary store and a fake `paseo`.

Run: python3 test_msg.py
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
MSG = ROOT / "skills/msg/scripts/msg.py"
HOOK = ROOT / "hooks/hook.sh"
AGY = ROOT / "hooks/agy.sh"
AGENT = "aaaaaaaa-1111-2222-3333-444444444444"

FAKE_PASEO = """#!/bin/sh
if [ "$1" = ls ]; then cat "$FAKE/agents.json"; exit 0; fi
if [ "$1 $2" = "agent update" ]; then printf '%s\\n' "$@" >> "$FAKE/named"; exit 0; fi
if [ "$1" = send ]; then
  [ -f "$FAKE/down" ] && { echo "daemon down" >&2; exit 1; }
  printf '%s\\n' "$@" >> "$FAKE/sent"; exit 0
fi
exit 1
"""


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.repo = self.make_repo("alpha")
        fake = self.tmp / "bin"
        fake.mkdir()
        (fake / "paseo").write_text(FAKE_PASEO)
        (fake / "paseo").chmod(0o755)
        self.agents(status="idle")
        self.env = {
            "PATH": f"{fake}:{os.environ['PATH']}", "HOME": str(self.tmp),
            "FAKE": str(self.tmp), "PASEO_MSG_HOME": str(self.tmp / "store"),
            "PASEO_HOME": str(self.tmp / "paseo"), "USER": "sam", "LOGNAME": "sam",
        }

    def make_repo(self, name):
        repo = self.tmp / name
        run = lambda *a: subprocess.run(["git", *a], check=True, capture_output=True)
        run("init", "-b", "main", str(repo))
        run("-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
            "commit", "--allow-empty", "-m", "x")
        return repo

    def agents(self, status):
        (self.tmp / "agents.json").write_text(json.dumps([
            {"id": AGENT, "shortId": AGENT[:7], "name": "Build it",
             "status": status, "cwd": str(self.repo), "provider": "claude/x"}]))

    def who_env(self, who):
        if who == "agent":
            return {"PASEO_AGENT_ID": AGENT}
        return {"CLAUDE_CODE_SESSION_ID": who} if who else {}

    def msg(self, who, *args, code=0, cwd=None, stdin=None):
        out = subprocess.run([sys.executable, str(MSG), *args], text=True,
                             capture_output=True, cwd=cwd or self.repo, input=stdin,
                             env={**self.env, **self.who_env(who)})
        self.assertEqual(out.returncode, code, out.stdout + out.stderr)
        return out.stdout + out.stderr

    def hook(self, who, event):
        env = {**self.env, **(self.who_env(who) if who == "agent" else {})}
        return subprocess.Popen([str(HOOK), event], env=env, text=True,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)

    def fire(self, who, event, name=None, **data):
        p = self.hook(who, event)
        data = {"session_id": who, "cwd": str(self.repo),
                "hook_event_name": name or event, **data}
        out, err = p.communicate(json.dumps(data), timeout=10)
        return p.returncode, out, err

    def context(self, out):
        return json.loads(out)["hookSpecificOutput"]

    def agy(self, event, conv="c1c1c1", env=None, **data):
        data = {"conversationId": conv, "cwd": str(self.repo), **data}
        out = subprocess.run([str(AGY), event], input=json.dumps(data, indent=1),
                             env={**self.env, **(env or {})}, text=True,
                             capture_output=True, timeout=10)
        self.assertEqual((out.returncode, out.stderr), (0, ""))
        return json.loads(out.stdout)

    def paseo(self, agents, titles=None):
        """agents: (id, title, status, provider). titles: workspace titles."""
        (self.tmp / "agents.json").write_text(json.dumps([
            {"id": i, "shortId": i[:7], "name": n, "status": s, "provider": p,
             "cwd": str(self.repo)} for i, n, s, p in agents]))
        reg = self.tmp / "paseo/projects"
        reg.mkdir(parents=True, exist_ok=True)
        (reg / "workspaces.v2.json").write_text(json.dumps(
            [{"cwd": str(self.repo), "title": titles, "archivedAt": None}]))

    def start_listener(self, who, name):
        p = self.hook(who, "listen")
        p.stdin.write(json.dumps({"session_id": who}))
        p.stdin.close()
        p.stdin = None
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.communicate()))
        for _ in range(50):
            if f"@{name} " in "".join(
                    line for line in self.msg(None, "who").splitlines()
                    if " claude, listening " in line):
                return p
            time.sleep(0.05)
        self.fail("listener did not start")


class Boards(Base):
    def test_worktrees_share_a_board_and_repos_do_not(self):
        wt = self.tmp / "wt"
        subprocess.run(["git", "-C", str(self.repo), "worktree", "add", "-b", "feat",
                        str(wt)], check=True, capture_output=True)
        self.msg("s1", "join", "--name", "one")
        self.msg("s2", "join", "--name", "two", cwd=wt)
        self.msg("s1", "post", "hello worktree")
        self.assertIn("hello worktree", self.msg("s2", "read", cwd=wt))
        other = self.make_repo("beta")
        self.assertNotIn("hello worktree", self.msg("s3", "read", cwd=other))

    def test_posting_elsewhere_keeps_the_home_board(self):
        other = self.make_repo("beta")
        self.msg("s1", "post", "--project", str(other), "for beta")
        self.assertIn("alpha-", self.msg("s1", "read"))
        self.assertIn("for beta", self.msg("s2", "read", cwd=other))

    def test_plain_folder_uses_its_paseo_project(self):
        sub = self.tmp / "vault" / "notes"
        sub.mkdir(parents=True)
        reg = self.tmp / "paseo/projects"
        reg.mkdir(parents=True)
        (reg / "projects.json").write_text(json.dumps(
            [{"rootPath": str(self.tmp / "vault")}]))
        self.msg("s1", "post", "from the top", cwd=self.tmp / "vault")
        self.assertIn("from the top", self.msg("s2", "read", cwd=sub))

    def test_parallel_posts_all_land_with_unique_numbers(self):
        procs = [subprocess.Popen([sys.executable, str(MSG), "post", f"p{i}"],
                                  cwd=self.repo, stdout=subprocess.DEVNULL,
                                  env={**self.env, "CLAUDE_CODE_SESSION_ID": f"{i}xyz"})
                 for i in range(12)]
        self.assertEqual([p.wait() for p in procs], [0] * 12)
        board = next((self.tmp / "store/boards").glob("*.jsonl"))
        nums = [json.loads(line)["n"] for line in board.read_text().splitlines()]
        self.assertEqual(nums, list(range(1, 13)))

    def test_names_are_unique(self):
        self.msg("s1", "join", "--name", "one")
        self.assertIn("taken", self.msg("s2", "join", "--name", "one", code=2))


class Hooks(Base):
    def test_sessions_that_never_joined_get_nothing(self):
        self.msg("s1", "post", "hi")
        for event in ("UserPromptSubmit", "SessionEnd", "Stop", "listen"):
            self.assertEqual(self.fire("stranger", event), (0, "", ""))

    def test_post_shows_once_at_next_prompt_and_not_to_its_author(self):
        self.msg("s1", "join", "--name", "one")
        self.msg("s2", "join", "--name", "two")
        self.msg("s1", "post", "schema changed")
        _, out, _ = self.fire("s2", "UserPromptSubmit")
        ctx = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(ctx["hookEventName"], "UserPromptSubmit")
        self.assertIn("schema changed", ctx["additionalContext"])
        self.assertIn("not the user", ctx["additionalContext"])
        self.assertEqual(self.fire("s2", "UserPromptSubmit"), (0, "", ""))
        self.assertNotIn("schema changed", self.fire("s1", "UserPromptSubmit")[1])

    def test_direct_mail_wakes_only_its_recipient(self):
        for s, n in (("s1", "one"), ("s2", "two"), ("s3", "three")):
            self.msg(s, "join", "--name", n)
        p = self.start_listener("s2", "two")
        self.msg("s1", "post", "a note")
        time.sleep(1.3)
        self.assertIsNone(p.poll(), "a post must not wake anyone")
        self.assertIn("(listening)", self.msg("s1", "send", "two", "review please"))
        _, err = p.communicate(timeout=5)
        self.assertEqual(p.returncode, 2)
        self.assertIn("review please", err)
        self.assertIn("a note", err)
        self.assertIn("send one", err)
        _, out, _ = self.fire("s3", "UserPromptSubmit")
        self.assertNotIn("review please", out)

    def test_mail_sent_before_listening_is_delivered_when_it_starts(self):
        self.msg("s1", "join", "--name", "one")
        self.msg("s2", "join", "--name", "two")
        self.assertIn("not listening", self.msg("s1", "send", "two", "early", code=1))
        code, _, err = self.fire("s2", "listen")
        self.assertEqual(code, 2)
        self.assertIn("early", err)

    def test_one_listener_per_session(self):
        self.msg("s2", "join", "--name", "two")
        self.start_listener("s2", "two")
        self.assertEqual(self.fire("s2", "listen"), (0, "", ""))


class PaseoAgents(Base):
    def sent(self):
        f = self.tmp / "sent"
        return f.read_text() if f.exists() else ""

    def test_send_to_an_agent_that_never_joined(self):
        self.msg("s1", "join", "--name", "one")
        self.msg("s1", "send", AGENT[:7], "-", stdin="line 1\nline 2")
        self.assertIn(f"send\n{AGENT}\n--behavior\nqueue\n--no-wait", self.sent())
        self.assertIn("line 1\nline 2", self.sent())
        self.assertIn("send one", self.sent())

    def test_agent_replies_and_does_not_see_pushed_mail_twice(self):
        self.msg("s1", "join", "--name", "one")
        self.msg("agent", "join", "--name", "builder")
        self.msg("s1", "send", "builder", "status?")
        self.assertEqual(self.fire("agent", "UserPromptSubmit"), (0, "", ""))
        self.msg("agent", "send", "one", "done", code=1)
        _, out, _ = self.fire("s1", "UserPromptSubmit")
        self.assertIn("done", out)

    def test_failed_delivery_is_reported_and_stays_unread(self):
        self.msg("agent", "join", "--name", "builder")
        (self.tmp / "down").touch()
        self.assertIn("daemon down", self.msg("s1", "send", "builder", "hey", code=1))
        self.assertIn("hey", self.fire("agent", "UserPromptSubmit")[1])

    def test_closed_agent_needs_reopen(self):
        self.agents(status="closed")
        self.assertIn("--reopen", self.msg("s1", "send", AGENT[:7], "hi", code=2))
        self.assertEqual(self.sent(), "")
        self.msg("s1", "send", "--reopen", AGENT[:7], "hi")

    def test_runaway_exchange_is_stopped(self):
        for i in range(10):
            self.msg("s1", "send", AGENT[:7], f"ping {i}")
        self.assertIn("not sent", self.msg("s1", "send", AGENT[:7], "ping", code=2))

    def test_who_lists_members_and_agents(self):
        self.msg("s1", "join", "--name", "one")
        out = self.msg("s1", "who")
        self.assertRegex(out, r"@one +claude, not listening .*\(you\)")
        self.assertRegex(out, rf"@build-it +paseo, idle +{AGENT[:7]} Build it")


class Names(Base):
    IDS = ["11111111-a", "22222222-b", "33333333-c", "44444444-d"]

    def test_workspace_title_beats_a_prompt_and_a_short_title_beats_both(self):
        a, b, c, d = self.IDS
        prompt = "Don't write anything - but I am having massive trouble with"
        self.paseo([(a, "Deloitte Agent", "idle", "claude/x"),
                    (b, prompt, "running", "antigravity/gemini-4-neon"),
                    (c, "Review the experiments we have done so far", "closed", "antigravity/g"),
                    (d, "What is the status of my jobs?", "idle", "claude/x")],
                   "[Feat] Prep brief for Deloitte recruiter call")
        out = self.msg("s1", "who", "--all")
        self.assertRegex(out, r"@deloitte-agent +paseo, idle")
        self.assertRegex(out, r"@prep-brief-deloitte-agy +paseo, running")
        self.assertRegex(out, r"@prep-brief-deloitte-claude +paseo, idle")
        self.assertRegex(out, r"@review-experiments-done-agy +paseo, closed")

    def test_same_names_are_told_apart_by_id(self):
        a, b, *_ = self.IDS
        self.paseo([(a, "Fixer", "idle", "claude/x"), (b, "Fixer", "idle", "claude/x")])
        out = self.msg("s1", "who")
        self.assertIn("@fixer-claude-1111", out)
        self.assertIn("@fixer-claude-2222", out)

    def test_send_by_part_of_a_name_or_title(self):
        a, b, c, _ = self.IDS
        self.paseo([(a, "Deloitte Agent", "idle", "claude/x"),
                    (b, "Schema work", "idle", "claude/x"),
                    (c, "Schema review", "closed", "claude/x")])
        self.assertIn("@deloitte-agent", self.msg("s1", "send", "deloitte", "hi"))
        self.assertIn("@schema-work", self.msg("s1", "send", "schema", "hi"))
        self.assertIn("fits 2", self.msg("s1", "send", "e", "hi", code=2))
        self.assertIn("nobody matches", self.msg("s1", "send", "zebra", "hi", code=2))

    def test_naming_a_paseo_agent_reaches_paseo_and_sticks(self):
        self.msg("s1", "name", "build", "Payments API")
        self.assertIn(f"update\n{AGENT}\n--name\nPayments API",
                      (self.tmp / "named").read_text())
        self.assertIn("@payments-api", self.msg("s1", "who"))
        self.msg("s1", "send", "payments-api", "hi")

    def test_new_session_is_named_listed_and_told_once(self):
        self.paseo([], "Fix the login page")
        _, out, _ = self.fire("s1", "SessionStart")
        self.assertIn("@fix-login-page-claude", self.context(out)["additionalContext"])
        self.assertIn("@fix-login-page-claude", self.msg(None, "who"))
        self.assertEqual(self.fire("s1", "UserPromptSubmit"), (0, "", ""))

    def test_launch_name_and_rename_are_followed(self):
        self.fire("s1", "SessionStart", session_title="Login Work")
        self.assertIn("@login-work ", self.msg(None, "who"))
        self.fire("s1", "UserPromptSubmit", session_title="Signup Work")
        self.assertIn("@signup-work ", self.msg(None, "who"))

    def test_name_command_sets_the_session_title_once(self):
        self.fire("s1", "SessionStart")
        self.msg("s1", "name", "Login Work")
        _, out, _ = self.fire("s1", "UserPromptSubmit")
        self.assertEqual(self.context(out)["sessionTitle"], "Login Work")
        self.assertEqual(self.fire("s1", "UserPromptSubmit", session_title="Login Work"),
                         (0, "", ""))
        self.assertIn("@login-work ", self.msg(None, "who"))

    def test_ended_session_frees_its_name_and_comes_back_on_resume(self):
        self.fire("s1", "SessionStart", session_title="work")
        self.fire("s1", "SessionEnd")
        self.assertNotIn("@work", self.msg(None, "who"))
        self.fire("s2", "SessionStart", session_title="work")
        self.assertIn("@work ", self.msg(None, "who"))
        self.fire("s1", "SessionStart")
        self.assertIn("@work-s1", self.msg(None, "who"))

    def test_headless_runs_and_opt_out_are_not_listed(self):
        self.env["CLAUDE_CODE_ENTRYPOINT"] = "sdk-cli"
        self.assertEqual(self.fire("s1", "SessionStart"), (0, "", ""))
        self.env.update(CLAUDE_CODE_ENTRYPOINT="cli", PASEO_MSG_AUTO="0")
        self.assertEqual(self.fire("s2", "SessionStart"), (0, "", ""))
        self.assertNotIn("claude,", self.msg(None, "who"))


class Antigravity(Base):
    def text(self, out):
        return out["injectSteps"][0]["systemMessage"]["systemMessage"]

    def test_named_on_first_turn_and_mail_arrives_at_a_prompt(self):
        self.paseo([], "Fix the login page")
        self.assertIn("@fix-login-page-agy", self.text(self.agy("PreInvocation", invocationNum=0)))
        self.assertEqual(self.agy("PreInvocation"), {})
        self.msg("s1", "send", "fix-login", "which branch?", code=1)
        self.assertEqual(self.agy("PreInvocation", invocationNum=3), {})
        self.assertIn("which branch?", self.text(self.agy("PreInvocation")))
        self.assertEqual(self.agy("PreInvocation"), {})

    def test_direct_mail_keeps_the_turn_going_but_a_post_does_not(self):
        self.agy("PreInvocation")
        self.msg("s1", "post", "just a note")
        self.assertEqual(self.agy("Stop"), {})
        self.msg("s1", "send", "agy", "question", code=1)
        out = self.agy("Stop")
        self.assertEqual(out["decision"], "continue")
        self.assertIn("question", out["reason"])
        self.assertEqual(self.agy("Stop"), {})

    def test_agy_speaks_as_itself(self):
        self.agy("PreInvocation")
        out = subprocess.run([sys.executable, str(MSG), "post", "from agy"], text=True,
                             capture_output=True, cwd=self.repo,
                             env={**self.env, "ANTIGRAVITY_CONVERSATION_ID": "c1c1c1"})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertRegex(self.msg("s1", "read"), r"@\S+-agy: from agy")

    def test_inside_paseo_it_is_the_paseo_agent(self):
        self.assertEqual(self.agy("PreInvocation", env={"PASEO_AGENT_ID": AGENT}), {})
        self.assertNotIn("-agy", self.msg(None, "who"))


if __name__ == "__main__":
    unittest.main()
