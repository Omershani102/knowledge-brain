// One article (U-13): its live version, how it last changed, and Edit / Archive, or why they are locked (U-11).
// Below it, every version of the article (U-19).
import { useState } from "react";
import Markdown from "react-markdown";
import { Link, useParams } from "react-router-dom";
import { api, type ArticlePage as Article } from "../api";
import VersionHow from "../components/VersionHow";
import { useLoad } from "../load";
import { useName } from "../name";

export default function ArticlePage() {
  const { id = "" } = useParams();
  const { data, error, reload } = useLoad(() => api.article(id), [id]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;

  return (
    <>
      <Link to="/library">← Library</Link>
      <h1>{data.title}</h1>
      <p className="muted">
        {data.id} · {data.category}{data.tags.length > 0 && ` · ${data.tags.join(", ")}`}
      </p>
      <p className="muted">
        Version {data.version} · <LastChange article={data} />
      </p>
      {data.archived && <p className="notice">This article is archived: it is hidden from answers.</p>}
      <Actions article={data} onDone={reload} />
      <article className="card markdown">
        <Markdown>{data.body}</Markdown>
      </article>
      {/* Keyed by the live version, so the list loads again after an edit or a restore. */}
      <Versions key={data.version} id={data.id} />
    </>
  );
}

function Versions({ id }: { id: string }) {
  const { data, error } = useLoad(() => api.versions(id), [id]);
  if (error) return <p className="error">{error}</p>;
  if (!data) return null;
  return (
    <section>
      <h2>Versions</h2>
      {data.map((v) => (
        <p key={v.version}>
          <Link to={`/articles/${id}/versions/${v.version}`}>Version {v.version}</Link>
          {v.live && <strong> (live)</strong>} · <VersionHow v={v} />
        </p>
      ))}
    </section>
  );
}

function LastChange({ article }: { article: Article }) {
  const c = article.last_change;
  const when = new Date(c.at).toLocaleString();
  if (c.source === "seed") return <>loaded from the help center on {when}</>;
  if (c.source === "manual") return <>edited by hand by {c.by} on {when}</>;
  return (
    <>
      proposal accepted by {c.by} on {when}, from{" "}
      <Link to={`/changes/${c.change_id}#proposal-${c.proposal_id}`}>{c.change_id}</Link>
    </>
  );
}

/** Edit and Archive, or why they can't be used now. */
function Actions({ article, onDone }: { article: Article; onDone: () => void }) {
  const { name } = useName();
  const [message, setMessage] = useState("");

  if (article.archived) return null;
  const pending = article.pending_proposal;
  if (pending) {
    return (
      <p className="notice">
        A proposal for this article is waiting for review, so it can't be edited or archived until it is decided:{" "}
        <Link to={`/changes/${pending.change_id}#proposal-${pending.id}`}>open the proposal</Link>.
      </p>
    );
  }

  async function archive() {
    // The browser's own confirm dialog (UT-7): archiving hides the article from every answer.
    if (!window.confirm(`Archive "${article.title}"? It will be hidden from answers.`)) return;
    const result = await api.archiveArticle(article.id, name);
    if (result.ok) onDone();
    else setMessage(result.message);
  }

  return (
    <div className="actions">
      {name ? <Link className="button" to={`/articles/${article.id}/edit`}>Edit</Link> : <span className="muted">Type your name at the top to edit.</span>}
      <button disabled={!name} onClick={archive}>Archive</button>
      {message && <span className="error">{message}</span>}
    </div>
  );
}
