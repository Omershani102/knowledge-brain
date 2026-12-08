// One version of an article (U-20): its content and what changed from the version before.
import Markdown from "react-markdown";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import Diff from "../components/Diff";
import VersionHow from "../components/VersionHow";
import { useLoad } from "../load";

export default function VersionPage() {
  const { id = "", n = "" } = useParams();
  const number = Number(n);
  // The article too, for its live title in the back link.
  const { data, error } = useLoad(() => Promise.all([api.version(id, number), api.article(id)]), [id, number]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  const [version, article] = data;

  return (
    <>
      <Link to={`/articles/${id}`}>← {article.title}</Link>
      <h1>
        {id}, version {version.version}
        {version.live && " (live)"}
      </h1>
      <p className="muted">
        <VersionHow v={version} />
      </p>
      {version.version > 1 && (
        <>
          <h2>What changed from version {version.version - 1}</h2>
          {version.changed_fields.length > 0 && <p>Also changed: {version.changed_fields.join(", ")}.</p>}
          {version.diff.some((line) => line.kind !== "same") ? <Diff lines={version.diff} /> : <p className="muted">The text didn't change.</p>}
        </>
      )}
      <h2>{version.title}</h2>
      <p className="muted">
        {version.category}
        {version.tags.length > 0 && ` · ${version.tags.join(", ")}`}
      </p>
      <article className="card markdown">
        <Markdown>{version.body}</Markdown>
      </article>
    </>
  );
}
