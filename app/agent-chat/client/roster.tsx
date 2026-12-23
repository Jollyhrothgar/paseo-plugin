import { Icon, ScrollView } from "@getpaseo/plugin/client/ui";
import { useState } from "react";
import { Pressable, Text, View } from "react-native";
import type { Project } from "../shared/compose";
import type { Agent } from "../shared/rpc";
import { Count, size, type Theme } from "./parts";

interface Props {
  theme: Theme;
  /** On a phone: taller rows, for fingers. */
  compact: boolean;
  projects: Project[];
  board: string | null;
  picked: string[];
  onOpen(board: string): void;
  onPick(agent: Agent): void;
}

export function Roster({ theme, compact, projects, board, picked, onOpen, onPick }: Props) {
  const [quiet, setQuiet] = useState(false);
  const awake = (p: Project) => p.open.length > 0 || p.unread > 0 || p.board === board;
  const rest = projects.filter((p) => !awake(p));
  const show = (p: Project) => (
    <ProjectGroup
      key={p.board ?? "gone"}
      {...{ theme, compact, board, picked, onOpen, onPick }}
      project={p}
    />
  );
  return (
    <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 8, gap: 12 }}>
      {projects.filter(awake).map(show)}
      {rest.length > 0 && (
        <Fold
          {...{ theme, compact }}
          open={quiet}
          label={`${rest.length} ${rest.length === 1 ? "project" : "projects"} with nobody open`}
          onPress={() => setQuiet(!quiet)}
        />
      )}
      {quiet && rest.map(show)}
    </ScrollView>
  );
}

function ProjectGroup({
  theme,
  compact,
  project: p,
  board,
  picked,
  onOpen,
  onPick,
}: Omit<Props, "projects"> & { project: Project }) {
  const [showClosed, setShowClosed] = useState(false);
  const row = (a: Agent) => (
    <AgentRow
      key={a.id}
      {...{ theme, compact }}
      agent={a}
      on={picked.includes(a.id)}
      onPress={() => onPick(a)}
    />
  );
  return (
    <View>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`Open ${p.name}`}
        disabled={!p.board}
        onPress={() => p.board && onOpen(p.board)}
        style={{
          flexDirection: "row",
          alignItems: "center",
          gap: 6,
          padding: compact ? 10 : 6,
          borderRadius: 6,
          backgroundColor: p.board && p.board === board ? theme.colors.surface2 : undefined,
        }}
      >
        <Text
          numberOfLines={1}
          style={{
            flex: 1,
            fontWeight: "600",
            color: theme.colors.foreground,
            fontSize: size(theme, "base"),
          }}
        >
          {p.name}
        </Text>
        {p.unread > 0 && <Count theme={theme} n={p.unread} />}
      </Pressable>
      {p.open.map(row)}
      {p.closed.length > 0 && (
        <Fold
          {...{ theme, compact }}
          open={showClosed}
          label={`${p.closed.length} closed`}
          onPress={() => setShowClosed(!showClosed)}
        />
      )}
      {showClosed && p.closed.map(row)}
    </View>
  );
}

function Fold(props: { theme: Theme; compact: boolean; open: boolean; label: string; onPress(): void }) {
  const { theme, compact, open, label, onPress } = props;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ expanded: open }}
      onPress={onPress}
      style={{ flexDirection: "row", alignItems: "center", gap: 4, padding: compact ? 12 : 6 }}
    >
      <Icon
        name={open ? "ChevronDown" : "ChevronRight"}
        size={14}
        color={theme.colors.foregroundMuted}
      />
      <Text style={{ color: theme.colors.foregroundMuted, fontSize: size(theme, "sm") }}>{label}</Text>
    </Pressable>
  );
}

function AgentRow(props: { theme: Theme; compact: boolean; agent: Agent; on: boolean; onPress(): void }) {
  const { theme, compact, agent, on, onPress } = props;
  const { colors } = theme;
  const dot =
    agent.doing === "running"
      ? colors.statusSuccess
      : agent.doing === "error"
        ? colors.statusDanger
        : agent.closed || agent.doing === "not listening"
          ? colors.border
          : colors.foregroundMuted;
  return (
    <Pressable
      accessibilityRole="checkbox"
      accessibilityState={{ checked: on }}
      accessibilityLabel={`@${agent.name}, ${agent.doing}`}
      onPress={onPress}
      style={{
        flexDirection: "row",
        alignItems: "center",
        gap: 8,
        paddingVertical: compact ? 11 : 5,
        paddingHorizontal: 8,
        borderRadius: 6,
        backgroundColor: on ? colors.surface2 : undefined,
      }}
    >
      {on ? (
        <Icon name="Check" size={12} color={colors.accent} />
      ) : (
        <View style={{ width: 8, height: 8, margin: 2, borderRadius: 4, backgroundColor: dot }} />
      )}
      <Text
        numberOfLines={1}
        style={{
          flex: 1,
          color: agent.closed ? colors.foregroundMuted : colors.foreground,
          fontSize: size(theme, "base"),
        }}
      >
        @{agent.name}
      </Text>
      <Text style={{ color: colors.foregroundMuted, fontSize: size(theme, "sm") }}>{agent.doing}</Text>
    </Pressable>
  );
}
