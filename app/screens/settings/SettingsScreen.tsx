import React from "react";
import Constants from "expo-constants";
import { API_URL, legalUrls } from "../../api/client";
import { Row, Screen, Section, T } from "../../components/ui";
import { confirm } from "../../lib/confirm";
import { openLink } from "../../lib/links";
import { useNav } from "../../navigation";
import { useSession } from "../../store/session";
import { maskKey } from "../onboarding/AiSetupScreen";
import { space } from "../../theme";

export default function SettingsScreen() {
  const nav = useNav();
  const user = useSession((s) => s.user);
  const apiKey = useSession((s) => s.apiKey);
  const signOut = useSession((s) => s.signOut);

  const out = async () => {
    if (await confirm("Sign out?", "Your Anthropic key is removed from this device too.", "Sign out")) await signOut();
  };

  return (
    <Screen title="Settings">
      <Section title="Account">
        <Row title={user?.email ?? ""} subtitle="Signed in" />
        <Row title="Change password" onPress={() => nav.navigate("ChangePassword")} />
        <Row title="Sign out" onPress={() => void out()} />
      </Section>

      <Section title="Claude">
        <Row
          title="Anthropic key and data sharing"
          subtitle={`${apiKey ? `Key ${maskKey(apiKey)}` : "No key on this device"} · sharing ${user?.ai_consent ? "on" : "off"}`}
          onPress={() => nav.navigate("AiSetup", { fromSettings: true })}
        />
      </Section>

      <Section title="Feed">
        <Row title="Interests" subtitle="Topics for Wikipedia cards" onPress={() => nav.navigate("Interests", { fromSettings: true })} />
        <Row title="RSS feeds" subtitle="Articles from blogs and news sites" onPress={() => nav.navigate("Feeds")} />
      </Section>

      <Section title="About">
        <Row title="Privacy policy" onPress={() => void openLink(legalUrls.privacy)} />
        <Row title="Terms" onPress={() => void openLink(legalUrls.terms)} />
      </Section>

      <Section title="Danger zone">
        <Row title="Delete account" danger onPress={() => nav.navigate("DeleteAccount")} />
      </Section>

      <T size={11} muted style={{ textAlign: "center", marginTop: space.md }}>
        GoodScroll {Constants.expoConfig?.version ?? ""} · {API_URL.replace(/^https?:\/\//, "")}
      </T>
    </Screen>
  );
}
