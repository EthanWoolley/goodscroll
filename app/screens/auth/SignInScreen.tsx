import React, { useState } from "react";
import { View } from "react-native";
import { Button, ErrorText, Field, Gap, Screen, T } from "../../components/ui";
import { useAction } from "../../lib/useAsync";
import { useNav } from "../../navigation";
import { useSession } from "../../store/session";

export default function SignInScreen() {
  const nav = useNav();
  const signIn = useSession((s) => s.signIn);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, run } = useAction();

  const submit = () => {
    if (!email.trim() || !password) return;
    void run(() => signIn(email.trim(), password));
  };

  return (
    <Screen>
      <Gap size={48} />
      <T size={28} bold>
        GoodScroll
      </T>
      <T muted style={{ marginTop: 8, marginBottom: 32 }}>
        A feed that moves your projects forward.
      </T>
      <Field
        label="Email"
        value={email}
        onChangeText={setEmail}
        autoCapitalize="none"
        keyboardType="email-address"
        autoComplete="email"
        textContentType="emailAddress"
        inputMode="email"
      />
      <Field
        label="Password"
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        autoComplete="current-password"
        textContentType="password"
        onSubmitEditing={submit}
      />
      <ErrorText message={error} />
      <Gap />
      <Button title="Sign in" onPress={submit} loading={busy} disabled={!email.trim() || !password} />
      <Gap size={8} />
      <Button title="Create an account" variant="secondary" onPress={() => nav.navigate("SignUp")} />
      <View style={{ alignItems: "center", marginTop: 16 }}>
        <Button
          title="Forgot password?"
          variant="ghost"
          small
          onPress={() => nav.navigate("ForgotPassword", { email: email.trim() || undefined })}
        />
      </View>
    </Screen>
  );
}
