/** Create a project, or edit one when `projectId` is given. */
import React, { useEffect, useState } from "react";
import { View } from "react-native";
import { api, type ProjectType } from "../../api/client";
import { Button, Chip, ErrorText, Field, Gap, Loading, Label, Screen, T } from "../../components/ui";
import { useAction, useLoad } from "../../lib/useAsync";
import { useNav, useParams } from "../../navigation";
import { useSession } from "../../store/session";
import { space } from "../../theme";

export default function ProjectFormScreen() {
  const nav = useNav();
  const projectId = useParams<"ProjectForm">()?.projectId;
  const editing = !!projectId;
  const user = useSession((s) => s.user);
  const updateUser = useSession((s) => s.updateUser);
  const existing = useLoad(() => (projectId ? api.project(projectId) : Promise.resolve(null)), [projectId]);

  const [type, setType] = useState<ProjectType>("creating");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [endGoal, setEndGoal] = useState("");
  const [deadline, setDeadline] = useState("");
  const [knownTasks, setKnownTasks] = useState("");
  const { busy, error, run } = useAction();

  useEffect(() => {
    const p = existing.data;
    if (!p) return;
    setType(p.project_type);
    setTitle(p.title);
    setDescription(p.description);
    setEndGoal(p.end_goal ?? "");
    setDeadline(p.deadline ?? "");
    setKnownTasks(p.known_tasks ?? "");
  }, [existing.data]);

  const learning = type === "learning";
  const valid = title.trim() && description.trim();

  const submit = () =>
    void run(async () => {
      const fields = {
        title: title.trim(),
        description: description.trim(),
        end_goal: endGoal.trim() || null,
        deadline: deadline.trim() || null,
        known_tasks: knownTasks.trim() || null,
      };
      if (projectId) {
        await api.updateProject(projectId, fields);
        nav.goBack();
        return;
      }
      const project = await api.createProject({ ...fields, project_type: type });
      if (!user?.onboarded) {
        // Finishing onboarding swaps in the main tabs; the feed shows progress.
        await updateUser({ onboarded: true });
        return;
      }
      nav.replace("ProjectDetail", { projectId: project.id });
    });

  if (editing && existing.loading) {
    return (
      <Screen title="Edit project" onBack={() => nav.goBack()} scroll={false}>
        <Loading />
      </Screen>
    );
  }

  return (
    <Screen title={editing ? "Edit project" : "New project"} onBack={() => nav.goBack()}>
      {!editing ? (
        <View style={{ marginBottom: space.lg }}>
          <Label>Type</Label>
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Chip label="Making something" selected={!learning} onPress={() => setType("creating")} />
            <Chip label="Learning something" selected={learning} onPress={() => setType("learning")} />
          </View>
          <T size={12} muted style={{ marginTop: space.sm }}>
            {learning
              ? "Questions find what you know; flashcards and explainers fill the gaps."
              : "Questions pin down what you're making, then it's written up as a brief."}
          </T>
        </View>
      ) : null}
      <Field label="Title" value={title} onChangeText={setTitle} placeholder={learning ? "e.g. Learn Spanish" : "e.g. Portfolio website"} maxLength={200} />
      <Field
        label={learning ? "What do you want to learn?" : "What is it?"}
        value={description}
        onChangeText={setDescription}
        multiline
        placeholder={learning ? "Where you're starting from and why" : "A few sentences on what you're making and who it's for"}
        maxLength={8000}
      />
      <Field label="End goal (optional)" value={endGoal} onChangeText={setEndGoal} placeholder={learning ? "e.g. Hold a 10-minute conversation" : "e.g. Live site with 5 case studies"} />
      <Field label="Deadline (optional)" value={deadline} onChangeText={setDeadline} placeholder="e.g. 31 March 2027" maxLength={40} />
      <Field
        label="Anything you already know needs doing? (optional)"
        value={knownTasks}
        onChangeText={setKnownTasks}
        multiline
        placeholder="Tasks or decisions you've already made"
      />
      <ErrorText message={existing.error ?? error} />
      <Gap />
      <Button title={editing ? "Save changes" : "Create project"} onPress={submit} loading={busy} disabled={!valid} />
      {!editing ? (
        <T size={12} muted style={{ textAlign: "center", marginTop: space.sm }}>
          Claude writes your first questions in the background. It takes about half a minute.
        </T>
      ) : null}
    </Screen>
  );
}
