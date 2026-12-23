import { defineRpc, defineSubscription } from "@getpaseo/plugin";
import { z } from "zod";

// The shapes that `msg.py --json` prints.
const message = z.object({
  n: z.number(),
  at: z.number(),
  from: z.string(),
  from_id: z.string(),
  to: z.array(z.string()).optional(),
  to_ids: z.array(z.string()).optional(),
  text: z.string(),
  new: z.boolean().optional(),
});
export type Message = z.infer<typeof message>;

const agent = z.object({
  id: z.string(),
  key: z.string(),
  name: z.string(),
  kind: z.string(),
  board: z.string().nullable(),
  project: z.string(),
  doing: z.string(),
  closed: z.boolean(),
  about: z.string(),
});
export type Agent = z.infer<typeof agent>;

const board = z.object({ board: z.string(), project: z.string(), unread: z.number() });
export type Board = z.infer<typeof board>;

export const boardsRpc = defineRpc({
  name: "boards",
  input: z.object({}),
  output: z.object({ boards: z.array(board) }),
});

export const agentsRpc = defineRpc({
  name: "agents",
  input: z.object({}),
  output: z.object({ agents: z.array(agent) }),
});

export const readRpc = defineRpc({
  name: "read",
  input: z.object({ board: z.string(), count: z.number().int().positive(), mark: z.boolean() }),
  output: z.object({
    you: z.object({ id: z.string(), name: z.string() }),
    more: z.boolean(),
    messages: z.array(message),
  }),
});

export const sendRpc = defineRpc({
  name: "send",
  input: z.object({
    board: z.string(),
    /** Agent keys. Names that start the text win over them. */
    to: z.array(z.string()),
    text: z.string(),
    /** Closed agents Mike agreed to start again. */
    reopen: z.array(z.string()),
  }),
  output: z.union([
    z.object({
      sent: z.literal(true),
      board: z.string(),
      message,
      woken: z.array(z.string()),
      missed: z.array(z.string()),
    }),
    z.object({
      sent: z.literal(false),
      error: z.string(),
      closed: z.array(z.object({ id: z.string(), name: z.string() })),
    }),
  ]),
});

/** Fires when a board got a message, or something was read elsewhere. */
export const changesSubscription = defineSubscription({
  name: "changes",
  input: z.object({}),
  event: z.object({}),
});
