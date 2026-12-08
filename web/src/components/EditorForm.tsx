// The one editor (U-10): manual edit and edit-and-accept both use it, with a different button.
import { useState, type FormEvent } from "react";
import { api, type ActionResult, type Content } from "../api";
import { useLoad } from "../load";

type Props = {
  initial: Content;
  submitLabel: string;
  onSubmit: (content: Content, lesson: string) => Promise<ActionResult>;
  onCancel: () => void;
  disabled?: boolean; // e.g. no name typed yet (U-2)
  withLesson?: boolean; // edit-and-accept asks for an optional lesson (learning/spec.md M-36)
};

export default function EditorForm({ initial, submitLabel, onSubmit, onCancel, disabled = false, withLesson = false }: Props) {
  const categories = useLoad(api.categories, []);
  const [title, setTitle] = useState(initial.title);
  const [category, setCategory] = useState(initial.category);
  const [tags, setTags] = useState(initial.tags.join(", "));
  const [body, setBody] = useState(initial.body);
  const [lesson, setLesson] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault(); // the browser would otherwise reload the page
    setBusy(true);
    const tagList = tags.split(",").map((t) => t.trim()).filter(Boolean);
    const result = await onSubmit({ title, category, tags: tagList, body }, lesson.trim());
    setBusy(false);
    if (!result.ok) setMessage(result.message);
  }

  return (
    <form className="editor" onSubmit={submit}>
      <label>Title<input value={title} maxLength={200} required onChange={(e) => setTitle(e.target.value)} /></label>
      <label>
        Category
        <select value={category} onChange={(e) => setCategory(e.target.value)}>
          {(categories.data ?? [category]).map((c) => <option key={c}>{c}</option>)}
        </select>
      </label>
      <label>Tags (comma separated)<input value={tags} onChange={(e) => setTags(e.target.value)} /></label>
      <label>Body (Markdown)<textarea value={body} rows={14} maxLength={20000} required onChange={(e) => setBody(e.target.value)} /></label>
      {withLesson && (
        <label>
          Lesson for future proposals (optional)
          <input value={lesson} maxLength={1000} placeholder="When ..., do ..." onChange={(e) => setLesson(e.target.value)} />
        </label>
      )}
      {message && <p className="error">{message}</p>}
      <div className="actions">
        <button type="submit" disabled={busy || disabled}>{busy ? "Saving…" : submitLabel}</button>
        <button type="button" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </form>
  );
}
