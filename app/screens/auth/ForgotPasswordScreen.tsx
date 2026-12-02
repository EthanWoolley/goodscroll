import React, { useState } from "react";
import { api } from "../../api/client";
import { Button, ErrorText, Field, Gap, Screen, T } from "../../components/ui";
import { useAction } from "../../lib/useAsync";
import { useNav, useParams } from "../../navigation";
import { useSession } from "../../store/session";

export default function ForgotPasswordScreen() {
  const nav = useNav();
  const params = useParams<"ForgotPassword">();
  const adoptToken = useSession((s) => s.adoptToken);
  const [email, setEmail] = useState(params?.email ?? "");
  const [sent, setSent] = useState(false);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, setError, run } = useAction();

  const send = () => void run(async () => {
    await api.requestReset(email.trim());
    setSent(true);
  });

  const confirm = () => {
    if (password.length < 8) {
      setError("Use at least 8 characters for your password.");
      return;
    }
    void run(async () => {
      const { token, user } = await api.confirmReset(email.trim(), code.trim(), password);
      await adoptToken(token, user);
    });
  };

  return (
    <Screen title="Reset password" onBack={() => nav.goBack()}>
      {!sent ? (
        <>
          <T muted style={{ marginBottom: 24 }}>
            Enter your email and we'll send you a 6-digit code.
          </T>
          <Field
            label="Email"
            value={email}
            onChangeText={setEmail}
            autoCapitalize="none"
            keyboardType="email-address"
            inputMode="email"
            onSubmitEditing={send}
          />
          <ErrorText message={error} />
          <Gap />
          <Button title="Send code" onPress={send} loading={busy} disabled={!email.trim()} />
        </>
      ) : (
        <>
          <T muted style={{ marginBottom: 24 }}>
            If {email.trim()} has an account, a code is on its way. It lasts 15 minutes.
          </T>
          <Field label="Code" value={code} onChangeText={setCode} keyboardType="number-pad" inputMode="numeric" maxLength={6} autoComplete="one-time-code" />
          <Field label="New password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="new-password" hint="At least 8 characters." />
          <ErrorText message={error} />
          <Gap />
          <Button title="Set new password" onPress={confirm} loading={busy} disabled={code.trim().length < 6 || !password} />
          <Gap size={8} />
          <Button title="Send a new code" variant="ghost" onPress={() => { setSent(false); setCode(""); }} />
        </>
      )}
    </Screen>
  );
}
