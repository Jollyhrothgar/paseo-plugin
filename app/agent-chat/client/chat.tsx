import { type PluginScreenProps, useRpc } from "@getpaseo/plugin/client";
import { Icon, Modal } from "@getpaseo/plugin/client/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Keyboard, Pressable, Text, View } from "react-native";
import { projects as group } from "../shared/compose";
import { type Agent, agentsRpc, sendRpc } from "../shared/rpc";
import { Composer } from "./composer";
import { useBoards } from "./data";
import { useKeyboardOverlap } from "./keyboard";
import { Messages, missedBy } from "./messages";
import { size } from "./parts";
import { Roster } from "./roster";
import { chat } from "./store";

export function ChatScreen({ theme, layout }: PluginScreenProps) {
  const { colors } = theme;
  const loadAgents = useRpc(agentsRpc);
  const send = useRpc(sendRpc);
  const cache = useQueryClient();
  const root = useRef<View>(null);
  const covered = useKeyboardOverlap(root);
  const boards = useBoards();
  const { board: chosen, picked, text, sending, error, showing } = chat.use();
  const roster = useQuery({
    queryKey: ["agent-chat", "agents"],
    queryFn: () => loadAgents({}),
    enabled: showing,
    refetchInterval: 10_000,
    retry: false,
  });
  const agents = roster.data?.agents ?? [];
  const projects = group(agents, boards.data?.boards ?? []);

  const [listing, setListing] = useState(false); // narrow windows show one side at a time
  const [closed, setClosed] = useState<{ id: string; name: string }[]>([]);

  const board = chosen ?? (roster.data ? projects.find((p) => p.board)?.board ?? null : null);
  const project = projects.find((p) => p.board === board);
  const to = picked.flatMap((id) => agents.find((a) => a.id === id) ?? []);

  function open(next: string) {
    chat.set({ board: next, picked: [], error: null });
    setListing(false);
  }

  function pick(agent: Agent) {
    const next = picked.includes(agent.id)
      ? picked.filter((id) => id !== agent.id)
      : [...picked, agent.id];
    // A message to one agent goes to its own project's board, so show that one.
    const only = next.length === 1 ? agents.find((a) => a.id === next[0]) : undefined;
    chat.set({ board: only?.board ?? board, picked: next, error: null });
  }

  async function submit(reopen: string[] = []) {
    if (!board || sending || !text.trim()) return;
    chat.set({ sending: true, error: null });
    try {
      const result = await send({ board, to: to.map((a) => a.key), text, reopen });
      if (result.sent) {
        if (result.missed.length) {
          missedBy.set(`${result.board}#${result.message.n}`, result.missed);
        }
        // The next message goes to the same agents.
        const written = chat.get().text; // he may have typed on while it was sent
        chat.set({
          text: written === text ? "" : written,
          board: result.board,
          picked: result.message.to_ids ?? [],
        });
      } else if (result.closed.length) {
        Keyboard.dismiss(); // the question comes up where the keyboard is
        setClosed(result.closed);
      } else {
        chat.set({ error: `Not sent: ${result.error}` });
      }
    } catch (failure) {
      const why = failure instanceof Error ? failure.message : String(failure);
      chat.set({
        error: `Could not confirm it was sent; look above before you send it again. ${why}`,
      });
    } finally {
      chat.set({ sending: false });
      void cache.invalidateQueries({ queryKey: ["agent-chat"] });
    }
  }

  const broken = boards.error ?? roster.error;
  if (broken) {
    return (
      <View style={{ flex: 1, padding: 24, gap: 12, backgroundColor: colors.surface0 }}>
        <Text style={{ color: colors.foreground, fontSize: size(theme, "lg") }}>
          The message boards are not available
        </Text>
        <Text selectable style={{ color: colors.foregroundMuted, fontSize: size(theme, "base") }}>
          {broken.message}
        </Text>
        <Pressable
          accessibilityRole="button"
          onPress={() => void cache.invalidateQueries({ queryKey: ["agent-chat"] })}
        >
          <Text style={{ color: colors.accent, fontSize: size(theme, "base") }}>Try again</Text>
        </Pressable>
      </View>
    );
  }

  const names = closed.map((a) => `@${a.name}`).join(", ");
  const showList = !layout.compact || listing || !board;
  const showChat = !layout.compact || !showList;
  return (
    <View
      ref={root}
      collapsable={false}
      style={{
        flex: 1,
        flexDirection: "row",
        paddingBottom: covered,
        backgroundColor: colors.surface0,
      }}
    >
      {showList && (
        <View
          style={{
            width: layout.compact ? "100%" : 290,
            borderRightWidth: layout.compact ? 0 : 1,
            borderRightColor: colors.border,
          }}
        >
          {roster.isPending ? (
            <Text style={{ padding: 16, color: colors.foregroundMuted }}>Looking for agents…</Text>
          ) : (
            <Roster
              {...{ theme, projects, board, picked }}
              compact={layout.compact}
              onOpen={open} onPick={pick} />
          )}
          {layout.compact && board && (
            <Pressable
              accessibilityRole="button"
              onPress={() => setListing(false)}
              style={{ padding: 14, alignItems: "center", backgroundColor: colors.accent }}
            >
              <Text style={{ color: colors.accentForeground, fontSize: size(theme, "base") }}>
                {to.length ? `Write to ${to.map((a) => `@${a.name}`).join(", ")}` : "Back to the chat"}
              </Text>
            </Pressable>
          )}
        </View>
      )}
      {showChat && (
        <View style={{ flex: 1, minWidth: 0 }}>
          <View
            style={{
              flexDirection: "row",
              alignItems: "center",
              gap: 10,
              padding: 12,
              borderBottomWidth: 1,
              borderBottomColor: colors.border,
            }}
          >
            {layout.compact && (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Show agents"
                hitSlop={14}
                onPress={() => setListing(true)}
              >
                <Icon name="Users" size={18} color={colors.foreground} />
              </Pressable>
            )}
            <Text
              numberOfLines={1}
              style={{ flex: 1, fontWeight: "600", color: colors.foreground, fontSize: size(theme, "lg") }}
            >
              {project?.name ?? "Pick a project"}
            </Text>
          </View>
          {board ? (
            <Messages key={board} theme={theme} board={board} />
          ) : (
            <View style={{ flex: 1 }} />
          )}
          <Composer
            {...{ theme, agents, board, to, text, sending, error }}
            compact={layout.compact}
            onText={(next) => chat.set({ text: next })}
            onRemove={pick}
            onSend={() => void submit()}
          />
        </View>
      )}
      <Modal
        title={closed.length === 1 ? `Reopen ${names}?` : "Reopen these agents?"}
        open={closed.length > 0}
        onOpenChange={(isOpen) => !isOpen && setClosed([])}
      >
        <Modal.Content>
          <Text style={{ color: colors.foreground, fontSize: size(theme, "base") }}>
            {names} {closed.length === 1 ? "is" : "are"} closed. Sending this starts{" "}
            {closed.length === 1 ? "it" : "them"} again with the old conversation. Nothing has been
            sent yet.
          </Text>
          <View style={{ flexDirection: "row", justifyContent: "flex-end", gap: 10 }}>
            <Pressable accessibilityRole="button" onPress={() => setClosed([])} style={{ padding: 10 }}>
              <Text style={{ color: colors.foreground, fontSize: size(theme, "base") }}>Cancel</Text>
            </Pressable>
            <Pressable
              accessibilityRole="button"
              onPress={() => {
                const ids = closed.map((a) => a.id);
                setClosed([]);
                void submit(ids);
              }}
              style={{ padding: 10, borderRadius: 6, backgroundColor: colors.accent }}
            >
              <Text style={{ color: colors.accentForeground, fontSize: size(theme, "base") }}>
                Reopen and send
              </Text>
            </Pressable>
          </View>
        </Modal.Content>
      </Modal>
    </View>
  );
}
