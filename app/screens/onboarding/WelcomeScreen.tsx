import React from "react";
import { View } from "react-native";
import { Button, Gap, Screen, T } from "../../components/ui";
import { colors, space } from "../../theme";
import { useNav } from "../../navigation";

const POINTS = [
  ["Projects", "Tell GoodScroll what you're making or learning. It asks you sharp questions, one card at a time."],
  ["Context", "Every answer builds a picture of the project. When it has enough, it writes it up for you."],
  ["Reading", "Between questions: flashcards, short explainers, Wikipedia and your RSS feeds."],
];

export default function WelcomeScreen() {
  const nav = useNav();
  return (
    <Screen>
      <Gap size={32} />
      <T size={26} bold>
        Welcome to GoodScroll
      </T>
      <T muted style={{ marginTop: space.sm, marginBottom: space.xl }}>
        Scroll time that moves something forward.
      </T>
      {POINTS.map(([title, body]) => (
        <View key={title} style={{ borderLeftWidth: 1, borderLeftColor: colors.border, paddingLeft: space.md, marginBottom: space.lg }}>
          <T bold>{title}</T>
          <T muted size={14}>
            {body}
          </T>
        </View>
      ))}
      <Gap />
      <Button title="Set up" onPress={() => nav.navigate("AiSetup")} />
    </Screen>
  );
}
