// Manual edit of an article (U-10): the one editor, filled in with the live version; Save makes a new version.
// With ?from=N it is a restore (U-21, M-18): filled in with version N, and Save records which version it brings back.
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, type Content } from "../api";
import EditorForm from "../components/EditorForm";
import { useLoad } from "../load";
import { useName } from "../name";

export default function EditorPage() {
  const { id = "" } = useParams();
  const { name } = useName();
  const navigate = useNavigate();
  const from = useSearchParams()[0].get("from");
  const restoredFrom = from === null ? null : Number(from);
  const { data, error } = useLoad(
    () => Promise.all([api.article(id), restoredFrom === null ? null : api.version(id, restoredFrom)]),
    [id, restoredFrom],
  );
  const back = () => navigate(`/articles/${id}`);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  const [article, old] = data;

  // Someone may open this address directly; the server refuses these too (UI-20), this only says why first.
  if (article.archived || article.pending_proposal) {
    return (
      <p className="notice">
        This article can't be edited now. <Link to={`/articles/${id}`}>Back to the article</Link>.
      </p>
    );
  }

  const source = old ?? article;
  const initial: Content = { title: source.title, category: source.category, tags: source.tags, body: source.body };
  async function save(content: Content) {
    const result = await api.editArticle(id, name, content, restoredFrom);
    if (result.ok) back();
    return result;
  }

  return (
    <>
      <Link to={`/articles/${id}`}>← {article.title}</Link>
      <h1>{old ? `Restore version ${old.version} of ${article.id}` : `Edit ${article.id}`}</h1>
      <p className="muted">
        {old && `Filled in with version ${old.version}. `}
        Saving makes version {article.version + 1}, live at once and used by the support agent.
      </p>
      {!name && <p className="notice">Type your name at the top to save.</p>}
      <EditorForm initial={initial} submitLabel="Save" onSubmit={save} onCancel={back} disabled={!name} />
    </>
  );
}
