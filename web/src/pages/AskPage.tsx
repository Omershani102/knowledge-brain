// The ask screen (U-16): a conversation with the support agent. The screen keeps the conversation and
// sends it with every question; the server keeps nothing. It lives while the page is open.
import { useEffect, useRef, useState, type FormEvent } from "react";
import Markdown from "react-markdown";
import { Link } from "react-router-dom";
import { api, type AskReply, type Turn } from "../api";

type Exchange = { asked: string; reply: AskReply | null }; // reply is null while waiting

const LABEL: Record<AskReply["kind"], string> = {
  answered: "Answered",
  chat: "Replied to",
  declined: "Couldn't answer",
  failed: "Asked",
};

// A decline asks whether to add the gap (U-16); this is where the answer to that question stands.
type GapChoice = "open" | "adding" | "added" | "not_added" | "add_failed";

export default function AskPage() {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [typed, setTyped] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const waiting = exchanges.length > 0 && exchanges[exchanges.length - 1].reply === null;

  // Keep the newest message in view. A block body, so scrollIntoView's return isn't taken as a cleanup.
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [exchanges]);

  async function ask(event: FormEvent) {
    event.preventDefault();
    const question = typed.trim();
    if (!question || waiting) return;
    // The turns so far, oldest first (UT-7). A failed reply is left out: it holds no answer to build on.
    const history: Turn[] = exchanges
      .filter((e) => e.reply && e.reply.kind !== "failed")
      .map((e) => ({ question: e.reply!.question, reply_text: e.reply!.text }));
    setTyped("");
    setExchanges([...exchanges, { asked: question, reply: null }]);
    const reply = await api.ask(question, history);
    setExchanges((current) => current.map((e, i) => (i === current.length - 1 ? { ...e, reply } : e)));
  }

  return (
    <>
      <div className="chat-head">
        <h1>Ask</h1>
        <button onClick={() => setExchanges([])} disabled={waiting || exchanges.length === 0}>New conversation</button>
      </div>
      <div className="chat">
        {exchanges.length === 0 && <p className="muted">Ask a question about TaskFlow. Answers come only from the live help-center articles, with their sources.</p>}
        {exchanges.map((e, i) => (
          <div key={i}>
            <div className="bubble mine">{e.asked}</div>
            {e.reply ? <ReplyBubble reply={e.reply} /> : <div className="bubble muted">Thinking…</div>}
          </div>
        ))}
        <div ref={bottom} />
      </div>
      <form className="ask-form" onSubmit={ask}>
        <input value={typed} maxLength={1000} placeholder="Type a question" onChange={(e) => setTyped(e.target.value)} disabled={waiting} />
        <button type="submit" disabled={waiting || !typed.trim()}>Send</button>
      </form>
    </>
  );
}

function ReplyBubble({ reply }: { reply: AskReply }) {
  const [choice, setChoice] = useState<GapChoice>("open");

  async function addGap() {
    setChoice("adding");
    const result = await api.addGap(reply.question, reply.gap_reason!);
    setChoice(result.ok ? "added" : "add_failed");
  }

  return (
    <div className={`bubble ${reply.kind}`}>
      {/* The full question the agent answered, so a follow-up's meaning can be checked (A-8). */}
      <div className="muted small">{LABEL[reply.kind]}: {reply.question}</div>
      <Markdown>{reply.text}</Markdown>
      {reply.sources.length > 0 && (
        <ol className="sources">
          {reply.sources.map((s) => (
            <li key={s.number} value={s.number}>
              <Link to={s.link}>{s.article_id}: {s.title}</Link>
            </li>
          ))}
        </ol>
      )}
      {reply.kind === "declined" && reply.gap_reason && (
        <div className="gap-choice">
          {choice === "added" && <span className="muted small">Added to the gaps list.</span>}
          {choice === "not_added" && <span className="muted small">Not added.</span>}
          {choice === "add_failed" && <span className="muted small">Couldn't add it. Retry.</span>}
          {(choice === "open" || choice === "adding" || choice === "add_failed") && (
            <>
              <button onClick={addGap} disabled={choice === "adding"}>Yes</button>
              {choice !== "add_failed" && (
                <button onClick={() => setChoice("not_added")} disabled={choice === "adding"}>No</button>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
