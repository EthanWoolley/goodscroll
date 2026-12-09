/**
 * The Anthropic key and the consent to send project data to Anthropic.
 * Shown during onboarding and from Settings ("Anthropic key").
 */
import React, { useState } from "react";
import { Platform, View } from "react-native";
import { api } from "../../api/client";
import { Button, Checkbox, ErrorText, Field, Gap, Notice, Screen, Section, T } from "../../components/ui";
import { confirm } from "../../lib/confirm";
import { openLink } from "../../lib/links";
import { useAction } from "../../lib/useAsync";
import { useNav, useParams } from "../../navigation";
import { useSession } from "../../store/session";
import { space } from "../../theme";

const CONSOLE_URL = "https://console.anthropic.com/settings/keys";

export function maskKey(key: string) {
  return key.length > 12 ? `${key.slice(0, 7)}…${key.slice(-4)}` : "••••";
}

export default function AiSetupScreen() {
  const nav = useNav();
  const fromSettings = !!useParams<"AiSetup">()?.fromSettings;
  const user = useSession((s) => s.user);
  const savedKey = useSession((s) => s.apiKey);
  const saveApiKey = useSession((s) => s.saveApiKey);
  const updateUser = useSession((s) => s.updateUser);
  const [consent, setConsent] = useState(!!user?.ai_consent);
  const [key, setKey] = useState("");
  const [editing, setEditing] = useState(!savedKey);
  const { busy, error, run } = useAction();
  const [done, setDone] = useState<string | null>(null);

  const finish = () => (fromSettings ? nav.goBack() : nav.navigate("Interests"));

  const save = () =>
    void run(async () => {
      setDone(null);
      if (key.trim()) {
        await api.checkKey(key.trim());
        await saveApiKey(key.trim());
        setKey("");
        setEditing(false);
      }
      if (consent !== user?.ai_consent) await updateUser({ ai_consent: consent });
      if (fromSettings) setDone("Saved.");
      else finish();
    });

  const removeKey = async () => {
    if (await confirm("Remove key?", "AI features stop working on this device until you add a key again.", "Remove")) {
      await saveApiKey(null);
      setEditing(true);
    }
  };

  const canSave = consent && (key.trim().length > 0 || (!!savedKey && !editing));

  return (
    <Screen title={fromSettings ? "Anthropic key" : "Connect Claude"} onBack={() => nav.goBack()}>
      <T muted style={{ marginBottom: space.lg }}>
        GoodScroll uses Claude, made by Anthropic, to write questions, flashcards and documents. You
        use your own Anthropic API key, so you pay Anthropic directly for what you use. You can
        set a spending limit in the Anthropic Console.
      </T>

      <Section title="Data sharing">
        <Checkbox checked={consent} onToggle={() => setConsent(!consent)}>
          <T size={14}>
            Send my project details, answers and notes to Anthropic so Claude can generate my
            cards.
          </T>
          <T size={12} muted style={{ marginTop: 4 }}>
            By default Anthropic doesn't train its models on API data. You can turn this off at
            any time; AI features stop until you turn it back on.
          </T>
        </Checkbox>
      </Section>

      <Section title="API key">
        {savedKey && !editing ? (
          <View style={{ gap: space.sm }}>
            <T>Key on this device: {maskKey(savedKey)}</T>
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Button title="Replace" variant="secondary" small onPress={() => setEditing(true)} />
              <Button title="Remove" variant="danger" small onPress={() => void removeKey()} />
            </View>
          </View>
        ) : (
          <>
            <Field
              label="Anthropic API key"
              value={key}
              onChangeText={setKey}
              placeholder="sk-ant-…"
              autoCapitalize="none"
              secureTextEntry
              hint={
                Platform.OS === "web"
                  ? "Stored in this browser only. GoodScroll's servers never save it."
                  : "Stored in this device's keychain. GoodScroll's servers never save it."
              }
            />
            <Button title="Get a key from Anthropic" variant="ghost" small onPress={() => openLink(CONSOLE_URL)} style={{ alignSelf: "flex-start" }} />
          </>
        )}
      </Section>

      {!consent && savedKey ? (
        <Notice>AI features are off until you agree to data sharing.</Notice>
      ) : null}
      <ErrorText message={error} />
      {done ? <T style={{ marginTop: space.sm }}>{done}</T> : null}
      <Gap />
      <Button
        title={key.trim() ? "Check key and save" : "Save"}
        onPress={save}
        loading={busy}
        disabled={fromSettings ? !(key.trim() || consent !== user?.ai_consent) || (!!key.trim() && !consent) : !canSave}
      />
      {!fromSettings ? (
        <>
          <Gap size={8} />
          <Button title="Skip for now" variant="ghost" onPress={finish} />
          <T size={12} muted style={{ textAlign: "center" }}>
            Without a key you still get Wikipedia and RSS, but no project cards.
          </T>
        </>
      ) : null}
    </Screen>
  );
}
