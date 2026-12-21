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
AGENT = "aaaaaaaa-1111-2222-3333-444444444444"

FAKE_PASEO = """#!/bin/sh
if [ "$1" = ls ]; then cat "$FAKE/agents.json"; exit 0; fi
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
             "status": status, "cwd": str(self.repo)}]))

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

    def fire(self, who, event):
        p = self.hook(who, event)
        out, err = p.communicate(json.dumps({"session_id": who, "cwd": "/"}), timeout=10)
        return p.returncode, out, err

    def start_listener(self, who, name):
        p = self.hook(who, "listen")
        p.stdin.write(json.dumps({"session_id": who}))
        p.stdin.close()
        p.stdin = None
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.communicate()))
        for _ in range(50):
            if f"@{name} " in "".join(
                    line for line in self.msg(None, "who").splitlines()
                    if line.endswith("session, listening")):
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
        for event in ("SessionStart", "UserPromptSubmit", "listen"):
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
        self.assertEqual(self.fire("s1", "UserPromptSubmit"), (0, "", ""))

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
        self.assertRegex(out, r"@one +claude session, not listening  \(you\)")
        self.assertRegex(out, rf"@{AGENT[:7]} +paseo agent, idle: Build it")


if __name__ == "__main__":
    unittest.main()
