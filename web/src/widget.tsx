import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { api, textError, webLink } from "./api";
import { HostBinding } from "./host-binding";
import { Alert, Brand } from "./common";

interface AnswerPart {
  kind: "knowledge" | "live";
  text: string;
  citations: string[];
}

interface Reply {
  confirmation?: string;
  parts?: AnswerPart[];
  answer: string;
  kind: "static" | "live" | "combined" | "abstain" | "direct" | "clarify";
  citations: string[];
}
type Message = {
  consent?: {question:string;confirmation:string};
  side: "question" | "reply";
  text: string;
  kind?: Reply["kind"];
  citations?: string[];
  parts?: AnswerPart[];
};

export function Chat({ botId }: { botId: string }) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [token, setToken] = useState("");
  const waiting = useRef(false);
  const identity = useRef(0);
  const changedIdentity = useCallback(() => {
    identity.current++;
    setMessages([]);
    setQuestion("");
    setError("");
  }, []);
  const [error, setError] = useState("");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    document.title = "Customer chat · BotMerge";
    const params = new URLSearchParams(location.hash.slice(1));
    const invite = params.get("bm-invite");
    if (invite !== null)
      history.replaceState(
        history.state,
        "",
        location.pathname + location.search,
      );
    if (window.parent !== window && !invite) {
      setError("Open the private visitor link from the site owner to start chat.");
      return;
    }
    let active = true;
    api<{ token: string }>(
      "/v1/widget/" + encodeURIComponent(botId) + "/sessions",
      { invite },
    )
      .then((result) => {
        if (active) setToken(result.token);
      })
      .catch((err) => {
        if (active)
          setError(
            textError(err) + " Open a fresh invitation from the chatbot owner.",
          );
      });
    return () => {
      active = false;
    };
  }, [botId]);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [messages, pending]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    await send(question.trim());
  }
  async function send(value:string, confirmation?:string) {
    if (!value || !token || waiting.current) return;
    const originalIdentity = identity.current;
    waiting.current = true;
    setPending(true);
    setError("");
    setQuestion("");
    setMessages((old) => [...old, { side: "question", text: confirmation ? "Allow this public lookup" : value }]);
    try {
      const result = await api<Reply>(
        "/v1/widget/" + encodeURIComponent(botId) + "/messages",
        { question: value, confirmation },
        token,
      );
      if (identity.current !== originalIdentity) return;
      setMessages((old) => [
        ...old,
        {
          side: "reply",
          text: result.answer,
          consent: result.confirmation ? {question:value, confirmation:result.confirmation} : undefined,
          kind: result.kind,
          citations: result.citations,
          parts: result.parts,
        },
      ]);
    } catch (err) {
      if (identity.current !== originalIdentity) return;
      setError(textError(err));
      // Return the unsent turn to the composer without duplicating it on retry.
      setMessages((old) => old.slice(0, -1));
      setQuestion((draft) => draft || value);
    } finally {
      waiting.current = false;
      setPending(false);
    }
  }
  return (
    <main className="chat">
      <header className="chat-head">
        <Brand />
        <span>Customer chat</span>
      </header>
      <HostBinding
        bot={botId}
        token={token}
        changedIdentity={changedIdentity}
      />
      <div
        className="chat-body"
        role="log"
        aria-label="Chat conversation"
        aria-live="polite"
      >
        {!messages.length && (
          <div className="greeting">
            <span className="mark small" aria-hidden="true">
              <i />
              <i />
            </span>
            <h1>How can we help?</h1>
            <p>Ask about this website or its published services.</p>
          </div>
        )}
        {messages.map((m, i) => (
          <article
            className={"bubble " + m.side}
            key={i}
            aria-label={m.side === "question" ? "You" : "Assistant"}
          >
            {(m.kind === "live" || m.kind === "combined") && (
              <span className="answer-source">Live API result</span>
            )}
            {m.parts?.length || m.citations?.length ? (
              (m.parts ?? [{
                text: m.text,
                kind: m.kind === "static" ? "knowledge" : m.kind,
                citations: m.citations ?? [],
              }]).map((part, j) => (
                <div key={j} data-evidence-kind={part.kind}>
                  <p>{part.text}</p>
                  {part.citations.map((citation, k) => {
                    const href = webLink(citation);
                    if (!href) return <span key={k} className="answer-source">{citation}</span>;
                    const label = part.kind === "live" ? "API source"
                      : part.kind === "knowledge" ? "Website source" : "Source";
                    return (
                      <a key={k} href={href} className="answer-source"
                        target="_blank" rel="noopener noreferrer">
                        {label}
                      </a>
                    );
                  })}
                </div>
              ))
            ) : <p>{m.text}</p>}
            {m.consent && i===messages.length-1 && <button disabled={pending}
              onClick={()=>void send(m.consent!.question,m.consent!.confirmation)}>
              Allow this public lookup
            </button>}
          </article>
        ))}
        {!token && !error && <p role="status">Opening chat…</p>}
        {pending && <p role="status">Checking your question…</p>}
        <div ref={end} />
      </div>
      <form onSubmit={submit} className="chat-compose">
        <Alert message={error} />
        <label className="sr-only" htmlFor="message">
          Message
        </label>
        <div>
          <input
            id="message"
            disabled={!token}
            maxLength={500}
            required
            autoComplete="off"
            placeholder="Ask a question…"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <button disabled={!token || pending || !question.trim()}>Send</button>
        </div>
      </form>
    </main>
  );
}
