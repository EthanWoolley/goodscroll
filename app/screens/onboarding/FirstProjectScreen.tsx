import React from "react";
import { Button, ErrorText, Gap, Notice, Screen, T } from "../../components/ui";
import { useAction } from "../../lib/useAsync";
import { useNav } from "../../navigation";
import { useSession } from "../../store/session";
import { space } from "../../theme";

export default function FirstProjectScreen() {
  const nav = useNav();
  const apiKey = useSession((s) => s.apiKey);
  const consent = useSession((s) => !!s.user?.ai_consent);
  const updateUser = useSession((s) => s.updateUser);
  const { busy, error, run } = useAction();
  const ready = !!apiKey && consent;

  return (
    <Screen title="Your first project" onBack={() => nav.goBack()}>
      <T muted style={{ marginBottom: space.lg }}>
        A project is anything you're making or learning: a website, a garden, a language, a
        business plan. GoodScroll asks questions until it understands it, then writes it up.
      </T>
      {!ready ? (
        <Notice action="Add key" onAction={() => nav.navigate("AiSetup")}>
          Projects need your Anthropic key and data-sharing consent.
        </Notice>
      ) : null}
      <Button title="Start a project" onPress={() => nav.navigate("ProjectForm")} disabled={!ready} />
      <Gap size={8} />
      <Button
        title="Skip for now"
        variant="ghost"
        loading={busy}
        onPress={() => void run(() => updateUser({ onboarded: true }))}
      />
      <ErrorText message={error} />
    </Screen>
  );
}
