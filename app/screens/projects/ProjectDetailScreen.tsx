import React, { useCallback, useState } from "react";
import { useFocusEffect } from "@react-navigation/native";
import { View } from "react-native";
import { api, ApiError } from "../../api/client";
import { Button, ErrorText, Field, Gap, Label, Loading, Notice, Row, Screen, Section, T } from "../../components/ui";
import { confirm } from "../../lib/confirm";
import { useServerEvent } from "../../lib/events";
import { useAction, useLoad } from "../../lib/useAsync";
import { useNav, useParams } from "../../navigation";
import { colors, space } from "../../theme";
import { statusText } from "./ProjectsScreen";

export default function ProjectDetailScreen() {
  const nav = useNav();
  const { projectId } = useParams<"ProjectDetail">();
  const { data: p, loading, error, reload, setData } = useLoad(() => api.project(projectId), [projectId]);
  const action = useAction();
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState("");
  const [flash, setFlash] = useState<string | null>(null);

  useFocusEffect(useCallback(() => void reload(true), [reload]));
  useServerEvent(["cards_ready", "project_complete", "project_updated", "document_ready"], (d) => {
    if (d.project_id === projectId) void reload(true);
  });

  const handleAiError = (err: unknown) => {
    if (err instanceof ApiError && (err.code === "anthropic_key_missing" || err.code === "ai_consent_required")) {
      nav.navigate("AiSetup", { fromSettings: true });
    }
    throw err;
  };

  const retry = () => void action.run(() => api.retryProject(projectId).then(setData).catch(handleAiError));
  const more = () => void action.run(() => api.moreQuestions(projectId).then(setData).catch(handleAiError));
  const saveNote = () =>
    void action.run(async () => {
      await api.addNote(projectId, note.trim());
      setNote("");
      setNoteOpen(false);
      setFlash("Note added to the project's context.");
      void reload(true);
    });
  const remove = async () => {
    if (!p) return;
    if (await confirm("Delete project?", `“${p.title}” and all its cards, answers and documents will be deleted. This can't be undone.`, "Delete")) {
      const ok = await action.run(() => api.deleteProject(projectId));
      if (ok) nav.goBack();
    }
  };

  if (loading && !p) {
    return (
      <Screen title="Project" onBack={() => nav.goBack()} scroll={false}>
        <Loading />
      </Screen>
    );
  }
  if (!p) {
    return (
      <Screen title="Project" onBack={() => nav.goBack()}>
        <ErrorText message={error ?? "Project not found."} />
      </Screen>
    );
  }

  return (
    <Screen
      title={p.title}
      onBack={() => nav.goBack()}
      right={<Button title="Edit" small variant="secondary" onPress={() => nav.navigate("ProjectForm", { projectId })} />}
    >
      <T size={12} muted style={{ marginBottom: space.md }}>
        {p.project_type === "learning" ? "LEARNING" : "MAKING"} · {statusText(p).toUpperCase()}
      </T>

      {p.status === "generating" ? (
        <View style={{ height: 120 }}>
          <Loading label="Claude is writing questions. They'll appear in your feed." />
        </View>
      ) : null}
      {p.status === "error" ? (
        <Notice tone="error" action="Retry" onAction={retry}>
          {p.last_error ?? "Something went wrong generating cards."}
        </Notice>
      ) : null}
      {p.status === "active" && p.pending_cards > 0 ? (
        <Button title={`Answer ${p.pending_cards} card${p.pending_cards === 1 ? "" : "s"}`} onPress={() => nav.navigate("ProjectCards", { projectId })} />
      ) : null}
      {p.status === "complete" ? (
        <>
          <Notice>
            {p.has_document
              ? "Claude has written this project up. You can keep answering to add detail."
              : "Claude knows enough to write this project up."}
          </Notice>
          <Button
            title={p.has_document ? "Open document" : "Write it up"}
            onPress={() => nav.navigate("Document", { projectId, write: !p.has_document })}
          />
          {p.pending_cards > 0 ? (
            <Button title="Review cards" variant="secondary" onPress={() => nav.navigate("ProjectCards", { projectId })} style={{ marginTop: space.sm }} />
          ) : null}
        </>
      ) : null}

      <ErrorText message={action.error} />
      {flash ? <T style={{ marginTop: space.sm }}>{flash}</T> : null}
      <Gap size={space.lg} />

      <Section title="About">
        <T selectable>{p.description}</T>
        {p.end_goal ? <T muted size={13} style={{ marginTop: space.sm }}>Goal: {p.end_goal}</T> : null}
        {p.deadline ? <T muted size={13}>Deadline: {p.deadline}</T> : null}
        <T muted size={13}>Answers so far: {p.answered_cards}</T>
      </Section>

      <Section title="Do more">
        {noteOpen ? (
          <View style={{ paddingVertical: space.sm }}>
            <Field label="Note" value={note} onChangeText={setNote} multiline placeholder="Anything Claude should know: a decision, a change of plan, a link" autoFocus />
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Button title="Cancel" variant="secondary" small onPress={() => setNoteOpen(false)} />
              <Button title="Add note" small onPress={saveNote} disabled={!note.trim()} loading={action.busy} />
            </View>
          </View>
        ) : (
          <Row title="Add a note" subtitle="Tell Claude something without waiting for a question" onPress={() => setNoteOpen(true)} />
        )}
        <Row
          title="Ask for more questions"
          subtitle="Start another round now"
          onPress={p.status === "generating" ? undefined : more}
        />
        <Row title="Context" subtitle="Everything Claude knows about this project" onPress={() => nav.navigate("Context", { projectId })} />
        <Row
          title="Document"
          subtitle={p.has_document ? "Read, share or rewrite" : "Write up the project from your answers"}
          onPress={() => nav.navigate("Document", { projectId })}
        />
      </Section>

      <Section>
        <Label>Danger zone</Label>
        <Row title="Delete project" danger onPress={() => void remove()} right={<T style={{ color: colors.destructive }}>›</T>} />
      </Section>
    </Screen>
  );
}
