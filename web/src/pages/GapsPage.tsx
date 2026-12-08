// The gaps list (U-15): every declined question the support agent chose to add (U-16), newest first. Read only.
import { api, type Gap } from "../api";
import { useLoad } from "../load";

const WHY: Record<Gap["reason"], string> = {
  not_covered: "not covered by the articles",
  not_verified: "couldn't be verified",
};

export default function GapsPage() {
  const { data, error } = useLoad(api.gaps, []);

  return (
    <>
      <h1>Gaps</h1>
      <p className="muted">Questions the support agent couldn't answer, added from the Ask screen. They show where the articles fall short.</p>
      {error && <p className="error">{error}</p>}
      {data?.length === 0 && <p className="muted">No gaps yet.</p>}
      {data?.map((g, i) => (
        <div key={i} className="card">
          <div>{g.question}</div>
          <div className="muted">
            {new Date(g.asked_at).toLocaleString()} · {WHY[g.reason]}
          </div>
        </div>
      ))}
    </>
  );
}
