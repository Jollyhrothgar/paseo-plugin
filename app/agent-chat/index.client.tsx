import type { PluginClientContext } from "@getpaseo/plugin/client";
import { ChatScreen } from "./client/chat";
import { ChatItem } from "./client/sidebar";

export default function contribute(client: PluginClientContext) {
  client.addScreen({ id: "chat", title: "Agent chat", Component: ChatScreen });
  client.addSidebarHeaderItem({ id: "chat", title: "Agent chat", Component: ChatItem });
  client.addCommandCenterItem({
    id: "open-chat",
    title: "Open agent chat",
    icon: "MessagesSquare",
    context: "global",
    onSelect: ({ openScreen }) => openScreen({ screenId: "chat" }),
  });
  return () => {};
}
