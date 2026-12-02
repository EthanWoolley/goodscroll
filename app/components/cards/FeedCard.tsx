/**
 * One full-height card for any feed item. The card never calls the API
 * itself: it reports what the user did through `onAction` and the screen
 * decides what to send and when to move on.
 */
import React, { useState } from "react";
import { Image, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import type { FeedItem, FlashcardRating } from "../../api/client";
import { openLink } from "../../lib/links";
import { colors, fontFamily, space } from "../../theme";
import Markdown from "../Markdown";
import { Button, Chip, T } from "../ui";

export type CardAction =
  | { kind: "answer"; answer: string }
  | { kind: "skip" }
  | { kind: "next" }
  | { kind: "rate"; rating: FlashcardRating }
  | { kind: "read" }
  | { kind: "interests"; selected: string[] }
  | { kind: "write_document" }
  | { kind: "dismiss_completion" }
  | { kind: "toggle_save" };

interface Props {
  item: FeedItem;
  onAction: (action: CardAction) => void;
  busy?: boolean;
  /** Hide the project name label (used inside a single project's view). */
  hideProject?: boolean;
}

export default function FeedCard({ item, onAction, busy, hideProject }: Props) {
  switch (item.source) {
    case "completion":
      return <CompletionCard item={item} onAction={onAction} busy={busy} />;
    case "snippet":
      return <SnippetCard item={item} onAction={onAction} busy={busy} hideProject={hideProject} />;
    case "rss":
      return <ArticleCard item={item} onAction={onAction} label={item.feed_source ?? "RSS"} body={item.summary} image={item.image_url} />;
    case "wikipedia":
      return (
        <ArticleCard
          item={item}
          onAction={onAction}
          label={item.source_term ? `Wikipedia · ${item.source_term}` : "Wikipedia"}
          body={item.extract}
          image={item.thumbnail_url}
        />
      );
    case "wikipedia_interest_question":
      return <InterestCard item={item} onAction={onAction} busy={busy} />;
    default:
      if (item.type === "flashcard")
        return <FlashcardCard item={item} onAction={onAction} busy={busy} hideProject={hideProject} />;
      if (item.type === "multiple_choice")
        return <ChoiceCard item={item} onAction={onAction} busy={busy} hideProject={hideProject} />;
      return <OpenCard item={item} onAction={onAction} busy={busy} hideProject={hideProject} />;
  }
}

// ---------------------------------------------------------------------------

function Frame({
  label,
  item,
  onAction,
  children,
  actions,
  canSave = true,
}: {
  label: string;
  item: FeedItem;
  onAction: (a: CardAction) => void;
  children: React.ReactNode;
  actions?: React.ReactNode;
  canSave?: boolean;
}) {
  return (
    <View style={styles.card} testID="feed-card">
      <View style={styles.top}>
        <Text style={styles.label} numberOfLines={1}>
          {label}
        </Text>
        {canSave ? (
          <Pressable
            onPress={() => onAction({ kind: "toggle_save" })}
            accessibilityRole="button"
            accessibilityLabel={item.saved ? "Unsave" : "Save"}
            hitSlop={10}
          >
            <Text style={[styles.save, item.saved && styles.saved]}>{item.saved ? "Saved" : "Save"}</Text>
          </Pressable>
        ) : null}
      </View>
      <ScrollView style={styles.body} contentContainerStyle={styles.bodyContent} keyboardShouldPersistTaps="handled">
        {children}
      </ScrollView>
      {actions ? <View style={styles.actions}>{actions}</View> : null}
    </View>
  );
}

function projectLabel(item: FeedItem, fallback: string, hide?: boolean) {
  return !hide && item.project_title ? item.project_title : fallback;
}

function ChoiceCard({ item, onAction, busy, hideProject }: Props) {
  const [selected, setSelected] = useState<string | null>(null);
  return (
    <Frame
      label={projectLabel(item, "Question", hideProject)}
      item={item}
      onAction={onAction}
      actions={
        <>
          <Button title="Skip" variant="secondary" onPress={() => onAction({ kind: "skip" })} disabled={busy} style={styles.flex} />
          <Button
            title="Answer"
            onPress={() => selected && onAction({ kind: "answer", answer: selected })}
            disabled={!selected}
            loading={busy}
            style={styles.flex}
          />
        </>
      }
    >
      <Text style={styles.question}>{item.question}</Text>
      <View style={styles.options}>
        {(item.options ?? []).map((opt) => (
          <Pressable
            key={opt}
            onPress={() => setSelected(opt)}
            accessibilityRole="radio"
            accessibilityState={{ checked: selected === opt }}
            accessibilityLabel={opt}
            style={[styles.option, selected === opt && styles.optionOn]}
          >
            <Text style={[styles.optionText, selected === opt && styles.optionTextOn]}>{opt}</Text>
          </Pressable>
        ))}
      </View>
    </Frame>
  );
}

function OpenCard({ item, onAction, busy, hideProject }: Props) {
  const [text, setText] = useState("");
  const ready = text.trim().length > 0;
  return (
    <Frame
      label={projectLabel(item, "Question", hideProject)}
      item={item}
      onAction={onAction}
      actions={
        <>
          <Button title="Skip" variant="secondary" onPress={() => onAction({ kind: "skip" })} disabled={busy} style={styles.flex} />
          <Button
            title="Answer"
            onPress={() => ready && onAction({ kind: "answer", answer: text.trim() })}
            disabled={!ready}
            loading={busy}
            style={styles.flex}
          />
        </>
      }
    >
      <Text style={styles.question}>{item.question}</Text>
      <TextInput
        value={text}
        onChangeText={setText}
        placeholder="Your answer"
        placeholderTextColor={colors.textSecondary}
        accessibilityLabel="Your answer"
        multiline
        style={styles.answerInput}
      />
    </Frame>
  );
}

function FlashcardCard({ item, onAction, busy, hideProject }: Props) {
  const [revealed, setRevealed] = useState(false);
  return (
    <Frame
      label={projectLabel(item, "Flashcard", hideProject) + (item.topic ? ` · ${item.topic}` : "")}
      item={item}
      onAction={onAction}
      actions={
        revealed ? (
          <>
            <Button title="Didn't know" variant="secondary" small onPress={() => onAction({ kind: "rate", rating: "didnt_know" })} disabled={busy} style={styles.flex} />
            <Button title="Partly" variant="secondary" small onPress={() => onAction({ kind: "rate", rating: "partly" })} disabled={busy} style={styles.flex} />
            <Button title="Knew it" small onPress={() => onAction({ kind: "rate", rating: "knew" })} disabled={busy} style={styles.flex} />
          </>
        ) : (
          <>
            <Button title="Next" variant="secondary" onPress={() => onAction({ kind: "next" })} style={styles.flex} />
            <Button title="Reveal" onPress={() => setRevealed(true)} style={styles.flex} />
          </>
        )
      }
    >
      <T muted size={12} style={{ marginBottom: space.sm }}>
        FLASHCARD
      </T>
      <Text style={styles.question}>{item.question}</Text>
      {revealed ? (
        <View style={styles.reveal}>
          <T selectable>{item.answer}</T>
          <T muted size={12} style={{ marginTop: space.md }}>
            How well did you know it?
          </T>
        </View>
      ) : null}
    </Frame>
  );
}

function SnippetCard({ item, onAction, busy, hideProject }: Props) {
  return (
    <Frame
      label={projectLabel(item, "To learn", hideProject) + (item.topic ? ` · ${item.topic}` : "")}
      item={item}
      onAction={onAction}
      actions={
        <>
          {item.url ? (
            <Button title="Source" variant="secondary" onPress={() => openLink(item.url!)} style={styles.flex} />
          ) : null}
          <Button title="Got it" onPress={() => onAction({ kind: "read" })} loading={busy} style={styles.flex} />
        </>
      }
    >
      <T muted size={12} style={{ marginBottom: space.sm }}>
        WORTH KNOWING
      </T>
      <Text style={styles.question}>{item.title}</Text>
      <Markdown source={item.summary ?? ""} />
    </Frame>
  );
}

function ArticleCard({
  item,
  onAction,
  label,
  body,
  image,
}: Props & { label: string; body?: string | null; image?: string | null }) {
  return (
    <Frame
      label={label}
      item={item}
      onAction={onAction}
      actions={
        <>
          <Button title="Next" variant="secondary" onPress={() => onAction({ kind: "next" })} style={styles.flex} />
          {item.url ? <Button title="Read" onPress={() => openLink(item.url!)} style={styles.flex} /> : null}
        </>
      }
    >
      {image ? <Image source={{ uri: image }} style={styles.image} resizeMode="cover" accessibilityIgnoresInvertColors /> : null}
      <Text style={styles.question}>{item.title}</Text>
      {body ? <T muted>{body}</T> : null}
      {item.published_at ? (
        <T muted size={12} style={{ marginTop: space.md }}>
          {new Date(item.published_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}
        </T>
      ) : null}
    </Frame>
  );
}

function InterestCard({ item, onAction, busy }: Props) {
  const [selected, setSelected] = useState<string[]>([]);
  const toggle = (o: string) =>
    setSelected((s) => (s.includes(o) ? s.filter((x) => x !== o) : [...s, o]));
  return (
    <Frame
      label={`Interests · ${item.title ?? ""}`}
      item={item}
      onAction={onAction}
      canSave={false}
      actions={
        <>
          <Button title="Skip" variant="secondary" onPress={() => onAction({ kind: "skip" })} disabled={busy} style={styles.flex} />
          <Button
            title={selected.length ? `Confirm (${selected.length})` : "Confirm"}
            onPress={() => onAction({ kind: "interests", selected })}
            disabled={!selected.length}
            loading={busy}
            style={styles.flex}
          />
        </>
      }
    >
      <Text style={styles.question}>{item.question}</Text>
      <T muted size={13} style={{ marginBottom: space.md }}>
        Pick any. Your feed will lean towards them.
      </T>
      <View style={styles.chips}>
        {(item.options ?? []).map((o) => (
          <Chip key={o} label={o} selected={selected.includes(o)} onPress={() => toggle(o)} />
        ))}
      </View>
    </Frame>
  );
}

function CompletionCard({ item, onAction, busy }: Props) {
  return (
    <Frame
      label={item.project_title ?? "Project"}
      item={item}
      onAction={onAction}
      canSave={false}
      actions={
        <>
          <Button title="Not now" variant="secondary" onPress={() => onAction({ kind: "dismiss_completion" })} disabled={busy} style={styles.flex} />
          <Button title="Write it up" onPress={() => onAction({ kind: "write_document" })} loading={busy} style={styles.flex} />
        </>
      }
    >
      <T muted size={12} style={{ marginBottom: space.sm }}>
        READY
      </T>
      <Text style={styles.question}>I know enough about “{item.project_title}” to write it up.</Text>
      <T muted>
        Turn your answers into a brief you can share or act on. You can keep answering questions afterwards.
      </T>
    </Frame>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  card: {
    flex: 1,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    width: "100%",
    maxWidth: 640,
    alignSelf: "center",
  },
  top: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingTop: space.lg,
    paddingBottom: space.sm,
  },
  label: {
    flex: 1,
    fontFamily,
    fontSize: 11,
    letterSpacing: 1.2,
    textTransform: "uppercase",
    color: colors.textSecondary,
  },
  save: { fontFamily, fontSize: 12, color: colors.textSecondary },
  saved: { color: colors.accent },
  body: { flex: 1 },
  bodyContent: { paddingHorizontal: space.lg, paddingBottom: space.lg, paddingTop: space.sm },
  actions: {
    flexDirection: "row",
    gap: space.sm,
    padding: space.md,
    borderTopWidth: 1,
    borderTopColor: colors.border,
  },
  question: {
    fontFamily,
    fontSize: 20,
    lineHeight: 28,
    fontWeight: "600",
    color: colors.textPrimary,
    marginBottom: space.lg,
  },
  options: { gap: space.sm },
  option: {
    borderWidth: 1,
    borderColor: colors.border,
    paddingVertical: 14,
    paddingHorizontal: 16,
    backgroundColor: colors.background,
  },
  optionOn: { borderColor: colors.accent, backgroundColor: colors.surfaceRaised },
  optionText: { fontFamily, fontSize: 15, color: colors.textSecondary },
  optionTextOn: { color: colors.accent },
  answerInput: {
    fontFamily,
    fontSize: 15,
    color: colors.textPrimary,
    backgroundColor: colors.background,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 14,
    minHeight: 140,
    textAlignVertical: "top",
  },
  reveal: { borderTopWidth: 1, borderTopColor: colors.border, paddingTop: space.md },
  image: { width: "100%", height: 180, marginBottom: space.md, backgroundColor: colors.surfaceRaised },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
});
