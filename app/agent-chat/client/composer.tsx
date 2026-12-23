import { Icon, ScrollView, TextInput } from "@getpaseo/plugin/client/ui";
import { useRef, useState } from "react";
import { Platform, Pressable, Text, View } from "react-native";
import { suggest, typedName } from "../shared/compose";
import type { Agent } from "../shared/rpc";
import { size, type Theme } from "./parts";
import { growWithText } from "./web";

interface Props {
  theme: Theme;
  compact: boolean;
  agents: Agent[];
  board: string | null;
  to: Agent[];
  text: string;
  sending: boolean;
  error: string | null;
  onText(text: string): void;
  onRemove(agent: Agent): void;
  onSend(): void;
}

export function Composer(props: Props) {
  const { theme, compact, agents, board, to, text, sending, error, onText, onRemove, onSend } = props;
  const { colors } = theme;
  const input = useRef<any>(null);
  const [at, setAt] = useState(0);
  // Safari on a phone zooms the page into a box with smaller text.
  const fontSize = compact ? Math.max(16, size(theme, "base")) : size(theme, "base");
  const oneLine = Math.round(fontSize * 1.4) + 22;
  const typed = typedName(text);
  const offers = typed ? suggest(typed.part, agents, board) : [];
  const chosen = Math.min(at, offers.length - 1);
  const ready = !sending && text.trim() !== "" && (to.length > 0 || text.trimStart().startsWith("@"));

  function take(name: string) {
    onText(`${typed?.before ?? ""}@${name} `);
    setAt(0);
    input.current?.focus();
  }

  // Desktop and browser only: on a phone, return starts a new line and the button sends.
  function key(e: any) {
    if (Platform.OS !== "web") return;
    const { key: name, shiftKey, isComposing } = e.nativeEvent;
    if (isComposing || shiftKey) return;
    if (offers.length && (name === "ArrowDown" || name === "ArrowUp")) {
      e.preventDefault();
      setAt((chosen + (name === "ArrowDown" ? 1 : offers.length - 1)) % offers.length);
    } else if (offers.length && (name === "Tab" || name === "Enter")) {
      e.preventDefault();
      take(offers[chosen]);
    } else if (name === "Enter") {
      e.preventDefault();
      if (ready) onSend();
    }
  }

  return (
    <View style={{ padding: 12, gap: 8, borderTopWidth: 1, borderTopColor: colors.border }}>
      {offers.length > 0 && (
        <ScrollView
          keyboardShouldPersistTaps="always"
          style={{
            flexGrow: 0,
            maxHeight: compact ? 190 : undefined,
            borderRadius: 8,
            backgroundColor: colors.surface1,
          }}
          contentContainerStyle={{ padding: 4 }}
        >
          {offers.map((name, i) => (
            <Pressable
              key={name}
              accessibilityRole="button"
              onPress={() => take(name)}
              style={{
                flexDirection: "row",
                gap: 8,
                alignItems: "center",
                padding: compact ? 10 : 6,
                borderRadius: 6,
                backgroundColor: i === chosen ? colors.surface2 : undefined,
              }}
            >
              <Text style={{ color: colors.foreground, fontSize: size(theme, "base") }}>@{name}</Text>
              <Text style={{ color: colors.foregroundMuted, fontSize: size(theme, "sm") }}>
                {about(name, agents, board)}
              </Text>
            </Pressable>
          ))}
        </ScrollView>
      )}
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
        <Text style={{ color: colors.foregroundMuted, fontSize: size(theme, "sm") }}>
          {to.length ? "To" : "Pick agents, or start with @name or @all"}
        </Text>
        {to.map((a) => (
          <Pressable
            key={a.id}
            accessibilityRole="button"
            accessibilityLabel={`Remove @${a.name}`}
            onPress={() => onRemove(a)}
            style={{
              flexDirection: "row",
              alignItems: "center",
              gap: 4,
              paddingHorizontal: 8,
              paddingVertical: compact ? 6 : 2,
              borderRadius: 14,
              backgroundColor: colors.surface2,
            }}
          >
            <Text style={{ color: colors.foreground, fontSize: size(theme, "sm") }}>@{a.name}</Text>
            <Icon name="X" size={11} color={colors.foregroundMuted} />
          </Pressable>
        ))}
      </View>
      {error && (
        <Text selectable style={{ color: colors.statusDanger, fontSize: size(theme, "sm") }}>
          {error}
        </Text>
      )}
      <View style={{ flexDirection: "row", alignItems: "flex-end", gap: 8 }}>
        <TextInput
          ref={input}
          accessibilityLabel="Message"
          multiline
          value={text}
          onChangeText={(next) => {
            onText(next);
            setAt(0);
          }}
          onKeyPress={key}
          placeholder="Message"
          placeholderTextColor={colors.foregroundMuted}
          style={{
            flex: 1,
            minHeight: 40,
            // iOS keeps the old height when the text is cleared for him, as sending does.
            maxHeight: text === "" ? oneLine : compact ? 120 : 160,
            ...growWithText,
            padding: 10,
            borderRadius: 8,
            borderWidth: 1,
            borderColor: colors.border,
            backgroundColor: colors.surface1,
            color: colors.foreground,
            fontSize,
          }}
        />
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Send"
          accessibilityState={{ disabled: !ready }}
          disabled={!ready}
          onPress={onSend}
          style={{
            height: 40,
            paddingHorizontal: 14,
            justifyContent: "center",
            borderRadius: 8,
            backgroundColor: ready ? colors.accent : colors.surface2,
          }}
        >
          <Text
            style={{
              color: ready ? colors.accentForeground : colors.foregroundMuted,
              fontSize: size(theme, "base"),
            }}
          >
            {sending ? "Sending…" : "Send"}
          </Text>
        </Pressable>
      </View>
    </View>
  );
}

function about(name: string, agents: Agent[], board: string | null): string {
  if (name === "all") return "every open agent on this project";
  const a = agents.find((x) => x.name === name);
  return a ? (a.board === board ? a.doing : `${a.doing}, ${a.project}`) : "";
}
