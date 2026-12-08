// The library (U-12): every article, filtered by category and searched by words or by ID. Archived ones come last.
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, type SearchBy } from "../api";
import { useLoad } from "../load";

export default function LibraryPage() {
  // `typed` is what is in the box; `q` is what was searched. Searching on submit, not on every key,
  // so answers can't come back out of order and show results for an older word.
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  // Same as with the words: the choice in the menu takes effect on submit, together with what was typed.
  const [typedBy, setTypedBy] = useState<SearchBy>("text");
  const [by, setBy] = useState<SearchBy>("text");
  const [category, setCategory] = useState("");
  const categories = useLoad(api.categories, []);
  const { data, error } = useLoad(() => api.articles(q, by, category), [q, by, category]);

  function search(event: FormEvent) {
    event.preventDefault();
    setQ(typed.trim());
    setBy(typedBy);
  }

  return (
    <>
      <h1>Library</h1>
      <form className="filters" onSubmit={search}>
        <select value={typedBy} aria-label="Search by" onChange={(e) => setTypedBy(e.target.value as SearchBy)}>
          <option value="text">Search by text</option>
          <option value="id">Search by ID</option>
        </select>
        <input
          type="search"
          value={typed}
          maxLength={200}
          placeholder={typedBy === "id" ? "e.g. kb-024 or 024" : "Search words, e.g. Gantt"}
          onChange={(e) => setTyped(e.target.value)}
        />
        <button type="submit">Search</button>
        <select value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">All categories</option>
          {(categories.data ?? []).map((c) => <option key={c}>{c}</option>)}
        </select>
      </form>
      {error && <p className="error">{error}</p>}
      {data && <p className="muted">{data.length} {data.length === 1 ? "article" : "articles"}.</p>}
      {data?.map((a) => (
        <Link key={a.id} to={`/articles/${a.id}`} className={`card row${a.archived ? " archived" : ""}`}>
          <span className="id">{a.id}</span>
          <span className="title">{a.title}</span>
          <span className="muted">{a.category}{a.tags.length > 0 && ` · ${a.tags.join(", ")}`}</span>
          {a.archived && <span className="status">archived</span>}
        </Link>
      ))}
    </>
  );
}
