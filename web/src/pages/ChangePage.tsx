// One change and its proposals (U-5 to U-9).
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, type ActionResult, type ChangePage as Change } from "../api";
import ProposalCard from "../components/ProposalCard";
import { useLoad } from "../load";
import { useName } from "../name";

export default function ChangePage() {
  const { id = "" } = useParams();
  const { data, error, reload } = useLoad(() => api.change(id), [id]);
  const location = useLocation();

  // A link to a proposal (#proposal-12) scrolls to it once the page has loaded (U-9).
  useEffect(() => {
    if (data && location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }, [data, location.hash]);

  if (!data) return <p className={error ? "error" : "muted"}>{error ?? "Loading…"}</p>;
  return (
    <>
      <p><Link to="/">← Review queue</Link></p>
      <h1>{data.id}: {data.title}</h1>
      <div className="card">
        <p className="muted">
          {data.source === "manual" ? "Sent by hand" : "From the release notes"} · {new Date(data.published_at).toLocaleDateString()} ·{" "}
          {data.change_type.replace("_", " ")} · plans: {data.plans_affected.join(", ")} · status: <strong>{data.status}</strong>
        </p>
        <p>{data.description}</p>
      </div>
      <StatusBox change={data} onDone={reload} />
      {data.proposals.map((p) => <ProposalCard key={p.id} proposal={p} onDone={reload} />)}
      {data.status === "processed" && data.proposals.length === 0 && <p className="muted">This change needed no edits.</p>}
    </>
  );
}

/** What to do about a change that is not simply waiting for review: blocked, failed, processing, closed. */
function StatusBox({ change, onDone }: { change: Change; onDone: () => void }) {
  const { name } = useName();
  const navigate = useNavigate();
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState("");

  async function show(result: ActionResult, after: () => void) {
    if (result.ok) after();
    else setMessage(result.message);
  }

  if (change.status === "received" || change.status === "processing") {
    return <p className="notice">Processing… the review queue shows when its proposals are ready.</p>;
  }
  if (change.status === "not_relevant") {
    return <p className="muted">Marked Not relevant by {change.closed_by}{change.closed_reason ? `: ${change.closed_reason}` : "."}</p>;
  }
  if (change.status !== "blocked" && change.status !== "failed") return null;

  const waiting = change.waits_for.filter((b) => b.status === "pending");
  return (
    <div className="card attention">
      {change.status === "failed" && <p>{change.error_summary ?? "Processing failed."}</p>}
      {change.status === "blocked" && !change.ready && (
        <p>
          Blocked: an article it must change already has a pending proposal. Decide these first:{" "}
          {waiting.map((b) => (
            <Link key={b.proposal_id} to={`/changes/${b.change_id}#proposal-${b.proposal_id}`}>
              proposal {b.proposal_id} ({b.change_id}, {b.article_id}){" "}
            </Link>
          ))}
        </p>
      )}
      {change.status === "blocked" && change.ready && <p>{change.id} is no longer blocked.</p>}
      <div className="actions">
        {(change.status === "failed" || change.ready) && (
          // After a retry the change is processing: the queue is where it shows its proposals (U-8).
          <button onClick={async () => show(await api.retry(change.id), () => navigate("/"))}>Retry</button>
        )}
        <input placeholder="Reason (optional)" value={reason} maxLength={1000} onChange={(e) => setReason(e.target.value)} />
        <button disabled={!name} onClick={async () => show(await api.notRelevant(change.id, name, reason), onDone)}>
          Not relevant
        </button>
        {!name && <span className="muted">Type your name at the top first.</span>}
      </div>
      {message && <p className="error">{message}</p>}
    </div>
  );
}
