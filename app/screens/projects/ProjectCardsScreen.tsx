import React, { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { api, errorMessage } from "../../api/client";
import FeedCard from "../../components/cards/FeedCard";
import CardDeck from "../../components/CardDeck";
import { Empty, ErrorText, Loading, Screen, T } from "../../components/ui";
import { cardToItem, itemKey, useDeck } from "../../lib/deck";
import { useServerEvent } from "../../lib/events";
import { useNav, useParams } from "../../navigation";

export default function ProjectCardsScreen() {
  const nav = useNav();
  const { projectId } = useParams<"ProjectCards">();
  const deck = useDeck({ onWriteDocument: (id) => nav.navigate("Document", { projectId: id, write: true }) });
  const [title, setTitle] = useState("Project");
  const [status, setStatus] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const { merge } = deck;

  const load = useCallback(
    async (replace: boolean) => {
      try {
        const [project, cards] = await Promise.all([api.project(projectId), api.cards(projectId)]);
        setTitle(project.title);
        setStatus(project.status);
        merge(cards.map((c) => cardToItem(c, project.title)), replace);
        setError(null);
      } catch (err) {
        setError(errorMessage(err));
      } finally {
        setLoading(false);
      }
    },
    [projectId, merge]
  );

  useEffect(() => {
    void load(true);
  }, [load]);
  useServerEvent(["cards_ready", "project_complete", "project_updated"], (d) => {
    if (d.project_id === projectId) void load(false);
  });

  const more = async () => {
    try {
      await api.moreQuestions(projectId);
      setStatus("generating");
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <Screen title={title} onBack={() => nav.goBack()} scroll={false} padded={false}>
      {loading ? (
        <Loading />
      ) : (
        <CardDeck
          ref={deck.deck}
          items={deck.items}
          index={deck.index}
          onIndexChange={deck.onIndexChange}
          keyOf={itemKey}
          toolbar={
            <View>
              {status === "generating" ? <T size={12} muted>Writing more questions…</T> : null}
              <ErrorText message={deck.actionError ?? error} />
            </View>
          }
          renderItem={(item) => (
            <FeedCard item={item} hideProject busy={deck.busyKey === itemKey(item)} onAction={(a) => void deck.act(item, a)} />
          )}
          renderEnd={() =>
            status === "generating" ? (
              <Loading label="Claude is reading your answers and writing the next questions." />
            ) : (
              <Empty
                title="That's everything for now"
                body={status === "complete" ? "Claude has enough to write this project up." : "Answer cards in your feed as they arrive."}
                action={status === "complete" ? "Write it up" : "Ask for more questions"}
                onAction={status === "complete" ? () => nav.navigate("Document", { projectId, write: true }) : () => void more()}
                secondary="Back to project"
                onSecondary={() => nav.goBack()}
              />
            )
          }
        />
      )}
    </Screen>
  );
}
