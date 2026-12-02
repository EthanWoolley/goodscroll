import React, { useState } from "react";
import { View } from "react-native";
import { api } from "../../api/client";
import { Button, ErrorText, Field, Gap, Loading, Notice, Screen, T } from "../../components/ui";
import { confirm } from "../../lib/confirm";
import { useAction, useLoad } from "../../lib/useAsync";
import { useNav, useParams } from "../../navigation";
import { colors, space } from "../../theme";

export default function ContextScreen() {
  const nav = useNav();
  const { projectId } = useParams<"Context">();
  const { data, setData, loading, error } = useLoad(() => api.context(projectId), [projectId]);
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const action = useAction();

  const startEdit = () => {
    setText(data?.context ?? "");
    setEditing(true);
  };
  const save = () =>
    void action.run(async () => {
      setData(await api.saveContext(projectId, text));
      setEditing(false);
    });
  const reset = async () => {
    if (await confirm("Go back to your answers?", "Your edits are discarded and Claude works from your answers again.", "Reset")) {
      await action.run(async () => setData(await api.resetContext(projectId)));
    }
  };

  return (
    <Screen
      title="Context"
      onBack={() => nav.goBack()}
      right={!editing && data ? <Button title="Edit" small variant="secondary" onPress={startEdit} /> : undefined}
    >
      {loading ? (
        <Loading />
      ) : editing ? (
        <>
          <T muted size={13} style={{ marginBottom: space.md }}>
            Edit freely. Claude uses this text instead of your answers until you reset it.
          </T>
          <Field label="Context" value={text} onChangeText={setText} multiline style={{ minHeight: 320 }} />
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Button title="Cancel" variant="secondary" onPress={() => setEditing(false)} style={{ flex: 1 }} />
            <Button title="Save" onPress={save} loading={action.busy} style={{ flex: 1 }} />
          </View>
        </>
      ) : (
        <>
          <T muted size={13} style={{ marginBottom: space.md }}>
            This is what Claude reads when it decides what to ask next and when it writes the document.
          </T>
          {data?.is_override ? (
            <Notice action="Reset" onAction={() => void reset()}>
              You've edited this. New answers are saved but not shown here until you reset.
            </Notice>
          ) : null}
          <View style={{ borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface, padding: space.md }}>
            <T selectable size={14}>
              {data?.context?.trim() ? data.context : "Nothing yet. Answer a few questions or add a note."}
            </T>
          </View>
        </>
      )}
      <ErrorText message={error ?? action.error} />
      <Gap />
    </Screen>
  );
}
