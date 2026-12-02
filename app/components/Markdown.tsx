/** Enough Markdown for generated documents: headings, lists, bold and paragraphs. */
import React from "react";
import { StyleSheet, Text, View } from "react-native";
import { colors, fontFamily, space } from "../theme";

function inline(text: string, key: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? (
      <Text key={`${key}-${i}`} style={styles.bold}>
        {part.slice(2, -2)}
      </Text>
    ) : (
      <Text key={`${key}-${i}`}>{part}</Text>
    )
  );
}

export default function Markdown({ source }: { source: string }) {
  const blocks: React.ReactNode[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length) {
      const k = `p${blocks.length}`;
      blocks.push(
        <Text key={k} style={styles.p} selectable>
          {inline(paragraph.join(" "), k)}
        </Text>
      );
      paragraph = [];
    }
  };
  source.split("\n").forEach((raw, i) => {
    const line = raw.trimEnd();
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
    const numbered = /^\s*(\d+)[.)]\s+(.*)$/.exec(line);
    if (!line.trim()) {
      flush();
    } else if (heading) {
      flush();
      const level = heading[1].length;
      blocks.push(
        <Text key={`h${i}`} style={[styles.h, level === 1 ? styles.h1 : level === 2 ? styles.h2 : styles.h3]} selectable>
          {inline(heading[2], `h${i}`)}
        </Text>
      );
    } else if (bullet || numbered) {
      flush();
      blocks.push(
        <View key={`l${i}`} style={styles.li}>
          <Text style={styles.marker}>{bullet ? "•" : `${numbered![1]}.`}</Text>
          <Text style={styles.liText} selectable>
            {inline(bullet ? bullet[1] : numbered![2], `l${i}`)}
          </Text>
        </View>
      );
    } else {
      paragraph.push(line.trim());
    }
  });
  flush();
  return <View>{blocks}</View>;
}

const base = { fontFamily, color: colors.textPrimary };
const styles = StyleSheet.create({
  p: { ...base, fontSize: 15, lineHeight: 23, marginBottom: space.md },
  bold: { fontWeight: "700" },
  h: { ...base, fontWeight: "700", marginTop: space.md, marginBottom: space.sm },
  h1: { fontSize: 24, lineHeight: 32 },
  h2: { fontSize: 19, lineHeight: 26 },
  h3: { fontSize: 16, lineHeight: 22 },
  li: { flexDirection: "row", gap: space.sm, marginBottom: space.xs, paddingLeft: space.xs },
  marker: { ...base, fontSize: 15, lineHeight: 23, color: colors.textSecondary, minWidth: 18 },
  liText: { ...base, fontSize: 15, lineHeight: 23, flex: 1 },
});
