import React, { useCallback } from "react";
import { useFocusEffect } from "@react-navigation/native";
import { FlatList, Pressable, StyleSheet, View } from "react-native";
import { api, type Project } from "../../api/client";
import { Button, Empty, ErrorText, Loading, Screen, T } from "../../components/ui";
import { useServerEvent } from "../../lib/events";
import { useLoad } from "../../lib/useAsync";
import { useNav } from "../../navigation";
import { colors, space } from "../../theme";

export function statusText(p: Project): string {
  switch (p.status) {
    case "generating":
      return "Writing questions…";
    case "error":
      return "Needs attention";
    case "complete":
      return p.has_document ? "Written up" : "Ready to write up";
    default:
      return p.pending_cards ? `${p.pending_cards} card${p.pending_cards === 1 ? "" : "s"} waiting` : "Up to date";
  }
}

export default function ProjectsScreen() {
  const nav = useNav();
  const { data, loading, error, reload } = useLoad(() => api.projects());
  useFocusEffect(useCallback(() => void reload(true), [reload]));
  useServerEvent(["cards_ready", "project_complete", "project_updated", "document_ready"], () => void reload(true));

  return (
    <Screen
      title="Projects"
      scroll={false}
      padded={false}
      right={<Button title="New" small onPress={() => nav.navigate("ProjectForm")} />}
    >
      {loading && !data ? (
        <Loading />
      ) : !data?.length ? (
        <Empty
          title="No projects yet"
          body="Start one and GoodScroll will ask you questions about it in your feed."
          action="New project"
          onAction={() => nav.navigate("ProjectForm")}
        />
      ) : (
        <FlatList
          data={data}
          keyExtractor={(p) => p.id}
          contentContainerStyle={styles.list}
          ListHeaderComponent={<ErrorText message={error} />}
          renderItem={({ item: p }) => (
            <Pressable
              onPress={() => nav.navigate("ProjectDetail", { projectId: p.id })}
              accessibilityRole="button"
              accessibilityLabel={p.title}
              style={({ pressed }) => [styles.item, pressed && { opacity: 0.7 }]}
            >
              <View style={{ flex: 1 }}>
                <T bold numberOfLines={1}>
                  {p.title}
                </T>
                <T size={12} muted>
                  {p.project_type === "learning" ? "Learning" : "Making"} · {statusText(p)}
                </T>
              </View>
              {p.status === "error" ? <View style={styles.dotError} /> : p.pending_cards ? <View style={styles.dot} /> : null}
            </Pressable>
          )}
        />
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  list: { padding: space.md, maxWidth: 640, width: "100%", alignSelf: "center" },
  item: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    padding: space.md,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
    marginBottom: space.sm,
  },
  dot: { width: 8, height: 8, backgroundColor: colors.accent },
  dotError: { width: 8, height: 8, backgroundColor: colors.destructive },
});
