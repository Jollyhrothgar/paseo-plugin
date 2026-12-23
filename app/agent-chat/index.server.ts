import type { PluginServerContext } from "@getpaseo/plugin/server";
import { agents, boards, read, send, watch } from "./server/msg";
import { agentsRpc, boardsRpc, changesSubscription, readRpc, sendRpc } from "./shared/rpc";

export default function contribute(server: PluginServerContext) {
  server.handle(boardsRpc, boards);
  server.handle(agentsRpc, agents);
  server.handle(readRpc, read);
  server.handle(sendRpc, send);
  server.handle(changesSubscription, (_input, { push }) => watch(() => void push({})));
  return () => {};
}
