import type { PluginScreenProps } from "@getpaseo/plugin/client";
import { Text, View } from "react-native";

export type Theme = PluginScreenProps["theme"];

export const size = (theme: Theme, key: "sm" | "base" | "lg") =>
  theme.fontSize?.[key] ?? { sm: 12, base: 14, lg: 16 }[key];

/** How many unread replies. */
export function Count({ theme, n }: { theme: Theme; n: number }) {
  return (
    <View
      accessibilityLabel={`${n} unread`}
      style={{
        minWidth: 18,
        paddingHorizontal: 5,
        borderRadius: 9,
        alignItems: "center",
        backgroundColor: theme.colors.accent,
      }}
    >
      <Text style={{ color: theme.colors.accentForeground, fontSize: size(theme, "sm") }}>{n}</Text>
    </View>
  );
}
