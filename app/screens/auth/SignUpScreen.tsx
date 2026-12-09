import React, { useState } from "react";
import { Button, Checkbox, ErrorText, Field, Gap, Screen, T } from "../../components/ui";
import { legalUrls } from "../../api/client";
import { openLink } from "../../lib/links";
import { useAction } from "../../lib/useAsync";
import { useNav } from "../../navigation";
import { useSession } from "../../store/session";

export default function SignUpScreen() {
  const nav = useNav();
  const signUp = useSession((s) => s.signUp);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [agreed, setAgreed] = useState(false);
  const { busy, error, setError, run } = useAction();

  const submit = () => {
    if (password.length < 8) {
      setError("Use at least 8 characters for your password.");
      return;
    }
    void run(() => signUp(email.trim(), password));
  };

  return (
    <Screen title="Create an account" onBack={() => nav.goBack()}>
      <Field
        label="Email"
        value={email}
        onChangeText={setEmail}
        autoCapitalize="none"
        keyboardType="email-address"
        autoComplete="email"
        inputMode="email"
      />
      <Field
        label="Password"
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        autoComplete="new-password"
        textContentType="newPassword"
        hint="At least 8 characters."
      />
      <Checkbox checked={agreed} onToggle={() => setAgreed(!agreed)}>
        <T size={13}>I agree to the terms and privacy policy.</T>
      </Checkbox>
      <Gap size={4} />
      <Button title="Read the terms" variant="ghost" small onPress={() => openLink(legalUrls.terms)} style={{ alignSelf: "flex-start" }} />
      <Button title="Read the privacy policy" variant="ghost" small onPress={() => openLink(legalUrls.privacy)} style={{ alignSelf: "flex-start" }} />
      <ErrorText message={error} />
      <Gap />
      <Button
        title="Create account"
        onPress={submit}
        loading={busy}
        disabled={!email.trim() || !password || !agreed}
      />
    </Screen>
  );
}
