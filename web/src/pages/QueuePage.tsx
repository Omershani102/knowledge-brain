// The home screen (U-3, U-4): the changes that need attention, updating itself every 3 seconds.
import { useEffect } from "react";
import { Link } from "react-router-dom";
import { api, type QueueChange } from "../api";
import { useLoad } from "../load";

const REFRESH_MS = 3000;

export default function QueuePage() {
  const { data, error, reload } = useLoad(api.queue, []);

  // Only this screen refreshes itself: it has nothing to type into, so nothing is ever wiped (U-4).
  // The function returned here runs when the screen closes, and stops the timer.
  useEffect(() => {
    const timer = setInterval(reload, REFRESH_MS);
    return () => clearInterval(timer);
  }, [reload]);

  if (!data) return <p className={error ? "error" : "muted"}>{error ?? "Loading…"}</p>;
  return (
    <>
      <h1>Review queue</h1>
      <p>{data.pending_total} proposal{data.pending_total === 1 ? "" : "s"} waiting for review.</p>
      {error && <p className="error">{error}</p>}
      {data.changes.length === 0 && <p className="muted">Nothing needs attention. New changes appear here by themselves.</p>}
      {data.changes.map((c) => (
        <Link key={c.id} to={`/changes/${c.id}`} className={`card row ${c.group}`}>
          <span className="id">{c.id}</span>
          <span className="title">{c.title}</span>
          <span className="state">{describe(c)}</span>
        </Link>
      ))}
    </>
  );
}

function describe(c: QueueChange): string {
  if (c.status === "failed") return "Failed. Open it to retry.";
  if (c.status === "blocked") {
    if (c.ready) return `${c.id} is no longer blocked: retry or mark Not relevant.`;
    const waiting = c.waits_for.filter((b) => b.status === "pending");
    return `Blocked: waits for ${waiting.map((b) => `proposal ${b.proposal_id} (${b.change_id})`).join(", ")}.`;
  }
  if (c.group === "processing") return "Processing…";
  return `${c.pending_count} proposal${c.pending_count === 1 ? "" : "s"} waiting`;
}
