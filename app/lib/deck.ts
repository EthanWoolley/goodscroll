/**
 * What happens when the user acts on a card, shared by the main feed and a
 * single project's cards.
 *
 * Cards the user has dealt with (answered, rated, read) leave the deck once
 * the swipe animation finishes. Cards they only scroll past stay put and come
 * back on the next load.
 */
import { useCallback, useRef, useState } from "react";
import { api, errorMessage, type Card, type FeedItem, type SavedInput, type SavedType } from "../api/client";
import type { CardAction } from "../components/cards/FeedCard";
import type { CardDeckHandle } from "../components/CardDeck";

export const itemKey = (item: FeedItem) => `${item.source}:${item.id}`;

export function cardToItem(card: Card, projectTitle: string): FeedItem {
  if (card.type === "snippet") {
    return {
      source: "snippet",
      id: card.id,
      saved: false,
      project_id: card.project_id,
      project_title: projectTitle,
      title: card.question,
      summary: card.answer,
      url: card.source_url,
      topic: card.topic,
    };
  }
  return {
    source: "question",
    id: card.id,
    saved: false,
    project_id: card.project_id,
    project_title: projectTitle,
    type: card.type,
    question: card.question,
    options: card.options,
    answer: card.answer,
    topic: card.topic,
    status: card.status,
    round: card.round,
  };
}

const SAVE_TYPES: Partial<Record<FeedItem["source"], SavedType>> = {
  question: "question",
  snippet: "snippet",
  rss: "rss",
  wikipedia: "wikipedia",
};

function savePayload(item: FeedItem, type: SavedType): SavedInput {
  const isFlashcard = item.type === "flashcard";
  return {
    item_type: type,
    ref_id: item.id,
    title: (item.question ?? item.title ?? "Untitled").slice(0, 1000),
    body: (isFlashcard ? item.answer : (item.summary ?? item.extract)) ?? null,
    url: item.url ?? null,
    image_url: item.image_url ?? item.thumbnail_url ?? null,
    project_id: item.project_id ?? null,
    project_title: item.project_title ?? null,
  };
}

// Saved ids by item key, so a card saved this session can be unsaved.
const savedIds = new Map<string, string>();

async function toggleSaved(item: FeedItem): Promise<boolean> {
  const type = SAVE_TYPES[item.source];
  if (!type) return item.saved;
  const key = `${type}:${item.id}`;
  if (!item.saved) {
    const row = await api.save(savePayload(item, type));
    savedIds.set(key, row.id);
    return true;
  }
  let id = savedIds.get(key);
  if (!id) {
    const all = await api.saved();
    id = all.find((s) => s.item_type === type && s.ref_id === item.id)?.id;
  }
  if (id) await api.unsave(id);
  savedIds.delete(key);
  return false;
}

/** Sends the action to the API. Returns "done" if the card should leave the deck. */
async function perform(item: FeedItem, action: CardAction): Promise<"done" | "next" | "stay"> {
  const pid = item.project_id ?? "";
  switch (action.kind) {
    case "answer":
      await api.answer(pid, item.id, action.answer);
      return "done";
    case "skip":
      if (item.source === "wikipedia_interest_question") await api.skipInterestQuestion(item.id);
      else await api.skipCard(pid, item.id);
      return "done";
    case "rate":
      await api.rateFlashcard(pid, item.id, action.rating);
      return "done";
    case "read":
      await api.markRead(pid, item.id);
      return "done";
    case "interests":
      await api.answerInterestQuestion(item.id, action.selected);
      return "done";
    case "dismiss_completion":
      await api.dismissCompletion(pid);
      return "done";
    case "next":
      return "next";
    default:
      return "stay";
  }
}

export function useDeck(opts: { onWriteDocument?: (projectId: string) => void } = {}) {
  const [items, setItems] = useState<FeedItem[]>([]);
  const [index, setIndex] = useState(0);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const deck = useRef<CardDeckHandle>(null);
  const finished = useRef<string | null>(null);

  /** Replace the deck, or add cards not already in it. */
  const merge = useCallback((fresh: FeedItem[], replace: boolean) => {
    if (replace) {
      setItems(fresh);
      setIndex(0);
      return;
    }
    setItems((current) => {
      const have = new Set(current.map(itemKey));
      const extra = fresh.filter((f) => !have.has(itemKey(f)));
      return extra.length ? [...current, ...extra] : current;
    });
  }, []);

  const onIndexChange = useCallback(
    (next: number) => {
      const done = finished.current;
      finished.current = null;
      if (done && next === index + 1) {
        // Drop the finished card; the next one slides into its place.
        setItems((current) => current.filter((i) => itemKey(i) !== done));
        return;
      }
      setIndex(next);
    },
    [index]
  );

  const act = useCallback(
    async (item: FeedItem, action: CardAction) => {
      const key = itemKey(item);
      setActionError(null);
      if (action.kind === "toggle_save") {
        try {
          const saved = await toggleSaved(item);
          setItems((current) => current.map((i) => (itemKey(i) === key ? { ...i, saved } : i)));
        } catch (err) {
          setActionError(errorMessage(err));
        }
        return;
      }
      if (action.kind === "write_document") {
        opts.onWriteDocument?.(item.project_id ?? "");
        return;
      }
      setBusyKey(key);
      try {
        const result = await perform(item, action);
        if (result === "done") finished.current = key;
        if (result !== "stay") deck.current?.next();
      } catch (err) {
        setActionError(errorMessage(err));
      } finally {
        setBusyKey(null);
      }
    },
    [opts]
  );

  return { items, setItems, index, setIndex, onIndexChange, merge, act, busyKey, actionError, setActionError, deck };
}
