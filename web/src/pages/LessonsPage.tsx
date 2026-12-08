// The lessons screen (learning/spec.md M-43): every active lesson, newest first, each with Delete.
// No editing: a wrong lesson is deleted, and the next reject teaches the right one.
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useLoad } from "../load";
import { useName } from "../name";

export default function LessonsPage() {
  const { name } = useName();
  const { data, error, reload } = useLoad(api.lessons, []);
  const [message, setMessage] = useState("");

  async function remove(id: number) {
    const result = await api.deleteLesson(id, name);
    if (result.ok) {
      setMessage("");
      reload();
    } else setMessage(result.message);
  }

  return (
    <>
      <h1>Lessons</h1>
      <p className="muted">
        Every lesson here is given to the model each time it makes proposals. Delete one that is wrong or out of date.
      </p>
      {!name && <p className="muted">Type your name at the top to delete a lesson.</p>}
      {error && <p className="error">{error}</p>}
      {message && <p className="error">{message}</p>}
      {data?.length === 0 && (
        <p className="muted">No lessons yet. They come from rejected proposals' reasons and from lessons written when editing.</p>
      )}
      {data?.map((lesson) => (
        <div key={lesson.id} className="card">
          <div>{lesson.text}</div>
          <div className="muted">
            Lesson {lesson.id} · {lesson.created_by} · {new Date(lesson.created_at).toLocaleString()} · from{" "}
            <Link to={`/changes/${encodeURIComponent(lesson.change_id)}#proposal-${lesson.proposal_id}`}>
              {lesson.change_id}, proposal {lesson.proposal_id}
            </Link>{" "}
            <button disabled={!name} onClick={() => remove(lesson.id)}>Delete</button>
          </div>
        </div>
      ))}
    </>
  );
}
