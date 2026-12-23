import { useRpc } from "@getpaseo/plugin/client";
import { ScrollView } from "@getpaseo/plugin/client/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { AppState, Pressable, Text, View } from "react-native";
import { type Message, readRpc } from "../shared/rpc";
import { size, type Theme } from "./parts";
import { chat } from "./store";

const PAGE = 50;

/** Why a sent message woke nobody, by board#n. The boards do not record it. */
export const missedBy = new Map<string, string[]>();

/** One project's messages. Give it `key={board}`: its state belongs to one board. */
export function Messages({ theme, board }: { theme: Theme; board: string }) {
  const read = useRpc(readRpc);
  const cache = useQueryClient();
  const { showing } = chat.use();
  const [count, setCount] = useState(PAGE);
  const [fresh] = useState(() => new Set<number>()); // stays marked while the board is open
  const page = useQuery({
    queryKey: ["agent-chat", "read", board, count],
    // Read only counts when Mike can see it.
    queryFn: () => read({ board, count, mark: showing && AppState.currentState === "active" }),
    placeholderData: keepPreviousData,
    retry: false,
  });
  for (const m of page.data?.messages ?? []) if (m.new) fresh.add(m.n);

  useEffect(() => {
    if (showing) void cache.invalidateQueries({ queryKey: ["agent-chat", "read"] });
  }, [cache, showing]);
  useEffect(() => {
    const back = AppState.addEventListener("change", (state) => {
      if (state === "active") void cache.invalidateQueries({ queryKey: ["agent-chat", "read"] });
    });
    return () => back.remove();
  }, [cache]);

  // Follow new messages unless he scrolled up; hold still when older ones load above.
  const list = useRef<any>(null);
  const at = useRef({ y: 0, height: 0, view: 0, atEnd: true, older: false, settling: false, last: 0 });
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  /** A phone applies a new size after telling us, and animates it with the keyboard: go again. */
  function toEnd() {
    const go = () => {
      if (at.current.settling) list.current?.scrollToEnd({ animated: false });
    };
    at.current.settling = true;
    go();
    requestAnimationFrame(go);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      go();
      at.current.settling = false;
    }, 350);
  }

  if (page.error) {
    return (
      <Text selectable style={{ flex: 1, padding: 16, color: theme.colors.statusDanger }}>
        {page.error.message}
      </Text>
    );
  }
  const messages = page.data?.messages ?? [];
  return (
    <ScrollView
      ref={list}
      style={{ flex: 1 }}
      contentContainerStyle={{ padding: 16, gap: 14 }}
      scrollEventThrottle={50}
      keyboardShouldPersistTaps="handled"
      keyboardDismissMode="on-drag"
      onLayout={(e) => {
        at.current.view = e.nativeEvent.layout.height;
        if (at.current.atEnd) toEnd();
      }}
      onScrollBeginDrag={() => {
        at.current.settling = false;
      }}
      onScroll={({ nativeEvent: e }) => {
        at.current.y = e.contentOffset.y;
        if (at.current.settling) return; // the list changed size; he did not scroll
        at.current.atEnd =
          e.contentOffset.y + e.layoutMeasurement.height > e.contentSize.height - 60;
      }}
      onContentSizeChange={(_w, height) => {
        const was = at.current;
        const last = messages.at(-1);
        // What he just sent is worth seeing, wherever he had scrolled to.
        if (last && last.n > was.last && last.from_id === page.data?.you.id) was.atEnd = true;
        was.last = last?.n ?? 0;
        if (was.older) {
          list.current?.scrollTo({ y: was.y + height - was.height, animated: false });
          was.older = false;
        } else if (was.atEnd) {
          toEnd();
        }
        was.height = height;
      }}
    >
      {page.data?.more && (
        <Pressable
          accessibilityRole="button"
          disabled={page.isFetching}
          onPress={() => {
            at.current.older = true;
            setCount(count + PAGE);
          }}
        >
          <Text style={{ textAlign: "center", color: theme.colors.accent, fontSize: size(theme, "sm") }}>
            Show earlier messages
          </Text>
        </Pressable>
      )}
      {messages.map((m) => (
        <Row
          key={m.n}
          theme={theme}
          message={m}
          mine={m.from_id === page.data?.you.id}
          fresh={fresh.has(m.n)}
          missed={missedBy.get(`${board}#${m.n}`)}
        />
      ))}
      {page.data && messages.length === 0 && (
        <Text style={{ color: theme.colors.foregroundMuted }}>No messages on this project yet.</Text>
      )}
    </ScrollView>
  );
}

function when(at: number): string {
  const d = new Date(at * 1000);
  const time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === new Date().toDateString()
    ? time
    : `${d.toLocaleDateString([], { month: "short", day: "numeric" })} ${time}`;
}

function Row(props: {
  theme: Theme;
  message: Message;
  mine: boolean;
  fresh: boolean;
  missed?: string[];
}) {
  const { theme, message: m, mine, fresh, missed } = props;
  const { colors } = theme;
  const muted = { color: colors.foregroundMuted, fontSize: size(theme, "sm") };
  return (
    <View
      style={{
        gap: 3,
        paddingLeft: 10,
        borderLeftWidth: 2,
        borderLeftColor: fresh ? colors.accent : mine ? colors.border : "transparent",
      }}
    >
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6, alignItems: "baseline" }}>
        <Text style={{ fontWeight: "600", color: colors.foreground, fontSize: size(theme, "base") }}>
          {mine ? "You" : `@${m.from}`}
        </Text>
        <Text style={muted}>
          {m.to?.length ? `to ${m.to.map((t) => `@${t}`).join(", ")}` : "note to the project"}
        </Text>
        <Text style={muted}>{when(m.at)}</Text>
        {fresh && <Text style={{ ...muted, color: colors.accent }}>new</Text>}
      </View>
      {/* Plain text on purpose: agents write this, and Markdown could load images or hide links. */}
      <Text
        selectable
        style={{ color: colors.foreground, fontSize: theme.fontSize?.content ?? 14, lineHeight: 21 }}
      >
        {m.text}
      </Text>
      {missed?.map((why) => (
        <Text key={why} selectable style={{ color: colors.statusWarning, fontSize: size(theme, "sm") }}>
          Stored, but not woken: {why}
        </Text>
      ))}
    </View>
  );
}
