// The server side against the real msg.py, a scratch store and a fake `paseo`.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";

const tmp = realpathSync(mkdtempSync(path.join(tmpdir(), "agent-chat-")));
const plugin = path.resolve(import.meta.dirname, "..");
const repo = path.join(tmp, "alpha");
execFileSync("git", ["init", "-q", "-b", "main", repo]);

const write = (name: string, value: unknown) =>
  writeFileSync(path.join(tmp, name), JSON.stringify(value));
const team = (bob: string) =>
  write("agents.json", [
    { id: "11111111-a", name: "Ann", status: "idle", provider: "claude/x", cwd: repo },
    { id: "22222222-b", name: "Bob", status: bob, provider: "claude/x", cwd: repo },
  ]);
team("closed");
write("plugins.json", [{ id: "other-name", path: plugin }]);
mkdirSync(path.join(tmp, "bin"));
const fake = path.join(tmp, "bin/paseo");
writeFileSync(
  fake,
  `#!/bin/sh
case "$1" in
  plugin) cat "${tmp}/plugins.json";;
  ls) cat "${tmp}/agents.json";;
  send) printf '%s\\n' "$@" >> "${tmp}/sent";;
esac
`,
);
chmodSync(fake, 0o755);
Object.assign(process.env, {
  PATH: `${tmp}/bin:${process.env.PATH}`,
  HOME: tmp,
  PASEO_CLI: fake,
  PASEO_HOME: path.join(tmp, "paseo"),
  PASEO_MSG_HOME: path.join(tmp, "store"),
  PASEO_AGENT_ID: "99999999-z", // as when an agent's shell started the daemon
  CLAUDE_CODE_SESSION_ID: "s1",
  USER: "sam",
  LOGNAME: "sam",
});
delete process.env.CLAUDE_CONFIG_DIR;
const { agents, boards, claudeFolders, pickScript, read, send, watch } = await import("./msg.ts");

test("lists, sends as the person, and reads back; a change is noticed", async (t) => {
  const [ann, bob] = (await agents()).agents;
  assert.deepEqual([ann.name, ann.doing, bob.closed], ["ann", "idle", true]);

  let changes = 0;
  t.after(await watch(() => changes++, 20));
  const settle = () => new Promise((r) => setTimeout(r, 200));
  const text = "$(touch pwned) `x` \"q\" --reopen\nline 2";
  const sent = await send({ board: ann.board, to: [ann.key], text, reopen: [] });
  assert.equal(sent.sent, true);
  assert.deepEqual([sent.message.from_id, sent.woken], ["person-sam", ["@ann"]]);
  await settle();
  assert.ok(changes > 0);

  const page = await read({ board: ann.board, count: 10, mark: true });
  assert.deepEqual(page.messages.map((m: any) => m.text), [text]);
  assert.equal(page.you.id, "person-sam");
  await settle(); // the first read moved the cursor, which is a change
  const seen = changes;
  await read({ board: ann.board, count: 10, mark: true });
  await settle();
  assert.equal(changes, seen, "reading again must not look like a change");
  assert.equal(existsSync(path.join(tmp, "pwned")), false);
  assert.equal((await boards()).boards[0].unread, 0);
});

test("a closed agent is reopened only when it was confirmed", async () => {
  const bob = (await agents()).agents[1];
  const before = readFileSync(path.join(tmp, "sent"), "utf8");
  const ask = { board: bob.board, to: [bob.key], text: "hi" };
  const refused = await send({ ...ask, reopen: [] });
  assert.deepEqual([refused.sent, refused.closed], [false, [{ id: bob.key, name: "bob" }]]);
  assert.equal(readFileSync(path.join(tmp, "sent"), "utf8"), before);
  assert.equal((await send({ ...ask, reopen: [bob.key] })).sent, true);
});

test("a board that is not one is refused", async () => {
  await assert.rejects(read({ board: "../../x", count: 1, mark: false }), /not a board ID/);
});

test("msg.py is found in the installed Claude plugin, or its absence is explained", () => {
  const home = path.join(tmp, "claude");
  const at = path.join(home, "cache/paseo/1");
  mkdirSync(path.join(at, "skills/msg/scripts"), { recursive: true });
  mkdirSync(path.join(home, "plugins"), { recursive: true });
  writeFileSync(
    path.join(home, "plugins/installed_plugins.json"),
    JSON.stringify({ plugins: { "paseo@shop": [{ installPath: at }], "x@shop": [{ installPath: "/x" }] } }),
  );
  assert.deepEqual(claudeFolders(home), [at]);
  assert.throws(() => pickScript(claudeFolders(home)), /Cannot find msg.py/);
  const script = path.join(at, "skills/msg/scripts/msg.py");
  writeFileSync(script, "old");
  assert.throws(() => pickScript(claudeFolders(home)), /too old/);
  writeFileSync(script, '"--reopen-only"');
  assert.equal(pickScript(claudeFolders(home)), script);
});
