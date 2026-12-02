import React, { useCallback } from "react";
import { useFocusEffect } from "@react-navigation/native";
import { FlatList, StyleSheet, View } from "react-native";
import { api, type SavedItem } from "../api/client";
import { Button, Empty, ErrorText, Loading, Screen, T } from "../components/ui";
import { openLink } from "../lib/links";
import { useAction, useLoad } from "../lib/useAsync";
import { useNav } from "../navigation";
import { colors, space } from "../theme";

const KIND: Record<string, string> = {
  question: "Question",
  snippet: "Explainer",
  rss: "Article",
  wikipedia: "Wikipedia",
};

export default function SavedScreen() {
  const nav = useNav();
  const { data, setData, loading, error, reload } = useLoad(() => api.saved());
  const action = useAction();
  useFocusEffect(useCallback(() => void reload(true), [reload]));

  const remove = (item: SavedItem) =>
    void action.run(async () => {
      await api.unsave(item.id);
      setData((data ?? []).filter((s) => s.id !== item.id));
    });

  return (
    <Screen title="Saved" scroll={false} padded={false}>
      {loading && !data ? (
        <Loading />
      ) : !data?.length ? (
        <Empty title="Nothing saved" body="Tap Save on any card to keep it here." />
      ) : (
        <FlatList
          data={data}
          keyExtractor={(s) => s.id}
          contentContainerStyle={styles.list}
          ListHeaderComponent={<ErrorText message={error ?? action.error} />}
          renderItem={({ item }) => (
            <View style={styles.item}>
              <T size={11} muted style={{ letterSpacing: 1 }}>
                {(KIND[item.item_type] ?? item.item_type).toUpperCase()}
                {item.project_title ? ` · ${item.project_title.toUpperCase()}` : ""}
              </T>
              <T bold style={{ marginTop: space.xs }} selectable>
                {item.title}
              </T>
              {item.body ? (
                <T muted size={13} numberOfLines={6} selectable style={{ marginTop: space.xs }}>
                  {item.body}
                </T>
              ) : null}
              <View style={styles.actions}>
                {item.url ? <Button title="Open" small variant="secondary" onPress={() => openLink(item.url!)} /> : null}
                {item.project_id ? (
                  <Button title="Project" small variant="secondary" onPress={() => nav.navigate("ProjectDetail", { projectId: item.project_id! })} />
                ) : null}
                <Button title="Remove" small variant="ghost" onPress={() => remove(item)} />
              </View>
            </View>
          )}
        />
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  list: { padding: space.md, maxWidth: 640, width: "100%", alignSelf: "center" },
  item: { borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface, padding: space.md, marginBottom: space.sm },
  actions: { flexDirection: "row", gap: space.sm, marginTop: space.md },
});
