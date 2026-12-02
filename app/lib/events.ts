/**
 * Live updates from the backend over server-sent events (GET /events).
 *
 * The backend publishes cards_ready, project_complete, project_updated,
 * document_ready and document_failed. Screens listen with useServerEvent and
 * refetch what they show. If the stream drops, react-native-sse reconnects.
 */
import { useEffect, useRef } from "react";
import EventSource from "react-native-sse";
import { API_URL } from "../api/client";

export type ServerEvent =
  | "cards_ready"
  | "project_complete"
  | "project_updated"
  | "document_ready"
  | "document_failed";

const EVENTS: ServerEvent[] = [
  "cards_ready",
  "project_complete",
  "project_updated",
  "document_ready",
  "document_failed",
];

export interface EventData {
  project_id?: string;
  status?: string;
  error?: string;
  count?: number;
}

type Listener = (event: ServerEvent, data: EventData) => void;

const listeners = new Set<Listener>();
let source: EventSource<ServerEvent> | null = null;

/** Send an event to listeners in this app (also used after local actions). */
export function emit(event: ServerEvent, data: EventData = {}) {
  listeners.forEach((fn) => fn(event, data));
}

export function connectEvents(token: string) {
  disconnectEvents();
  const es = new EventSource<ServerEvent>(`${API_URL}/events`, {
    headers: { Authorization: `Bearer ${token}` },
    pollingInterval: 5000,
  });
  for (const name of EVENTS) {
    es.addEventListener(name, (e) => {
      let data: EventData = {};
      try {
        data = JSON.parse((e as { data: string | null }).data ?? "{}");
      } catch {
        data = {};
      }
      emit(name, data);
    });
  }
  source = es;
}

export function disconnectEvents() {
  if (source) {
    source.removeAllEventListeners();
    source.close();
    source = null;
  }
}

/** Run `handler` whenever one of `events` arrives, for as long as the component is mounted. */
export function useServerEvent(events: ServerEvent[], handler: (data: EventData, event: ServerEvent) => void) {
  const ref = useRef(handler);
  ref.current = handler;
  const key = events.join(",");
  useEffect(() => {
    const wanted = new Set(key.split(","));
    const fn: Listener = (event, data) => {
      if (wanted.has(event)) ref.current(data, event);
    };
    listeners.add(fn);
    return () => {
      listeners.delete(fn);
    };
  }, [key]);
}
