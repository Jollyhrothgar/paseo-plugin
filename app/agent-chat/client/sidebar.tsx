import type { PluginSidebarItemProps } from "@getpaseo/plugin/client";
import { SidebarRow } from "@getpaseo/plugin/client/ui";
import { useEffect } from "react";
import { Count } from "./parts";
import { useBoards } from "./data";
import { chat } from "./store";

export function ChatItem({ theme, currentScreen, openScreen }: PluginSidebarItemProps) {
  const showing = currentScreen?.screenId === "chat";
  useEffect(() => {
    chat.set({ showing });
    return () => chat.set({ showing: true });
  }, [showing]);
  const boards = useBoards();
  const unread = (boards.data?.boards ?? []).reduce((sum, b) => sum + b.unread, 0);
  return (
    <SidebarRow
      icon="MessagesSquare"
      active={showing}
      trailing={unread > 0 ? <Count theme={theme} n={unread} /> : undefined}
      onPress={() => openScreen({ screenId: "chat" })}
    />
  );
}
