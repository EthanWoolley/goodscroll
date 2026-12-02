import React, { useCallback, useEffect, useRef, useState } from "react";
import { useFocusEffect } from "@react-navigation/native";
import { Pressable, View } from "react-native";
import { api, errorMessage, type Project } from "../api/client";
import FeedCard from "../components/cards/FeedCard";
import CardDeck from "../components/CardDeck";
import { Empty, ErrorText, Loading, Notice, Screen, T } from "../components/ui";
import { itemKey, useDeck } from "../lib/deck";
import { useServerEvent } from "../lib/events";
import { useNav } from "../navigation";
import { useSession } from "../store/session";
import { space } from "../theme";

const REFILL_GAP_MS = 15_000;

export default function FeedScreen() {
  const nav = useNav();
  const apiKey = useSession((s) => s.apiKey);
  const consent = useSession((s) => !!s.user?.ai_consent);
  const deck = useDeck({ onWriteDocument: (id) => nav.navigate("Document", { projectId: id, write: true }) });
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const lastFetch = useRef(0);
  const { merge, items, index } = deck;

  const load = useCallback(
    async (replace: boolean) => {
      lastFetch.current = Date.now();
      try {
        const [feed, list] = await Promise.all([api.feed(), api.projects()]);
        merge(feed, replace);
        setProjects(list);
        setError(null);
      } catch (err) {
        setError(errorMessage(err));
      } finally {
        setLoading(false);
      }
    },
    [merge]
  );

  useEffect(() => {
    void load(true);
  }, [load]);

  // New cards from the server join the end of the deck.
  useServerEvent(["cards_ready", "project_complete", "project_updated"], () => void load(false));

  // Coming back to the tab, or nearing the end: top up without losing your place.
  useFocusEffect(
    useCallback(() => {
      if (Date.now() - lastFetch.current > REFILL_GAP_MS) void load(false);
    }, [load])
  );
  useEffect(() => {
    if (items.length && index >= items.length - 2 && Date.now() - lastFetch.current > REFILL_GAP_MS) {
      void load(false);
    }
  }, [index, items.length, load]);

  const generating = projects.filter((p) => p.status === "generating");
  const failed = projects.filter((p) => p.status === "error");
  const aiReady = !!apiKey && consent;

  const banners = (
    <View>
      {!aiReady ? (
        <Notice action="Set up" onAction={() => nav.navigate("AiSetup", { fromSettings: true })}>
          {apiKey ? "Turn on data sharing to get project cards." : "Add your Anthropic key to get project cards."}
        </Notice>
      ) : null}
      {failed.map((p) => (
        <Notice key={p.id} tone="error" action="Open" onAction={() => nav.navigate("ProjectDetail", { projectId: p.id })}>
          {p.title}: {p.last_error ?? "generation failed."}
        </Notice>
      ))}
    </View>
  );

  if (loading) {
    return (
      <Screen scroll={false}>
        <Loading />
      </Screen>
    );
  }

  return (
    <Screen scroll={false} padded={false}>
      <View style={{ paddingHorizontal: space.md, paddingTop: space.sm, maxWidth: 640, width: "100%", alignSelf: "center" }}>
        {banners}
      </View>
      {!items.length && !generating.length ? (
        <Empty
          title={error ? "Couldn't load your feed" : projects.length ? "You're all caught up" : "Nothing here yet"}
          body={
            error ??
            (projects.length
              ? "New questions arrive as Claude reads your answers. Add interests or RSS feeds for more to read."
              : "Start a project and GoodScroll will ask you about it here. Add interests or RSS feeds for reading between questions.")
          }
          action={error ? "Try again" : projects.length ? "Refresh" : "New project"}
          onAction={error || projects.length ? () => void load(true) : () => nav.navigate("ProjectForm")}
          secondary="Add interests"
          onSecondary={() => nav.navigate("Interests", { fromSettings: true })}
        />
      ) : (
        <CardDeck
          ref={deck.deck}
          items={items}
          index={index}
          onIndexChange={deck.onIndexChange}
          keyOf={itemKey}
          toolbar={
            <View>
              <Pressable onPress={() => void load(true)} accessibilityRole="button" accessibilityLabel="Refresh feed" hitSlop={8}>
                <T bold>Feed ↻</T>
              </Pressable>
              {generating.length ? (
                <T size={12} muted numberOfLines={1}>
                  Writing questions for {generating.map((p) => p.title).join(", ")}…
                </T>
              ) : null}
              <ErrorText message={deck.actionError} />
            </View>
          }
          renderItem={(item) => (
            <FeedCard item={item} busy={deck.busyKey === itemKey(item)} onAction={(a) => void deck.act(item, a)} />
          )}
          renderEnd={() =>
            generating.length ? (
              <Loading label="Claude is writing your next questions. They'll appear here." />
            ) : (
              <Empty
                title="You're all caught up"
                body="New questions arrive as Claude reads your answers."
                action="Refresh"
                onAction={() => void load(true)}
                secondary="New project"
                onSecondary={() => nav.navigate("ProjectForm")}
              />
            )
          }
        />
      )}
    </Screen>
  );
}
