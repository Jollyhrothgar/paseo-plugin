import assert from "node:assert/strict";
import { test } from "node:test";
import { projects, suggest, typedName } from "./compose.ts";

const agent = (name: string, board: string | null, doing = "idle") => ({
  id: `agent-${name}`,
  key: name,
  name,
  kind: "agent",
  board,
  project: board ?? "(folder is gone)",
  doing,
  closed: doing === "closed",
  about: "",
});

const team = [
  agent("ann", "alpha"),
  agent("bob", "alpha", "closed"),
  agent("cy", "alpha", "running"),
  agent("anna", "beta"),
  agent("old", null, "closed"),
];

test("a name is being typed only at the start of a message", () => {
  assert.deepEqual(typedName("@an"), { before: "", part: "an" });
  assert.deepEqual(typedName("@ann, @B"), { before: "@ann, ", part: "b" });
  assert.equal(typedName("@ann hello"), null);
  assert.equal(typedName("mail me@"), null);
});

test("names from this project are offered first, closed ones last", () => {
  assert.deepEqual(suggest("", team, "alpha"), ["all", "cy", "ann", "anna", "bob", "old"]);
  assert.deepEqual(suggest("an", team, "beta"), ["anna", "ann"]);
});

test("projects with someone to talk to come first, working agents on top", () => {
  const list = projects(team, [{ board: "gamma", project: "gamma", unread: 2 }]);
  assert.deepEqual(list.map((p) => p.name), ["alpha", "beta", "gamma", "(folder is gone)"]);
  assert.deepEqual(list[0].open.map((a) => a.name), ["cy", "ann"]);
  assert.deepEqual(list[0].closed.map((a) => a.name), ["bob"]);
  assert.equal(list[2].unread, 2);
});
