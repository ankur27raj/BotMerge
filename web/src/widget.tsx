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

interface Reply {
  answer: string;
  kind: "static" | "live" | "combined" | "abstain";
  citations: string[];
}
type Message = {
  side: "question" | "reply";
  text: string;
  kind?: Reply["kind"];
  citations?: string[];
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
    const value = question.trim();
    if (!value || !token || waiting.current) return;
    const originalIdentity = identity.current;
    waiting.current = true;
    setPending(true);
    setError("");
    setQuestion("");
    setMessages((old) => [...old, { side: "question", text: value }]);
    try {
      const result = await api<Reply>(
        "/v1/widget/" + encodeURIComponent(botId) + "/messages",
        { question: value },
        token,
      );
      if (identity.current !== originalIdentity) return;
      setMessages((old) => [
        ...old,
        {
          side: "reply",
          text: result.answer,
          kind: result.kind,
          citations: result.citations,
        },
      ]);
    } catch (err) {
      if (identity.current !== originalIdentity) return;
      setError(textError(err));
      setQuestion(value);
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
            <p>{m.text}</p>
            {(m.kind === "live" || m.kind === "combined") && (
              <span className="answer-source">Live API result</span>
            )}
            {m.citations?.map((c, j) =>
              webLink(c) ? (
                <a
                  key={j}
                  href={webLink(c)}
                  className="answer-source"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Website source{m.citations!.length > 1 ? " " + (j + 1) : ""}
                </a>
              ) : (
                <span key={j} className="answer-source">
                  {c}
                </span>
              ),
            )}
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
