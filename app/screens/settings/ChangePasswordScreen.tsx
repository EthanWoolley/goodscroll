import React, { useState } from "react";
import { api } from "../../api/client";
import { Button, ErrorText, Field, Gap, Screen, T } from "../../components/ui";
import { useAction } from "../../lib/useAsync";
import { useNav } from "../../navigation";

export default function ChangePasswordScreen() {
  const nav = useNav();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [done, setDone] = useState(false);
  const { busy, error, setError, run } = useAction();

  const submit = () => {
    if (next.length < 8) {
      setError("Use at least 8 characters for your new password.");
      return;
    }
    void run(async () => {
      await api.changePassword(current, next);
      setDone(true);
      setCurrent("");
      setNext("");
    });
  };

  return (
    <Screen title="Change password" onBack={() => nav.goBack()}>
      <Field label="Current password" value={current} onChangeText={setCurrent} secureTextEntry autoComplete="current-password" />
      <Field label="New password" value={next} onChangeText={setNext} secureTextEntry autoComplete="new-password" hint="At least 8 characters. Other devices will be signed out." />
      <ErrorText message={error} />
      {done ? <T>Password changed. Other devices have been signed out.</T> : null}
      <Gap />
      <Button title="Change password" onPress={submit} loading={busy} disabled={!current || !next} />
    </Screen>
  );
}
