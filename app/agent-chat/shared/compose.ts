import type { Agent } from "./rpc";

/** The @name being typed at the start of a message, where it picks who gets it. */
export function typedName(text: string): { before: string; part: string } | null {
  const found = /^((?:@[\w.-]+[,\s]+)*)@([\w.-]*)$/.exec(text);
  return found ? { before: found[1], part: found[2].toLowerCase() } : null;
}

const ORDER = ["running", "idle", "listening"];

export function byActivity(a: Agent, b: Agent): number {
  const rank = (x: Agent) => (x.closed ? 9 : (ORDER.indexOf(x.doing) + 1 || 5));
  return rank(a) - rank(b) || a.name.localeCompare(b.name);
}

/** Names to offer: this project's first, closed ones last. */
export function suggest(part: string, agents: Agent[], board: string | null): string[] {
  const names = agents
    .filter((a) => a.name.includes(part))
    .sort(
      (a, b) =>
        Number(a.closed) - Number(b.closed) ||
        Number(b.board === board) - Number(a.board === board) ||
        Number(b.name.startsWith(part)) - Number(a.name.startsWith(part)) ||
        byActivity(a, b),
    )
    .map((a) => a.name);
  return [...("all".startsWith(part) ? ["all"] : []), ...names].slice(0, 8);
}

export interface Project {
  /** Null when the folder these agents worked in is gone. */
  board: string | null;
  name: string;
  open: Agent[];
  closed: Agent[];
  unread: number;
}

/** Every project with agents or messages; those with someone to talk to first. */
export function projects(
  agents: Agent[],
  boards: { board: string; project: string; unread: number }[],
): Project[] {
  const all = new Map<string | null, Project>();
  const at = (board: string | null, name: string) => {
    let p = all.get(board);
    if (!p) all.set(board, (p = { board, name, open: [], closed: [], unread: 0 }));
    return p;
  };
  for (const b of boards) at(b.board, b.project).unread = b.unread;
  for (const a of [...agents].sort(byActivity)) {
    at(a.board, a.project)[a.closed ? "closed" : "open"].push(a);
  }
  return [...all.values()].sort(
    (a, b) =>
      Number(b.open.length > 0) - Number(a.open.length > 0) ||
      Number(a.board === null) - Number(b.board === null) ||
      a.name.localeCompare(b.name),
  );
}
