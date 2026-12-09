/**
 * Who is signed in, and their Anthropic key.
 *
 * The session token and the key live in secure storage on the device (the
 * browser's localStorage on web). The key is never sent to GoodScroll's
 * database: the app attaches it to each AI request in a header.
 */
import { create } from "zustand";
import {
  ApiError,
  api,
  setAnthropicKey,
  setAuthToken,
  setUnauthorisedHandler,
  type User,
} from "../api/client";
import { connectEvents, disconnectEvents } from "../lib/events";
import { KEYS, deleteItem, getItem, setItem } from "../lib/storage";

type Status = "loading" | "offline" | "signedOut" | "signedIn";

interface SessionState {
  status: Status;
  user: User | null;
  apiKey: string | null;
  init: () => Promise<void>;
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (email: string, password: string) => Promise<void>;
  adoptToken: (token: string, user: User) => Promise<void>;
  signOut: () => Promise<void>;
  forget: () => Promise<void>;
  setUser: (user: User) => void;
  updateUser: (changes: { ai_consent?: boolean; onboarded?: boolean }) => Promise<void>;
  saveApiKey: (key: string | null) => Promise<void>;
}

export const useSession = create<SessionState>((set, get) => ({
  status: "loading",
  user: null,
  apiKey: null,

  init: async () => {
    set({ status: "loading" });
    const [token, key] = await Promise.all([getItem(KEYS.token), getItem(KEYS.anthropicKey)]);
    setAnthropicKey(key);
    set({ apiKey: key });
    if (!token) {
      set({ status: "signedOut", user: null });
      return;
    }
    setAuthToken(token);
    try {
      const user = await api.me();
      connectEvents(token);
      set({ status: "signedIn", user });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        await get().forget();
      } else {
        set({ status: "offline" });
      }
    }
  },

  adoptToken: async (token, user) => {
    await setItem(KEYS.token, token);
    setAuthToken(token);
    connectEvents(token);
    set({ status: "signedIn", user });
  },

  signIn: async (email, password) => {
    const { token, user } = await api.signIn(email, password);
    await get().adoptToken(token, user);
  },

  signUp: async (email, password) => {
    const { token, user } = await api.signUp(email, password);
    await get().adoptToken(token, user);
  },

  signOut: async () => {
    try {
      await api.signOut();
    } catch {
      // Signing out locally is what matters; the server session expires anyway.
    }
    await get().forget();
  },

  /** Drop everything stored on this device. */
  forget: async () => {
    disconnectEvents();
    setAuthToken(null);
    setAnthropicKey(null);
    await Promise.all([deleteItem(KEYS.token), deleteItem(KEYS.anthropicKey)]);
    set({ status: "signedOut", user: null, apiKey: null });
  },

  setUser: (user) => set({ user }),

  updateUser: async (changes) => {
    const user = await api.updateMe(changes);
    set({ user });
  },

  saveApiKey: async (key) => {
    const clean = key && key.trim() ? key.trim() : null;
    if (clean) await setItem(KEYS.anthropicKey, clean);
    else await deleteItem(KEYS.anthropicKey);
    setAnthropicKey(clean);
    set({ apiKey: clean });
  },
}));

setUnauthorisedHandler(() => {
  // The token was revoked or expired (signed out elsewhere, password changed).
  void useSession.getState().forget();
});
