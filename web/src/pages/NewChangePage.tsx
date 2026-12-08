// The manual change form (U-14): the four fields of a feed change, all required. After sending, back to
// the home screen, where the change shows as "processing" and updates by itself (U-4).
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, CHANGE_TYPES, PLANS, type ChangeForm } from "../api";

export default function NewChangePage() {
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [changeType, setChangeType] = useState<ChangeForm["change_type"]>("update");
  const [plans, setPlans] = useState<string[]>([]);
  const [description, setDescription] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  function togglePlan(plan: string) {
    setPlans(plans.includes(plan) ? plans.filter((p) => p !== plan) : [...plans, plan]);
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    // The browser checks the text fields (`required`); checkboxes have no such check, so this one is ours.
    if (plans.length === 0) {
      setMessage("Choose at least one plan.");
      return;
    }
    setBusy(true);
    // Kept in the order of PLANS, whatever order they were ticked in.
    const result = await api.submitChange({
      title,
      change_type: changeType,
      plans_affected: PLANS.filter((p) => plans.includes(p)),
      description,
    });
    setBusy(false);
    if (result.ok) navigate("/");
    else setMessage(result.message);
  }

  return (
    <>
      <h1>New change</h1>
      <p className="muted">Describe a product change as a release note would. It is processed as soon as it is sent.</p>
      <form className="editor" onSubmit={send}>
        <label>Title<input value={title} maxLength={200} required onChange={(e) => setTitle(e.target.value)} /></label>
        <label>
          Type
          <select value={changeType} onChange={(e) => setChangeType(e.target.value as ChangeForm["change_type"])}>
            {CHANGE_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </select>
        </label>
        <fieldset className="plans">
          <legend>Plans affected</legend>
          {PLANS.map((p) => (
            <label key={p}>
              <input type="checkbox" checked={plans.includes(p)} onChange={() => togglePlan(p)} /> {p}
            </label>
          ))}
        </fieldset>
        <label>
          Description
          <textarea value={description} rows={8} maxLength={5000} required onChange={(e) => setDescription(e.target.value)} />
        </label>
        {message && <p className="error">{message}</p>}
        <div className="actions">
          <button type="submit" disabled={busy}>{busy ? "Sending…" : "Send"}</button>
        </div>
      </form>
    </>
  );
}
