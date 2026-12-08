// One proposal on a change page (U-5 to U-8): what it changes, why, and the reviewer's actions.
import { useState } from "react";
import Markdown from "react-markdown";
import { Link } from "react-router-dom";
import { api, type ActionResult, type LessonResult, type Proposal } from "../api";
import { useName } from "../name";
import Diff from "./Diff";
import EditorForm from "./EditorForm";

const KIND_LABEL = { update: "Update", archive: "Archive", new: "New article" };

export default function ProposalCard({ proposal: p, onDone }: { proposal: Proposal; onDone: () => void }) {
  const { name } = useName();
  // Which part of the card is open: nothing, the editor (edit and accept), or the reject box.
  const [mode, setMode] = useState<"view" | "edit" | "reject">("view");
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  // What was learned from this decision (M-42). Card state survives the reload after an action,
  // because the card for the same proposal stays mounted.
  const [lesson, setLesson] = useState<LessonResult | null>(null);

  // Every action goes through here: show its message if it failed, else load the page again,
  // so the card shows what the database now holds (UT-4).
  async function run(action: () => Promise<ActionResult>): Promise<ActionResult> {
    setBusy(true);
    const result = await action();
    setBusy(false);
    if (result.ok) {
      setMode("view");
      setLesson(result.lesson ?? null);
      onDone();
    }
    else setMessage(result.message);
    return result;
  }

  const pending = p.status === "pending";
  const canAccept = pending && !p.outdated;

  return (
    <section className="card" id={`proposal-${p.id}`}>
      <h3>
        {KIND_LABEL[p.kind]}:{" "}
        {p.article_id ? <Link to={`/articles/${p.article_id}`}>{p.article_id} {p.article_title}</Link> : p.article_title}
        <span className={`status ${p.status}`}>{p.status}</span>
      </h3>

      {p.waiting_changes.length > 0 && (
        <p className="notice">
          {p.waiting_changes.length} change{p.waiting_changes.length > 1 ? "s wait" : " waits"} for this proposal:{" "}
          {p.waiting_changes.map((id) => <Link key={id} to={`/changes/${id}`}>{id} </Link>)}. Decide it first.
        </p>
      )}
      {p.outdated && <p className="notice">The article changed after this proposal was drafted. It can only be rejected.</p>}

      <p><strong>Why:</strong> {p.reason}</p>

      {p.kind === "update" && pending && <Diff lines={p.diff} />}
      {p.kind === "archive" && <p className="notice">This article will be hidden from answers.</p>}
      {p.kind === "new" && p.result && (
        <div className="article-text">
          <h4>{p.result.title}</h4>
          <p className="muted">{p.result.category} · {p.result.tags.join(", ")}</p>
          <Markdown>{p.result.body}</Markdown>
        </div>
      )}
      {p.open_questions.length > 0 && (
        <div className="notice">
          <strong>Open questions</strong> (the change doesn't say; answer them by editing before you accept):
          <ul>{p.open_questions.map((q) => <li key={q}>{q}</li>)}</ul>
        </div>
      )}


      {!pending && (
        <p className="muted">
          {p.status === "accepted" && `Accepted by ${p.decided_by} on ${new Date(p.decided_at!).toLocaleString()}.`}
          {p.status === "rejected" && `Rejected by ${p.decided_by} on ${new Date(p.decided_at!).toLocaleString()}${p.decision_reason ? `: ${p.decision_reason}` : "."}`}
          {p.status === "outdated" && "Outdated: the article changed before it was accepted."}
        </p>
      )}

      {pending && mode === "view" && (
        <div className="actions">
          {!name && <span className="muted">Type your name at the top to review.</span>}
          {canAccept && <button disabled={!name || busy} onClick={() => run(() => api.accept(p.id, name))}>Accept</button>}
          {canAccept && p.result && <button disabled={!name || busy} onClick={() => setMode("edit")}>Edit and accept</button>}
          <button disabled={!name || busy} onClick={() => setMode("reject")}>Reject</button>
        </div>
      )}

      {mode === "edit" && p.result && (
        <EditorForm
          initial={p.result}
          submitLabel="Accept"
          onSubmit={(content, lessonText) => run(() => api.accept(p.id, name, content, lessonText))}
          onCancel={() => setMode("view")}
          withLesson
        />
      )}

      {mode === "reject" && (
        <div className="actions">
          <input placeholder="Reason (optional)" value={reason} maxLength={1000} onChange={(e) => setReason(e.target.value)} />
          <button disabled={busy} onClick={() => run(() => api.reject(p.id, name, reason))}>Reject</button>
          <button onClick={() => setMode("view")}>Cancel</button>
        </div>
      )}

      {lesson && <LessonNotice lesson={lesson} onDeleted={() => setLesson(null)} />}

      {message && <p className="error">{message}</p>}
    </section>
  );
}

// M-42: a new lesson is shown with a Delete button; nothing is shown when nothing was learned.
function LessonNotice({ lesson, onDeleted }: { lesson: LessonResult; onDeleted: () => void }) {
  const { name } = useName();
  const [error, setError] = useState("");

  if (lesson.outcome === "failed") return <p className="error">{lesson.message}</p>;
  if (lesson.outcome !== "added" && lesson.outcome !== "replaced") return null;

  async function remove() {
    const result = await api.deleteLesson(lesson.lesson_id!, name);
    if (result.ok) onDeleted();
    else setError(result.message);
  }

  const replacing = lesson.replaced.length > 0 ? `, replacing lesson ${lesson.replaced.join(", ")}` : "";
  return (
    <div className="notice">
      <strong>Lesson {lesson.lesson_id} added{replacing}:</strong> {lesson.text}{" "}
      <button disabled={!name} onClick={remove}>Delete</button>
      {error && <span className="error"> {error}</span>}
    </div>
  );
}
