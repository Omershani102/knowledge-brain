// The history (U-22): every change that has left the review queue, newest first, with its outcome.
// Each row opens the change's page, which shows every proposal and its decision.
import { Link } from "react-router-dom";
import { api, type HistoryRow } from "../api";
import { useLoad } from "../load";

export default function HistoryPage() {
  const { data, error } = useLoad(api.history, []);

  return (
    <>
      <h1>History</h1>
      <p className="muted">Changes that are done: every proposal decided, or marked Not relevant. Open one to see each decision.</p>
      {error && <p className="error">{error}</p>}
      {data?.length === 0 && <p className="muted">No finished changes yet.</p>}
      {data?.map((h) => (
        <Link key={h.id} to={`/changes/${h.id}`} className="card row">
          <span className="id">{h.id}</span>
          <span className="title">{h.title}</span>
          <span className="muted">
            {h.source === "manual" ? "manual" : "feed"}
            {h.finished_at && ` · ${new Date(h.finished_at).toLocaleString()}`} · {outcome(h)}
          </span>
        </Link>
      ))}
    </>
  );
}

/** The outcome in words: "3 accepted (1 edited), 1 rejected", "no articles affected" or "not relevant". */
function outcome(h: HistoryRow): string {
  if (h.status === "not_relevant") {
    return `not relevant, by ${h.closed_by}${h.closed_reason ? `: ${h.closed_reason}` : ""}`;
  }
  const parts: string[] = [];
  if (h.accepted > 0) parts.push(`${h.accepted} accepted${h.edited > 0 ? ` (${h.edited} edited)` : ""}`);
  if (h.rejected > 0) parts.push(`${h.rejected} rejected`);
  if (h.outdated > 0) parts.push(`${h.outdated} outdated`);
  return parts.length > 0 ? parts.join(", ") : "no articles affected";
}
