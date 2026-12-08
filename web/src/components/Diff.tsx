// The diff line by line over the full article, like GitHub (U-6). The server already split it (UT-5).
import type { DiffLine } from "../api";

const SIGN = { same: " ", removed: "-", added: "+" } as const;

export default function Diff({ lines }: { lines: DiffLine[] }) {
  return (
    <div className="diff">
      {lines.map((line, i) => (
        <div key={i} className={`diff-line ${line.kind}`}>
          <span className="diff-sign">{SIGN[line.kind]}</span>
          <span className="diff-text">
            {line.segments.map((s, j) => (s.changed ? <mark key={j}>{s.text}</mark> : <span key={j}>{s.text}</span>))}
          </span>
        </div>
      ))}
    </div>
  );
}
