// Manual edit of an article (U-10): the one editor, filled in with the live version; Save makes a new version.
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type Content } from "../api";
import EditorForm from "../components/EditorForm";
import { useLoad } from "../load";
import { useName } from "../name";

export default function EditorPage() {
  const { id = "" } = useParams();
  const { name } = useName();
  const navigate = useNavigate();
  const { data, error } = useLoad(() => api.article(id), [id]);
  const back = () => navigate(`/articles/${id}`);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;

  // Someone may open this address directly; the server refuses these too (UI-20), this only says why first.
  if (data.archived || data.pending_proposal) {
    return (
      <p className="notice">
        This article can't be edited now. <Link to={`/articles/${id}`}>Back to the article</Link>.
      </p>
    );
  }

  const initial: Content = { title: data.title, category: data.category, tags: data.tags, body: data.body };
  async function save(content: Content) {
    const result = await api.editArticle(id, name, content);
    if (result.ok) back();
    return result;
  }

  return (
    <>
      <Link to={`/articles/${id}`}>← {data.title}</Link>
      <h1>Edit {data.id}</h1>
      <p className="muted">Saving makes version {data.version + 1}, live at once and used by the support agent.</p>
      {!name && <p className="notice">Type your name at the top to save.</p>}
      <EditorForm initial={initial} submitLabel="Save" onSubmit={save} onCancel={back} disabled={!name} />
    </>
  );
}
