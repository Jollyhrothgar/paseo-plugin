import { spawn } from "node:child_process";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";

const SCRIPT = "skills/msg/scripts/msg.py";
/** An option this panel needs; an older msg.py does not have it. */
const NEEDS = "--reopen-only";
/** Set in an agent's environment. Mike is speaking here, never an agent. */
const AGENT_VARS = ["PASEO_AGENT_ID", "CLAUDE_CODE_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID"];

export interface Output {
  code: number | null;
  out: string;
  err: string;
}

export function run(cmd: string, args: string[], input = "", timeout = 30_000): Promise<Output> {
  const env = { ...process.env };
  for (const name of AGENT_VARS) delete env[name];
  return new Promise((resolve, reject) => {
    // An argument list and stdin: no shell ever sees the text.
    const child = spawn(cmd, args, { env, cwd: homedir(), timeout });
    const out: Buffer[] = [];
    const err: Buffer[] = [];
    child.stdout.on("data", (d) => out.push(d));
    child.stderr.on("data", (d) => err.push(d));
    child.stdin.on("error", () => {});
    child.on("error", reject);
    child.on("close", (code) =>
      resolve({ code, out: Buffer.concat(out).toString(), err: Buffer.concat(err).toString() }),
    );
    child.stdin.end(input);
  });
}

function readJson(file: string): any {
  try {
    return JSON.parse(readFileSync(file, "utf8"));
  } catch {
    return null;
  }
}

/** Where this plugin runs from. Paseo does not tell it, but lists it. */
async function ownFolders(): Promise<string[]> {
  const bundled = "/Applications/Paseo.app/Contents/Resources/bin/paseo";
  for (const cli of [process.env.PASEO_CLI, "paseo", bundled]) {
    if (!cli) continue;
    try {
      const { code, out } = await run(cli, ["plugin", "ls", "--json"]);
      if (code !== 0) continue;
      return (JSON.parse(out) as { path?: string }[]).flatMap(({ path: dir }) =>
        dir && readJson(path.join(dir, "paseo-plugin.json"))?.id === "agent-chat" ? [dir] : [],
      );
    } catch {
      // not there, or not a CLI: try the next one
    }
  }
  return [];
}

/** Folders of the installed Claude Code plugin called "paseo", then marketplace checkouts. */
export function claudeFolders(
  home = process.env.CLAUDE_CONFIG_DIR || path.join(homedir(), ".claude"),
): string[] {
  const installed = readJson(path.join(home, "plugins/installed_plugins.json"))?.plugins ?? {};
  const found = Object.entries<any>(installed)
    .filter(([id]) => id.startsWith("paseo@"))
    .flatMap(([, entries]) => (Array.isArray(entries) ? entries : [entries]))
    .flatMap((e) => (typeof e?.installPath === "string" ? [e.installPath] : []));
  const shops = path.join(home, "plugins/marketplaces");
  if (existsSync(shops)) found.push(...readdirSync(shops).map((d) => path.join(shops, d)));
  return found;
}

export function pickScript(folders: string[]): string {
  const there = folders.map((d) => path.join(d, SCRIPT)).filter((f) => existsSync(f));
  const good = there.find((f) => readFileSync(f, "utf8").includes(NEEDS));
  if (good) return good;
  throw new Error(
    there.length
      ? `The message board script is too old for this panel: ${there[0]}. ` +
          "Update the Claude Code plugin with `claude plugin update`, or this repo with `git pull`."
      : "Cannot find msg.py, the message board script. Install this panel from a checkout of " +
          "the paseo-plugin repo, or install the Claude Code plugin: " +
          "`claude plugin marketplace add Jollyhrothgar/paseo-plugin`, then " +
          "`claude plugin install paseo@paseo-plugin`.",
  );
}

let script: Promise<string> | null = null;

async function findScript(): Promise<string> {
  const known = await script?.catch(() => null);
  if (known && existsSync(known)) return known;
  script = ownFolders().then((own) =>
    pickScript([...own.map((d) => path.resolve(d, "../..")), ...claudeFolders()]),
  );
  return script;
}

async function msg(args: string[], input?: string, timeout?: number): Promise<any> {
  const file = await findScript();
  let result: Output;
  try {
    result = await run("python3", [file, ...args], input, timeout);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") {
      throw new Error("Cannot find python3, which the message boards need. Install Python 3.");
    }
    throw error;
  }
  try {
    return JSON.parse(result.out);
  } catch {
    throw new Error(
      `msg.py ${args[0]} failed: ${result.err.trim().split("\n").pop() || `exit ${result.code}`}`,
    );
  }
}

async function ask(args: string[]): Promise<any> {
  const answer = await msg(args);
  if (answer.error) throw new Error(answer.error);
  return answer;
}

export const boards = () => ask(["boards", "--json"]);

export const agents = async () => ({
  // People are not someone to message from here.
  agents: (await ask(["who", "--all", "--json"])).filter((a: any) => a.kind !== "person"),
});

export const read = (q: { board: string; count: number; mark: boolean }) =>
  ask(["read", "--json", `--board=${q.board}`, "-n", String(q.count), ...(q.mark ? [] : ["--peek"])]);

export async function send(q: { board: string; to: string[]; text: string; reopen: string[] }) {
  const args = ["send", "--json", "--as-chat", `--board=${q.board}`];
  if (q.reopen.length) args.push(`--reopen-only=${q.reopen.join(",")}`);
  // Each closed or busy recipient can take Paseo a while.
  const answer = await msg([...args, "--", q.to.join(","), "-"], q.text, 300_000);
  return { sent: !answer.error, ...answer };
}

/** What has been written and what Mike has read, in a form that is cheap to compare. */
export function snapshot(home: string): string {
  const parts: string[] = [];
  const list = (dir: string) => {
    try {
      return readdirSync(path.join(home, dir)).sort();
    } catch {
      return [];
    }
  };
  for (const f of list("boards")) {
    parts.push(`${f}:${statSync(path.join(home, "boards", f), { throwIfNoEntry: false })?.size}`);
  }
  for (const f of list("members").filter((name) => /^person-.*\.json$/.test(name))) {
    const me = readJson(path.join(home, "members", f));
    parts.push(JSON.stringify([me?.board, me?.cursor, me?.cursors]));
  }
  return parts.join("\n");
}

/** Calls `changed` whenever the boards do, whoever wrote to them. */
export async function watch(changed: () => void, every = 700): Promise<() => void> {
  const { home } = await boards();
  let last = snapshot(home);
  const timer = setInterval(() => {
    const now = snapshot(home);
    if (now === last) return;
    last = now;
    changed();
  }, every);
  return () => clearInterval(timer);
}
