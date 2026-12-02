import React, { useState } from "react";
import { api } from "../../api/client";
import { Button, ErrorText, Field, Gap, Screen, T } from "../../components/ui";
import { useAction } from "../../lib/useAsync";
import { useNav } from "../../navigation";
import { useSession } from "../../store/session";
import { space } from "../../theme";

export default function DeleteAccountScreen() {
  const nav = useNav();
  const forget = useSession((s) => s.forget);
  const [password, setPassword] = useState("");
  const { busy, error, run } = useAction();

  const submit = () =>
    void run(async () => {
      await api.deleteAccount(password);
      await forget();
    });

  return (
    <Screen title="Delete account" onBack={() => nav.goBack()}>
      <T style={{ marginBottom: space.md }}>
        This deletes your account and everything in it: projects, cards, answers, documents, saved
        items, interests and feeds. It can't be undone.
      </T>
      <T muted size={13} style={{ marginBottom: space.lg }}>
        Your Anthropic key is removed from this device. Requests already sent to Anthropic fall
        under Anthropic's own retention policy.
      </T>
      <Field label="Password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="current-password" />
      <ErrorText message={error} />
      <Gap />
      <Button title="Delete my account" variant="danger" onPress={submit} loading={busy} disabled={!password} />
    </Screen>
  );
}
