// Every call to the server, and the shapes it answers with, in one place (app/spec.md UT-3).
// The types mirror the Python dataclasses in maintenance/screens.py and app/api.py.

// ---------------------------------------------------------------------------
// Shapes

export type Blocker = { proposal_id: number; article_id: string | null; change_id: string; status: string };

export type QueueChange = {
  id: string;
  title: string;
  source: "channel" | "manual";
  status: string;
  group: "attention" | "processing" | "review";
  pending_count: number;
  waits_for: Blocker[];
  ready: boolean;
};

export type Queue = { pending_total: number; changes: QueueChange[] };

// The diff, line by line as on GitHub (UT-5). `changed` marks the words that changed inside a changed line.
export type Segment = { text: string; changed: boolean };
export type DiffLine = { kind: "same" | "removed" | "added"; segments: Segment[] };

export type Content = { title: string; category: string; tags: string[]; body: string };

export type Proposal = {
  id: number;
  kind: "update" | "archive" | "new";
  status: "pending" | "accepted" | "rejected" | "outdated";
  article_id: string | null;
  article_title: string | null;
  reason: string;
  open_questions: string[];
  outdated: boolean;
  waiting_changes: string[];
  diff: DiffLine[];
  result: Content | null;
  decided_by: string | null;
  decided_at: string | null;
  decision_reason: string | null;
};

export type ChangePage = {
  id: string;
  source: string;
  published_at: string;
  title: string;
  change_type: string;
  plans_affected: string[];
  description: string;
  status: string;
  error_summary: string | null;
  waits_for: Blocker[];
  ready: boolean;
  closed_by: string | null;
  closed_reason: string | null;
  proposals: Proposal[];
};

export type ArticleRow = { id: string; title: string; category: string; tags: string[]; archived: boolean };
// What the library search box searches (U-12): words in the title and text, or the article's ID.
export type SearchBy = "text" | "id";

export type ArticlePage = Content & {
  id: string;
  version: number;
  archived: boolean;
  last_change: VersionHowFields;
  pending_proposal: { id: number; change_id: string } | null;
};

// How a version was made (U-19): an article's last change, and each row of its version list.
export type VersionHowFields = {
  created_at: string;
  created_by: string;
  source: "seed" | "proposal" | "manual";
  proposal_id: number | null;
  change_id: string | null;
};

// One version of an article (U-19).
export type VersionRow = VersionHowFields & { version: number; live: boolean };

// A version with its content and what changed from the one before (U-20).
export type VersionPage = VersionRow & Content & { diff: DiffLine[]; changed_fields: string[] };

// A change that has left the review queue (U-22), with how its proposals were decided.
export type HistoryRow = {
  id: string;
  title: string;
  source: "channel" | "manual";
  status: "processed" | "not_relevant";
  finished_at: string | null;
  accepted: number;
  edited: number;
  rejected: number;
  outdated: number;
  closed_by: string | null;
  closed_reason: string | null;
};

export type Gap = { question: string; reason: "not_covered" | "not_verified"; asked_at: string };

export type Turn = { question: string; reply_text: string };

export type AskReply = {
  kind: "answered" | "chat" | "declined" | "failed";
  question: string;
  text: string;
  sources: { number: number; article_id: string; title: string; link: string }[];
  gap_reason: Gap["reason"] | null; // declined only: what Yes sends to addGap
};

// The fixed choices of the manual form, mirroring `Plan` and `ChangeType` in maintenance/changes.py.
export const PLANS = ["Free", "Basic", "Standard", "Pro", "Enterprise"];
export const CHANGE_TYPES = [
  { value: "update", label: "Update" },
  { value: "new_feature", label: "New feature" },
  { value: "deprecation", label: "Deprecation" },
] as const;

export type ChangeForm = {
  title: string;
  change_type: "update" | "new_feature" | "deprecation";
  plans_affected: string[];
  description: string;
};

// What was learned from a reviewer's reason or lesson (learning/spec.md M-42).
export type LessonResult = {
  outcome: "added" | "replaced" | "known" | "skipped" | "failed";
  message: string;
  lesson_id: number | null;
  text: string | null;
  replaced: number[];
};

// One row of the lessons screen (M-43).
export type Lesson = { id: number; text: string; created_by: string; created_at: string; proposal_id: number; change_id: string };

// What every action answers (UT-4). `message` is shown as it is.
export type ActionResult = {
  ok: boolean;
  outcome: string;
  message: string;
  blocking_proposal?: number | null;
  waits_for?: number[];
  lesson?: LessonResult | null; // accept and reject only
};

// ---------------------------------------------------------------------------
// The two ways of calling the server

// The only text the screens write themselves (U-17): when the server can't be reached at all.
export const UNREACHABLE = "Couldn't reach the server. Retry.";

/** Read something. Throws an Error with a text fit to show, so a screen can display it. */
async function read<T>(path: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path);
  } catch {
    throw new Error(UNREACHABLE);
  }
  if (response.status === 404) throw new Error("Not found.");
  if (!response.ok) throw new Error(UNREACHABLE);
  return (await response.json()) as T;
}

/** Do something. Never throws: the result says whether it worked and what to show. */
async function act(method: "POST" | "PUT", path: string, body?: unknown): Promise<ActionResult> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    return { ok: false, outcome: "failed", message: UNREACHABLE };
  }
  const data = await response.json().catch(() => ({}));
  if (response.status === 422) {
    // FastAPI's own input check: a missing or too-long field.
    return { ok: false, outcome: "refused", message: "Some fields are missing or too long. Check the form." };
  }
  return {
    ok: response.ok,
    outcome: data.outcome ?? (response.ok ? "done" : "failed"),
    message: data.message ?? data.detail ?? (response.ok ? "" : UNREACHABLE),
    blocking_proposal: data.blocking_proposal,
    waits_for: data.waits_for,
    lesson: data.lesson,
  };
}

// ---------------------------------------------------------------------------
// The endpoints

export const api = {
  queue: () => read<Queue>("/api/queue"),
  history: () => read<HistoryRow[]>("/api/history"),
  change: (id: string) => read<ChangePage>(`/api/changes/${encodeURIComponent(id)}`),
  submitChange: (form: ChangeForm) => act("POST", "/api/changes", form),
  retry: (id: string) => act("POST", `/api/changes/${encodeURIComponent(id)}/retry`),
  notRelevant: (id: string, who: string, reason: string) =>
    act("POST", `/api/changes/${encodeURIComponent(id)}/not-relevant`, { who, reason: reason || null }),

  accept: (proposalId: number, who: string, edited?: Content, lesson?: string) =>
    act("POST", `/api/proposals/${proposalId}/accept`, { who, edited: edited ?? null, lesson: lesson || null }),
  reject: (proposalId: number, who: string, reason: string) =>
    act("POST", `/api/proposals/${proposalId}/reject`, { who, reason: reason || null }),

  lessons: () => read<Lesson[]>("/api/lessons"),
  deleteLesson: (id: number, who: string) => act("POST", `/api/lessons/${id}/delete`, { who }),

  categories: () => read<string[]>("/api/categories"),
  articles: (q: string, by: SearchBy, category: string) =>
    read<ArticleRow[]>(`/api/articles?${new URLSearchParams({ q, by, category })}`),
  article: (id: string) => read<ArticlePage>(`/api/articles/${encodeURIComponent(id)}`),
  editArticle: (id: string, who: string, content: Content) =>
    act("PUT", `/api/articles/${encodeURIComponent(id)}`, { who, ...content }),
  versions: (id: string) => read<VersionRow[]>(`/api/articles/${encodeURIComponent(id)}/versions`),
  version: (id: string, n: number) => read<VersionPage>(`/api/articles/${encodeURIComponent(id)}/versions/${n}`),
  archiveArticle: (id: string, who: string) => act("POST", `/api/articles/${encodeURIComponent(id)}/archive`, { who }),

  gaps: () => read<Gap[]>("/api/gaps"),
  addGap: (question: string, reason: Gap["reason"]) => act("POST", "/api/gaps", { question, reason }),
  ask: async (question: string, history: Turn[]): Promise<AskReply> => {
    const result = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history }),
    }).catch(() => null);
    if (!result || !result.ok) return { kind: "failed", question, text: UNREACHABLE, sources: [], gap_reason: null };
    return (await result.json()) as AskReply;
  },
};
