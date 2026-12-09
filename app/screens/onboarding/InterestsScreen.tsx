import React, { useEffect, useState } from "react";
import { View } from "react-native";
import { api } from "../../api/client";
import { Button, Chip, ErrorText, Field, Gap, Loading, Screen, T } from "../../components/ui";
import { useAction, useLoad } from "../../lib/useAsync";
import { useNav, useParams } from "../../navigation";
import { space } from "../../theme";

export default function InterestsScreen() {
  const nav = useNav();
  const fromSettings = !!useParams<"Interests">()?.fromSettings;
  const { data, loading, error: loadError } = useLoad(() =>
    Promise.all([api.interestOptions(), api.interests()])
  );
  const [selected, setSelected] = useState<string[]>([]);
  const [custom, setCustom] = useState("");
  const { busy, error, run } = useAction();

  useEffect(() => {
    if (data) setSelected(data[1]);
  }, [data]);

  const options = data ? Array.from(new Set([...data[0], ...selected])) : [];
  const toggle = (o: string) =>
    setSelected((s) => (s.includes(o) ? s.filter((x) => x !== o) : [...s, o]));
  const addCustom = () => {
    const value = custom.trim();
    if (value && !selected.includes(value)) setSelected([...selected, value]);
    setCustom("");
  };

  const save = () =>
    void run(async () => {
      await api.setInterests(selected);
      if (fromSettings) nav.goBack();
      else nav.navigate("FirstProject");
    });

  return (
    <Screen title="Interests" onBack={() => nav.goBack()}>
      <T muted style={{ marginBottom: space.lg }}>
        Pick topics for Wikipedia cards between your questions. You'll be able to narrow them down
        from the feed.
      </T>
      {loading ? (
        <Loading />
      ) : (
        <>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm, marginBottom: space.lg }}>
            {options.map((o) => (
              <Chip key={o} label={o} selected={selected.includes(o)} onPress={() => toggle(o)} />
            ))}
          </View>
          <Field
            label="Something else"
            value={custom}
            onChangeText={setCustom}
            placeholder="e.g. Typography"
            onSubmitEditing={addCustom}
            returnKeyType="done"
          />
          <Button title="Add" variant="secondary" small onPress={addCustom} disabled={!custom.trim()} style={{ alignSelf: "flex-start" }} />
        </>
      )}
      <ErrorText message={loadError ?? error} />
      <Gap size={space.lg} />
      <Button title={fromSettings ? "Save" : "Continue"} onPress={save} loading={busy} disabled={loading} />
      {!fromSettings ? (
        <Button title="Skip" variant="ghost" onPress={() => nav.navigate("FirstProject")} style={{ marginTop: space.sm }} />
      ) : null}
    </Screen>
  );
}
