/**
 * The single place the app talks to the backend.
 *
 * Every error comes back as an ApiError whose `message` is written for people,
 * so screens can show it as it is. `code` is stable and safe to switch on.
 */

export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? "http://127.0.0.1:8000").replace(
  /\/+$/,
  ""
);

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface User {
  id: string;
  email: string;
  ai_consent: boolean;
  onboarded: boolean;
  created_at: string;
}

export interface AuthResult {
  token: string;
  user: User;
}

export type ProjectType = "creating" | "learning";
export type ProjectStatus = "generating" | "active" | "complete" | "error";

export interface Project {
  id: string;
  title: string;
  description: string;
  project_type: ProjectType;
  end_goal: string | null;
  deadline: string | null;
  known_tasks: string | null;
  status: ProjectStatus;
  last_error: string | null;
  pending_cards: number;
  answered_cards: number;
  has_document: boolean;
  created_at: string;
}

export interface ProjectInput {
  title: string;
  description: string;
  project_type: ProjectType;
  end_goal?: string | null;
  deadline?: string | null;
  known_tasks?: string | null;
}

export type CardType = "multiple_choice" | "open_ended" | "flashcard" | "snippet";

export interface Card {
  id: string;
  project_id: string;
  type: CardType;
  question: string;
  options: string[] | null;
  answer: string | null;
  topic: string | null;
  source_url: string | null;
  status: string;
  round: number;
  created_at: string;
}

export type FlashcardRating = "knew" | "partly" | "didnt_know";

export interface ProjectContext {
  context: string;
  project_title: string | null;
  is_override: boolean;
}

export interface ProjectDocument {
  id: string;
  title: string;
  content: string;
  created_at: string;
}

export interface DocumentState {
  document: ProjectDocument | null;
  generating: boolean;
  error: string | null;
}

export type FeedSource =
  | "question"
  | "snippet"
  | "completion"
  | "rss"
  | "wikipedia"
  | "wikipedia_interest_question";

export interface FeedItem {
  source: FeedSource;
  id: string;
  saved: boolean;
  project_id?: string | null;
  project_title?: string | null;
  type?: CardType | null;
  question?: string | null;
  options?: string[] | null;
  status?: string | null;
  round?: number | null;
  created_at?: string | null;
  answer?: string | null;
  topic?: string | null;
  title?: string | null;
  summary?: string | null;
  url?: string | null;
  published_at?: string | null;
  feed_source?: string | null;
  image_url?: string | null;
  extract?: string | null;
  source_term?: string | null;
  thumbnail_url?: string | null;
  wiki_interest_card_id?: string | null;
  parent_category?: string | null;
}

export type SavedType = "question" | "rss" | "wikipedia" | "snippet";

export interface SavedInput {
  item_type: SavedType;
  ref_id: string;
  title: string;
  body?: string | null;
  url?: string | null;
  image_url?: string | null;
  project_id?: string | null;
  project_title?: string | null;
}

export interface SavedItem extends SavedInput {
  id: string;
  created_at: string;
}

export interface RssFeed {
  id: string;
  url: string;
  title: string | null;
  created_at: string;
}

// ---------------------------------------------------------------------------
// Transport
// ---------------------------------------------------------------------------

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

let token: string | null = null;
let anthropicKey: string | null = null;
let onUnauthorised: (() => void) | null = null;

export function setAuthToken(value: string | null) {
  token = value;
}

export function setAnthropicKey(value: string | null) {
  anthropicKey = value && value.trim() ? value.trim() : null;
}

/** Called when the server says the session is no longer valid. */
export function setUnauthorisedHandler(handler: (() => void) | null) {
  onUnauthorised = handler;
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return "Something went wrong. Try again.";
}

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

async function request<T>(
  method: Method,
  path: string,
  body?: unknown,
  extraHeaders: Record<string, string> = {}
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json", ...extraHeaders };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;
  if (anthropicKey && !("X-Anthropic-Key" in headers)) headers["X-Anthropic-Key"] = anthropicKey;

  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "network", "Can't reach GoodScroll. Check your connection and try again.");
  }

  if (!res.ok) {
    let data: { code?: string; message?: string } | null = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    if (res.status === 401 && token && data?.code === "unauthorised") onUnauthorised?.();
    throw new ApiError(
      res.status,
      data?.code ?? "error",
      data?.message ?? `Request failed (${res.status}). Try again.`
    );
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const enc = encodeURIComponent;

// ---------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------

export const api = {
  // Accounts
  signUp: (email: string, password: string) =>
    request<AuthResult>("POST", "/auth/signup", { email, password }),
  signIn: (email: string, password: string) =>
    request<AuthResult>("POST", "/auth/login", { email, password }),
  signOut: () => request<{ ok: boolean }>("POST", "/auth/logout"),
  me: () => request<User>("GET", "/auth/me"),
  updateMe: (changes: { ai_consent?: boolean; onboarded?: boolean }) =>
    request<User>("PATCH", "/auth/me", changes),
  changePassword: (current_password: string, new_password: string) =>
    request<{ ok: boolean }>("POST", "/auth/change-password", { current_password, new_password }),
  requestReset: (email: string) =>
    request<{ ok: boolean }>("POST", "/auth/password-reset/request", { email }),
  confirmReset: (email: string, code: string, new_password: string) =>
    request<AuthResult>("POST", "/auth/password-reset/confirm", { email, code, new_password }),
  deleteAccount: (password: string) => request<{ ok: boolean }>("DELETE", "/auth/me", { password }),
  /** Checks a key with Anthropic without saving it anywhere. */
  checkKey: (key: string) =>
    request<{ ok: boolean }>("POST", "/auth/check-key", undefined, { "X-Anthropic-Key": key }),

  // Projects
  projects: () => request<Project[]>("GET", "/projects"),
  project: (id: string) => request<Project>("GET", `/projects/${enc(id)}`),
  createProject: (input: ProjectInput) => request<Project>("POST", "/projects", input),
  updateProject: (id: string, changes: Partial<ProjectInput>) =>
    request<Project>("PATCH", `/projects/${enc(id)}`, changes),
  deleteProject: (id: string) => request<{ ok: boolean }>("DELETE", `/projects/${enc(id)}`),
  retryProject: (id: string) => request<Project>("POST", `/projects/${enc(id)}/retry`),
  moreQuestions: (id: string) => request<Project>("POST", `/projects/${enc(id)}/more-questions`),
  dismissCompletion: (id: string) =>
    request<{ ok: boolean }>("POST", `/projects/${enc(id)}/completion/dismiss`),

  // Cards
  cards: (projectId: string) => request<Card[]>("GET", `/projects/${enc(projectId)}/cards`),
  answer: (projectId: string, cardId: string, answer: string) =>
    request<{ status: string; remaining: number }>("POST", `/projects/${enc(projectId)}/answers`, {
      answers: [{ card_id: cardId, answer }],
    }),
  skipCard: (projectId: string, cardId: string) =>
    request<{ ok: boolean }>("PATCH", `/projects/${enc(projectId)}/cards/${enc(cardId)}/skip`),
  markRead: (projectId: string, cardId: string) =>
    request<{ ok: boolean }>("POST", `/projects/${enc(projectId)}/cards/${enc(cardId)}/read`),
  rateFlashcard: (projectId: string, cardId: string, response: FlashcardRating) =>
    request<{ ok: boolean }>("POST", `/projects/${enc(projectId)}/flashcard-response`, {
      card_id: cardId,
      response,
    }),
  addNote: (projectId: string, text: string) =>
    request<{ ok: boolean }>("POST", `/projects/${enc(projectId)}/notes`, { text }),

  // Context and documents
  context: (projectId: string) =>
    request<ProjectContext>("GET", `/projects/${enc(projectId)}/context`),
  saveContext: (projectId: string, context: string) =>
    request<ProjectContext>("PUT", `/projects/${enc(projectId)}/context`, { context }),
  resetContext: (projectId: string) =>
    request<ProjectContext>("DELETE", `/projects/${enc(projectId)}/context/override`),
  document: (projectId: string) =>
    request<DocumentState>("GET", `/projects/${enc(projectId)}/document`),
  writeDocument: (projectId: string) =>
    request<DocumentState>("POST", `/projects/${enc(projectId)}/document`),

  // Feed
  feed: () => request<FeedItem[]>("GET", "/feed"),
  answerInterestQuestion: (id: string, selected: string[]) =>
    request<{ ok: boolean }>("POST", `/wikipedia/interest-questions/${enc(id)}/answer`, {
      selected_options: selected,
    }),
  skipInterestQuestion: (id: string) =>
    request<{ ok: boolean }>("PATCH", `/wikipedia/interest-questions/${enc(id)}/skip`),

  // Saved
  saved: () => request<SavedItem[]>("GET", "/saved"),
  save: (item: SavedInput) => request<SavedItem>("POST", "/saved", item),
  unsave: (id: string) => request<{ ok: boolean }>("DELETE", `/saved/${enc(id)}`),

  // Interests
  interestOptions: () => request<string[]>("GET", "/users/interests/options"),
  interests: () => request<string[]>("GET", "/users/interests"),
  setInterests: (interests: string[]) =>
    request<{ ok: boolean }>("POST", "/users/interests", { interests }),

  // RSS
  rssFeeds: () => request<RssFeed[]>("GET", "/rss/feeds"),
  addRssFeed: (url: string) => request<RssFeed>("POST", "/rss/feeds", { url }),
  deleteRssFeed: (id: string) => request<{ ok: boolean }>("DELETE", `/rss/feeds/${enc(id)}`),
};

export const legalUrls = {
  privacy: `${API_URL}/privacy`,
  terms: `${API_URL}/terms`,
};
