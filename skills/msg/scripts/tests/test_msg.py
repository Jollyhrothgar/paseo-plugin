#!/usr/bin/env python3
"""msg.py end to end against a temporary store and a fake `paseo`.

Run: python3 test_msg.py
"""

import json
import os
import re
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
        self.assertIn("sent to @two", self.msg("s1", "send", "two", "review please"))
        _, err = p.communicate(timeout=5)
        self.assertEqual(p.returncode, 2)
        self.assertIn("review please", err)
        self.assertIn("a note", err)
        self.assertRegex(err, r"reply alpha-\w+#2 ")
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


class OneShot(Base):
    """`claude -p` started inside a desktop session, whose label it inherits."""

    def under(self, *argv):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", *argv])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.env.update(CLAUDE_CODE_ENTRYPOINT="claude-desktop", CLAUDE_PID=str(p.pid))

    def test_a_one_shot_run_neither_joins_nor_listens(self):
        self.under("-p", "say ok")
        self.assertEqual(self.fire("s1", "SessionStart"), (0, "", ""))
        self.assertEqual(self.fire("s1", "listen", "SessionStart"), (0, "", ""))
        self.assertNotIn("claude", self.msg(None, "who"))

    def test_a_resumed_one_shot_run_does_not_listen(self):
        self.under("--args-from-env")
        self.fire("s1", "SessionStart")
        self.assertIn("claude", self.msg(None, "who"))
        self.under("--resume", "s1", "--print", "say ok")
        self.assertEqual(self.fire("s1", "listen", "Stop"), (0, "", ""))

    def test_a_streaming_session_joins(self):
        self.under("-p", "--input-format", "stream-json")
        self.assertIn("message board", self.fire("s1", "SessionStart")[1])


class PaseoAgents(Base):
    def sent(self):
        f = self.tmp / "sent"
        return f.read_text() if f.exists() else ""

    def test_send_to_an_agent_that_never_joined(self):
        self.msg("s1", "join", "--name", "one")
        self.msg("s1", "send", AGENT[:7], "-", stdin="line 1\nline 2")
        self.assertIn(f"send\n{AGENT}\n--behavior\nqueue\n--no-wait", self.sent())
        self.assertIn("line 1\nline 2", self.sent())
        self.assertRegex(self.sent(), r"reply alpha-\w+#1 ")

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


class Projects(Base):
    A, B = "11111111-a", "22222222-b"

    def setUp(self):
        super().setUp()
        self.beta = self.make_repo("beta") / ""
        self.paseo([(self.A, "Ann", "idle", "claude/x")])
        agents = json.loads((self.tmp / "agents.json").read_text())
        agents.append({**agents[0], "id": self.B, "name": "Bob", "cwd": str(self.beta)})
        (self.tmp / "agents.json").write_text(json.dumps(agents))
        (self.tmp / "paseo/projects/projects.json").write_text(json.dumps([
            {"rootPath": str(self.repo), "displayName": "main", "customName": "Song Book"},
            {"rootPath": str(self.beta), "displayName": "beta", "customName": None}]))

    def test_projects_go_by_the_name_paseo_shows(self):
        self.assertRegex(self.msg("s1", "who"), r"^Song Book  \(this project\)\n  @ann ")
        out = self.msg("s1", "who", "--all")
        self.assertRegex(out, r"\nbeta\n  @bob ")

    def test_project_option_takes_a_name_or_part_of_one(self):
        for spec in ("Song Book", "song-book", "song", str(self.repo)):
            out = self.msg("s1", "who", "--project", spec, cwd=self.beta)
            self.assertIn("Song Book  (this project)", out)
        self.assertIn("Song Book, beta", self.msg("s1", "who", "--project", "zzz", code=2))

    def test_send_all_to_another_project(self):
        self.msg("s1", "join", "--name", "desk")
        out = self.msg("s1", "send", "--project", "beta", "all", "hi")
        self.assertIn("sent to @bob\n", out)
        self.assertNotIn("@ann", out)
        self.assertIn("Song Book, you are @desk", self.msg("s1", "read"))
        ref = re.search(r"\S+#1", out)[0]
        out = subprocess.run([sys.executable, str(MSG), "reply", ref, "hello desk"],
                             env={**self.env, "PASEO_AGENT_ID": self.B}, text=True,
                             cwd=self.beta, capture_output=True)
        self.assertEqual(out.returncode, 1, out.stderr)     # desk is not listening
        self.assertIn("hello desk", self.fire("s1", "UserPromptSubmit")[1])

    def test_a_board_outlives_a_new_remote(self):
        self.msg("s1", "post", "before")
        subprocess.run(["git", "-C", str(self.repo), "remote", "add", "origin",
                        "https://example.com/x/renamed.git"], check=True)
        self.assertIn("before", self.msg("s2", "read"))

    def test_a_long_session_title_becomes_a_short_name(self):
        self.fire("s1", "SessionStart", session_title="Job search: poll LinkedIn and Gmail for replies")
        self.assertIn("@job-search-poll ", self.msg(None, "who"))


class Groups(Base):
    A, B = "11111111-a", "22222222-b"

    def setUp(self):
        super().setUp()
        self.paseo([(self.A, "Ann", "idle", "claude/x"),
                    (self.B, "Bob", "idle", "antigravity/x")])

    def sends(self):
        f = self.tmp / "sent"
        return (f.read_text() if f.exists() else "").split("send\n")[1:]

    def test_one_message_reaches_several_and_says_who_else_got_it(self):
        self.assertIn("sent to @ann, @bob", self.msg("s1", "send", "ann,bob", "status?"))
        self.assertEqual([s.split("\n")[0] for s in self.sends()], [self.A, self.B])
        self.assertIn("-> @ann, @bob: status?", self.sends()[0])
        self.assertIn("wakes the sender only", self.sends()[0])
        self.assertIn("You are @ann on", self.sends()[0])
        self.assertIn("You are @bob on", self.sends()[1])

    def test_a_person_is_answered_and_not_called_an_agent(self):
        self.msg(None, "send", "ann,bob", "ideas?")
        self.assertIn("Answer with this command", self.sends()[0])
        self.assertNotIn("not the user", self.sends()[0])
        self.reply(self.A, self.ref(1), "sqlite")
        self.msg(None, "reply", self.ref(1), "bob, agree?")
        self.assertIn("@ann: another agent, not the user", self.sends()[3])
        self.assertNotIn("@sam: another", self.sends()[3])

    def test_all_means_open_agents_here_but_not_the_sender(self):
        self.paseo([(self.A, "Ann", "idle", "claude/x"),
                    (self.B, "Bob", "closed", "claude/x")])
        self.msg("s1", "join", "--name", "one")
        self.msg("s2", "join", "--name", "two")
        out = self.msg("s1", "send", "all", "hi", code=1)   # s2 is not listening
        self.assertIn("sent to @ann\n", out)
        self.assertIn("@two is not listening", out)
        self.assertNotIn("@bob", out)

    def test_all_with_nobody_here_names_agents_elsewhere(self):
        other = self.make_repo("beta")
        out = self.msg("s1", "send", "all", "hi", cwd=other, code=2)
        self.assertRegex(out, r"no other agents are open on beta\. "
                              r"On other projects, by name: @ann, @bob")
        chat = self.msg(None, "chat", cwd=other, stdin="hello\n/who\n")
        self.assertEqual(chat.count("No other agents are open on this project"), 2)
        self.assertRegex(chat, r"@ann +paseo, idle +alpha\n")
        self.assertIn("not sent", chat)
        self.msg(None, "chat", cwd=other, stdin="@ann hello from beta\n")
        self.assertIn("hello from beta", self.sends()[0])

    def ref(self, n):
        return f"{next((self.tmp / 'store/boards').glob('alpha*')).stem}#{n}"

    def reply(self, agent, *args, code=0):
        out = subprocess.run([sys.executable, str(MSG), "reply", *args], text=True,
                             capture_output=True, cwd=self.repo,
                             env={**self.env, "PASEO_AGENT_ID": agent})
        self.assertEqual(out.returncode, code, out.stdout + out.stderr)
        return out.stdout

    def test_a_reply_wakes_the_sender_and_the_group_catches_up_later(self):
        self.msg("s1", "join", "--name", "one")
        self.msg("s1", "send", "ann,bob", "ideas?")
        p = self.start_listener("s1", "one")
        self.assertIn("sent to @one\n", self.reply(self.A, self.ref(1), "use sqlite"))
        self.assertIn("use sqlite", p.communicate(timeout=5)[1])
        self.assertEqual(len(self.sends()), 2, "bob must not be woken by ann's reply")
        self.msg("s1", "reply", self.ref(1), "bob, agree?")
        to_ann, to_bob = self.sends()[2:]
        self.assertIn("use sqlite", to_bob)
        self.assertNotIn("use sqlite", to_ann)
        self.assertNotIn("ideas?", to_bob)

    def test_each_sees_the_others_answer_whoever_was_first(self):
        self.msg(None, "send", "ann,bob", "pick a fruit")
        self.reply(self.B, self.ref(1), "mango")
        self.reply(self.A, self.ref(1), "persimmon")
        self.msg(None, "reply", self.ref(1), "--all", "what did the other pick?")
        to_ann, to_bob = self.sends()[2:]
        self.assertIn("mango", to_ann)
        self.assertNotIn("persimmon", to_ann)
        self.assertIn("persimmon", to_bob)
        self.assertNotIn("mango", to_bob)

    def test_reply_all_wakes_the_group(self):
        self.msg("s1", "join", "--name", "one")
        self.msg("s1", "send", "ann,bob", "ideas?")
        out = self.reply(self.A, "--all", self.ref(1), "stop, I broke main", code=1)
        self.assertIn("sent to @bob", out)
        self.assertEqual(self.sends()[2].split("\n")[0], self.B)

    def test_group_replies_show_in_a_terminal_session_that_is_only_copied(self):
        for s, n in (("s1", "one"), ("s2", "two"), ("s3", "three")):
            self.msg(s, "join", "--name", n)
        self.msg("s1", "send", "two,ann", "ideas?", code=1)
        self.fire("s2", "UserPromptSubmit")
        self.reply(self.A, self.ref(1), "use sqlite", code=1)
        self.assertIn("use sqlite", self.fire("s2", "UserPromptSubmit")[1])
        self.assertNotIn("use sqlite", self.fire("s3", "UserPromptSubmit")[1])

    def test_reply_reaches_a_session_on_another_project(self):
        other = self.make_repo("beta")
        self.msg("s9", "join", "--name", "nine", cwd=other)
        self.msg("s9", "send", "ann", "hello", cwd=other)
        self.reply(self.A, self.ref(1), "hi nine", code=1)
        _, out, _ = self.fire("s9", "UserPromptSubmit")
        self.assertIn("hi nine", out)

    def test_messages_from_the_first_version_still_read(self):
        self.msg("s1", "join", "--name", "one")
        board = self.tmp / "store/boards" / (self.ref_board() + ".jsonl")
        board.write_text(json.dumps({"n": 1, "at": 1, "from": "old", "from_id": "cli-old",
                                     "to": "one", "to_id": "claude-s1", "text": "hey"}) + "\n")
        self.assertIn("@old -> @one: hey", self.fire("s1", "UserPromptSubmit")[1])

    def ref_board(self):
        rec = json.loads((self.tmp / "store/members/claude-s1.json").read_text())
        return rec["board"]

    def test_chat_talks_to_a_group_and_shows_replies_live(self):
        import pty
        import select
        pid, fd = pty.fork()
        if pid == 0:
            os.chdir(self.repo)
            os.execvpe(sys.executable, [sys.executable, str(MSG), "chat"], self.env)
        seen = ""

        def until(text="", ready=None):
            """Read until text shows. macOS line editing blocks if nobody reads."""
            nonlocal seen
            ready = ready or (lambda: text in seen)
            end = time.time() + 8
            while not ready() and time.time() < end:
                if select.select([fd], [], [], 0.1)[0]:
                    try:
                        seen += os.read(fd, 65536).decode()
                    except OSError:
                        break
            self.assertIn(text, seen)

        until("nobody yet> ")
        self.assertRegex(seen, r"Here:\s+@ann +paseo, idle")
        os.write(fd, b"@ann @bob which db?\n")
        until("@ann, @bob> ")
        self.assertEqual(len(self.sends()), 2)
        self.assertIn("in chat", self.msg("s1", "who"))
        self.reply(self.A, self.ref(1), "sqlite")
        until("@ann -> @")
        until("sqlite")
        os.write(fd, b"and why?\n")
        until(ready=lambda: len(self.sends()) == 4)
        self.assertEqual(len(self.sends()), 4, seen)
        self.assertIn("sqlite", self.sends()[3])      # bob gets ann's answer too
        self.assertEqual(seen.count("which db?"), 1, seen)
        os.write(fd, b"/quit\n")
        until(ready=lambda: os.waitpid(pid, os.WNOHANG)[0])
        os.close(fd)


class Json(Base):
    """What the Paseo panel in app/agent-chat relies on."""
    A, B = "11111111-a", "22222222-b"

    def setUp(self):
        super().setUp()
        self.beta = self.make_repo("beta")
        self.team(bob="idle")

    def team(self, bob):
        (self.tmp / "agents.json").write_text(json.dumps([
            {"id": i, "name": n, "status": s, "provider": "claude/x", "cwd": str(c)}
            for i, n, s, c in ((self.A, "Ann", "idle", self.repo),
                               (self.B, "Bob", bob, self.repo),
                               ("33333333-c", "Cy", "running", self.beta))]))

    def json(self, *args, who=None, code=0, stdin=None):
        out = subprocess.run([sys.executable, str(MSG), *args, "--json"], text=True,
                             capture_output=True, cwd=self.repo, input=stdin,
                             env={**self.env, **self.who_env(who)})
        self.assertEqual(out.returncode, code, out.stdout + out.stderr)
        return json.loads(out.stdout)

    def board(self, name="alpha"):
        return next(r["board"] for r in self.json("who", "--all")
                    if r["board"].startswith(name))

    def answer(self, agent, ref, text, *flags):
        out = subprocess.run([sys.executable, str(MSG), "reply", *flags, ref, text],
                             env={**self.env, "PASEO_AGENT_ID": agent}, cwd=self.repo,
                             text=True, capture_output=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def sent(self):
        f = self.tmp / "sent"
        return (f.read_text() if f.exists() else "").split("send\n")[1:]

    def unread(self):
        return {b["project"]: b["unread"] for b in self.json("boards")["boards"]}

    def test_who_says_what_each_is_doing(self):
        self.msg("s1", "join", "--name", "one")
        self.team(bob="closed")
        doing = {r["name"]: r["doing"] for r in self.json("who", "--all")}
        self.assertEqual({k: doing[k] for k in ("ann", "bob", "cy", "one")},
                         {"ann": "idle", "bob": "closed", "cy": "running",
                          "one": "not listening"})
        self.start_listener("s1", "one")
        self.assertIn("listening", [r["doing"] for r in self.json("who")])

    def test_send_names_the_woken_and_the_missed_and_is_from_the_person(self):
        self.msg("s1", "join", "--name", "one")
        out = self.json("send", "ann,one", "-", code=1, stdin="$(boom) `x`\nline 2")
        self.assertEqual(out["woken"], ["@ann"])
        self.assertIn("@one is not listening", out["missed"][0])
        self.assertEqual(out["message"]["from_id"], "person-sam")
        self.assertIn("$(boom) `x`\nline 2", self.sent()[0])
        self.assertEqual(self.json("read")["messages"][-1]["text"], "$(boom) `x`\nline 2")

    def test_names_at_the_start_win_over_the_picked_ones(self):
        out = self.json("send", "--as-chat", self.B, "-", stdin="@ann which db?")
        self.assertEqual((out["message"]["to"], out["message"]["text"]), (["ann"], "which db?"))
        out = self.json("send", "--as-chat", "", "-", stdin="@all hi")
        self.assertEqual(out["message"]["to"], ["ann", "bob"])
        out = self.json("send", "--as-chat", self.B, "-", stdin="mail me @ann")
        self.assertEqual(out["message"]["to"], ["bob"])
        self.assertIn("say who", self.json("send", "--as-chat", "", "-", stdin="hi",
                                           code=2)["error"])
        self.assertIn("empty", self.json("send", "--as-chat", "", "-", stdin="@ann",
                                         code=2)["error"])

    def test_a_group_conversation_carries_on(self):
        first = self.json("send", "--as-chat", "ann,bob", "ideas?")
        self.answer(self.A, f"{first['board']}#1", "sqlite")
        again = self.json("send", "--as-chat", "bob,ann", "agree?")
        self.assertEqual(again["message"]["thread"], 1)
        self.assertIn("sqlite", self.sent()[3 if self.sent()[3].startswith(self.B) else 2])
        self.assertNotIn("thread", self.json("send", "--as-chat", "ann", "you?")["message"])

    def test_closed_agents_are_named_and_only_the_confirmed_reopen(self):
        self.team(bob="closed")
        out = self.json("send", "ann,bob", "hi", code=2)
        self.assertEqual(out["closed"], [{"id": self.B, "name": "bob"}])
        self.json("send", "--reopen-only", self.A, "bob", "hi", code=2)
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.json("boards")["boards"], [])
        self.json("send", "--reopen-only", self.B, "bob", "hi")
        self.assertEqual(len(self.sent()), 1)

    def test_board_picks_the_project(self):
        beta = self.board("beta")
        self.assertEqual({r["board"] for r in self.json("who", "--board", beta)}, {beta})
        out = self.json("send", "--as-chat", "--board", beta, "", "-", stdin="@all hi")
        self.assertEqual((out["board"], out["message"]["to"]), (beta, ["cy"]))
        self.assertEqual(self.json("read", "--board", beta)["messages"][0]["text"], "hi")
        self.assertIn("not a board", self.json("read", "--board", "../x-aaaaaa", code=2)["error"])

    def test_unread_replies_are_counted_per_board_until_read(self):
        alpha, beta = self.board(), self.board("beta")
        self.json("send", "ann", "a?")
        self.json("send", "cy", "b?")
        self.answer(self.A, f"{alpha}#1", "yes")
        self.answer("33333333-c", f"{beta}#1", "no")
        self.msg("agent", "post", "a note is not a reply")
        self.assertEqual(self.unread(), {"alpha": 1, "beta": 1})
        self.assertTrue(self.json("read", "--board", beta, "--peek")["messages"][-1]["new"])
        self.assertEqual(self.unread(), {"alpha": 1, "beta": 1})
        self.assertTrue(self.json("read", "--board", beta)["messages"][-1]["new"])
        self.assertEqual(self.unread(), {"alpha": 1, "beta": 0})
        self.assertFalse(self.json("read", "--board", beta)["messages"][-1]["new"])
        # The terminal chat reads alpha, and moves home to beta and back.
        self.msg(None, "chat", stdin="/quit\n")
        self.msg(None, "chat", cwd=self.beta, stdin="/quit\n")
        self.assertEqual(self.unread(), {"alpha": 0, "beta": 0})

    def test_read_says_whether_there_is_more(self):
        for i in range(1, 6):
            self.msg(None, "post", f"p{i}")
        page = self.json("read", "-n", "2")
        self.assertEqual(([m["n"] for m in page["messages"]], page["more"]), ([4, 5], True))
        self.assertFalse(self.json("read", "-n", "5")["more"])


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
