import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  api,
  ApiError,
  textError,
  webLink,
  type Account,
  type Detail,
  type Summary,
  type Proposal,
} from "./api";
import { Alert, Brand, Status } from "./common";

import { Connections } from "./connections";
import { readDocuments } from "./documents";

function Login({ signedIn }: { signedIn: (a: Account) => void }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/v1/login", { password });
      signedIn(await api<Account>("/v1/me"));
    } catch (err) {
      setError(textError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="login">
      <section className="login-brand">
        <Brand />
        <div>
          <p className="eyebrow">Owner workspace</p>
          <h1>
            Chatbot review
            <br />
            and publication
          </h1>
          <p>
            Review the knowledge and API capabilities your chatbot can share
            with customers.
          </p>
        </div>
      </section>
      <form onSubmit={submit} className="login-form">
        <h2>Sign in</h2>
        <label>
          Owner password
          <input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <Alert message={error} />
        <button type="submit" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}

function Setup({
  account,
  created,
  back,
}: {
  account: Account;
  created: (id: string) => void;
  back: () => void;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [requestId] = useState(() => crypto.randomUUID());
  const [website, setWebsite] = useState(account.sites[0]?.url || "");
  const [sources, setSources] = useState<string[]>([]);
  const [authorized, setAuthorized] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const site = account.sites.find((s) => s.url === website);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await api<{ id: string }>("/v1/bots", {
        name: name.trim(),
        request_id: requestId,
        description: description.trim(),
        documents: await readDocuments(files),
        website,
        sources,
        authorized,
      });
      created(result.id);
    } catch (err) {
      setError(textError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button className="back" onClick={back}>
        All chatbots
      </button>
      <h1>New chatbot</h1>
      <form onSubmit={submit} className="panel form-panel">
        <label>
          Chatbot name
          <input
            required
            maxLength={80}
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Customer help"
          />
        </label>
        <label>
          Business description (optional)
          <textarea
            rows={3}
            maxLength={500}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
        <label>
          Supporting documents (optional)
          <input
            type="file"
            multiple
            accept=".pdf,.docx,.txt"
            aria-describedby="document-help"
            onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
          />
        </label>
        <p className="help" id="document-help">
          Use up to three synthetic PDF, DOCX or TXT files, each 512 KiB or
          smaller.
        </p>
        <label>
          Website
          <select
            value={website}
            required
            onChange={(e) => {
              setWebsite(e.target.value);
              setSources([]);
              setAuthorized(false);
            }}
          >
            {account.sites.map((s) => (
              <option key={s.url}>{s.url}</option>
            ))}
          </select>
        </label>
        {account.sites.length === 0 && (
          <p className="help">
            Register a website in <a href="#connections">Sites and sources</a>{" "}
            before starting onboarding.
          </p>
        )}
        <fieldset>
          <legend>API sources</legend>
          <p className="help">
            Select sources to discover live capabilities, or leave empty for
            website knowledge only.
          </p>
          {site?.sources.map((source) => (
            <label className="check" key={source}>
              <input
                type="checkbox"
                checked={sources.includes(source)}
                onChange={(e) =>
                  setSources((old) =>
                    e.target.checked
                      ? [...old, source]
                      : old.filter((s) => s !== source),
                  )
                }
              />
              {source}
            </label>
          ))}
        </fieldset>
        <label className="check">
          <input
            required
            type="checkbox"
            checked={authorized}
            onChange={(e) => setAuthorized(e.target.checked)}
          />
          I am authorized to onboard this website and the selected API sources.
        </label>
        <Alert message={error} />
        <div className="actions">
          <button disabled={busy || !authorized || !name.trim() || !site}>
            {busy ? "Starting…" : "Start onboarding"}
          </button>
          <button type="button" className="quiet" onClick={back}>
            Cancel
          </button>
        </div>
      </form>
    </>
  );
}

type Mutation = (path: string, body: Record<string, unknown>) => Promise<void>;

function ProposalCard({
  p,
  revision,
  mutate,
  busy,
  review,
}: {
  p: Proposal;
  revision: number;
  mutate: Mutation;
  busy: boolean;
  review: boolean;
}) {
  const [attest, setAttest] = useState(false);
  const [clarification, setClarification] = useState("");
  useEffect(() => setAttest(false), [p.id, p.decision]);
  const decide = (decision: "approved" | "rejected") =>
    mutate("/decisions", {
      id: p.id,
      revision,
      decision,
      attest: decision === "approved" && attest,
      ...(decision === "rejected" &&
      p.status === "clarify" &&
      clarification.trim()
        ? { clarification: clarification.trim() }
        : {}),
    });
  const canApprove =
    review && !busy && p.status === "candidate" && p.decision !== "approved";
  const canReject =
    review && !busy && p.status !== "excluded" && p.decision !== "rejected";
  return (
    <article className="proposal" data-path={p.path}>
      <div className="row">
        <span className="source">{p.source}</span>
        <Status>{p.decision ?? p.status}</Status>
      </div>
      <h3>{p.description || p.path}</h3>
      <code>
        {p.method} {p.path}
      </code>
      <p>{p.reason}</p>
      {p.inputs && p.inputs.length > 0 && (
        <div className="operation-inputs">
          <strong>Request parameters</strong>
          <ul>
            {p.inputs.map((input) => (
              <li key={input.location + ":" + input.name}>
                <code>{input.name}</code> · {input.location} ·{" "}
                {input.required ? "required" : "optional"}
              </li>
            ))}
          </ul>
        </div>
      )}
      {p.auth && p.auth.length > 0 && (
        <p className="field-list">
          <strong>Documented authentication</strong>
          {p.auth.map((scheme) => (
            <code key={scheme}>{scheme}</code>
          ))}
        </p>
      )}
      {p.fields?.length > 0 && (
        <p className="field-list">
          <strong>Response fields</strong>{" "}
          {p.fields.map((f) => (
            <code key={f}>{f}</code>
          ))}
        </p>
      )}
      {typeof p.evidence === "string" && p.evidence && (
        <p className="help">{p.evidence}</p>
      )}
      {p.clarification && (
        <div>
          <strong>Owner clarification</strong>
          <p>{p.clarification}</p>
        </div>
      )}
      {canReject && p.status === "clarify" && (
        <label>
          Clarification answer (optional)
          <textarea
            rows={2}
            maxLength={500}
            value={clarification}
            onChange={(e) => setClarification(e.target.value)}
          />
        </label>
      )}
      {canApprove && (
        <label className="check">
          <input
            type="checkbox"
            checked={attest}
            onChange={(e) => setAttest(e.target.checked)}
          />
          I have business authority for this API origin. I confirm this
          read-only operation and every listed response field can be exposed to
          {p.delegated ? " the authenticated record owner." : " the public."}
        </label>
      )}
      {p.active && (
        <button
          className="secondary"
          disabled={busy}
          onClick={() => {
            if (
              window.confirm(
                "Revoke published access to this operation immediately?",
              )
            )
              void mutate("/revoke", { revision, id: p.id });
          }}
        >
          Revoke access
        </button>
      )}
      {(canApprove || canReject) && (
        <div className="actions">
          {canApprove && (
            <button
              disabled={!attest || busy}
              onClick={() => void decide("approved")}
            >
              Approve
            </button>
          )}
          {canReject && (
            <button
              className="secondary"
              onClick={() => void decide("rejected")}
            >
              Reject
            </button>
          )}
        </div>
      )}
    </article>
  );
}

function KnowledgePanel({
  bot, mutate, busy,
}: {
  bot: Detail;
  mutate: Mutation;
  busy: boolean;
}) {
  const [mode, setMode] = useState("keep");
  const [files, setFiles] = useState<File[]>([]);
  const [passages, setPassages] = useState<{ text: string; source: string }[]>();
  const [error, setError] = useState("");
  async function preview() {
    try {
      setError("");
      setPassages(await api("/v1/bots/" + bot.id + "/knowledge"));
    } catch (err) {
      setError(textError(err));
    }
  }
  async function refresh() {
    try {
      setError("");
      const documents = mode === "keep" ? undefined : await readDocuments(mode === "remove" ? [] : files);
      await mutate("/knowledge", { revision: bot.revision, documents });
    } catch (err) {
      setError(textError(err));
    }
  }
  return (
    <section className="panel">
      <h2>Website and documents</h2>
      {bot.documents.length > 0 && <p>Current documents · {bot.documents.join(", ")}</p>}
      <button className="secondary" onClick={() => void preview()}>Preview draft passages</button>
      {passages && (
        <ul>
          {passages.map((p, i) => (
            <li key={i}>{p.text}<small> {p.source}</small></li>
          ))}
        </ul>
      )}
      <label>Documents for the next publication
        <select value={mode} onChange={(event) => setMode(event.target.value)}>
          <option value="keep">Keep current documents</option>
          <option value="replace">Replace all documents</option>
          {bot.documents.length > 0 && <option value="remove">Remove all documents</option>}
        </select>
      </label>
      {mode === "replace" && <label>Replacement documents
        <input type="file" multiple accept=".txt,.pdf,.docx" onChange={(e) => setFiles(Array.from(e.target.files || []))} />
      </label>}
      <p className="help">Refresh the website and review the resulting draft before publishing.</p>
      <button disabled={busy || (mode === "replace" && !files.length)} onClick={() => void refresh()}>Refresh knowledge</button>
      <Alert message={error} />
    </section>
  );
}

function BotView({
  id,
  account,
  back,
  changed,
  expired,
}: {
  id: string;
  account: Account;
  back: () => void;
  changed: () => void;
  expired: () => void;
}) {
  const [bot, setBot] = useState<Detail>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const operation = useRef(false);
  const [source, setSource] = useState("");
  const [authorized, setAuthorized] = useState(false);
  const [copied, setCopied] = useState(false);
  const path = "/v1/bots/" + encodeURIComponent(id);
  const refresh = useCallback(async () => {
    const value = await api<Detail>(path);
    setBot((old) => (old && old.revision > value.revision ? old : value));
  }, [path]);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const value = await api<Detail>(path);
        if (active)
          setBot((old) => (old && old.revision > value.revision ? old : value));
      } catch (err) {
        if (active && err instanceof ApiError && err.status === 401) expired();
        else if (active) setError(textError(err));
      } finally {
        if (active) timer = setTimeout(poll, 2000);
      }
    }
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [path, expired]);
  const mutate: Mutation = async (route, body) => {
    if (operation.current) return;
    operation.current = true;
    setBusy(true);
    setError("");
    try {
      await api(path + route, body);
      await refresh();
      changed();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) expired();
      else {
        setError(textError(err));
        if (err instanceof ApiError && err.status === 409)
          await refresh().catch(() => {});
      }
    } finally {
      operation.current = false;
      setBusy(false);
    }
  };
  if (!bot)
    return (
      <>
        <button className="back" onClick={back}>
          All chatbots
        </button>
        <p role="status">Opening chatbot…</p>
        <Alert message={error} />
      </>
    );
  const extras = (
    account.sites.find((s) => s.url === bot.website)?.sources || []
  ).filter((s) => !bot.sources.includes(s));
  const selected = extras.includes(source) ? source : extras[0];
  const canReview = bot.stage === "review";
  const canAddSource = canReview || bot.stage === "published";
  const remaining = bot.proposals.filter(
    (p) => p.status === "candidate" && !p.decision,
  ).length;
  return (
    <>
      <button className="back" onClick={back}>
        All chatbots
      </button>
      <div className="page-head">
        <div>
          <p className="eyebrow">Chatbot workspace</p>
          <h1>{bot.name}</h1>
          <p className="subtitle">{bot.website}</p>
        </div>
        <Status>{bot.stage}</Status>
      </div>
      <Alert message={error || bot.error || ""} />
      {bot.error && (
        <button
          disabled={busy}
          onClick={() => void mutate("/retry", { revision: bot.revision })}
        >
          Retry onboarding
        </button>
      )}
      {!canAddSource && !bot.error && (
        <div className="progress" role="status">
          Onboarding in progress · {bot.stage.replaceAll("_", " ")}
        </div>
      )}
      <div className="columns">
        <div className="stack">
          {bot.profile && (
            <section className="panel">
              <h2>Domain profile</h2>
              {bot.profile.journeys.map((j, i) => (
                <div className="journey" key={i}>
                  <h3>{j.task}</h3>
                  <blockquote>{j.quote}</blockquote>
                </div>
              ))}
              <details>
                <summary>Extracted facts ({bot.profile.facts?.length ?? 0})</summary>
                <ul>
                  {bot.profile.facts?.map((fact, i) => (
                    <li key={i}>
                      <strong>{fact.topic}</strong>
                      <blockquote>{fact.quote}</blockquote>
                    </li>
                  ))}
                </ul>
              </details>
              {bot.profile.gaps.length > 0 && (
                <details>
                  <summary>Knowledge gaps ({bot.profile.gaps.length})</summary>
                  <ul>
                    {bot.profile.gaps.map((g, i) => (
                      <li key={i}>{g}</li>
                    ))}
                  </ul>
                </details>
              )}
            </section>
          )}
          {bot.proposals.length > 0 && (
            <section>
              <h2>Capability review</h2>
              {bot.proposals.map((p) => (
                <ProposalCard
                  key={p.id}
                  p={p}
                  revision={bot.revision}
                  mutate={mutate}
                  busy={busy}
                  review={canReview}
                />
              ))}
            </section>
          )}
        </div>
        <aside className="stack">
          {(canAddSource || bot.stage === "failed") && <KnowledgePanel key={bot.revision} bot={bot} mutate={mutate} busy={busy} />}
          <section className="panel">
            <div className="row">
              <h2>Publication</h2>
              <Status>{bot.published ? "Live" : "Draft"}</Status>
            </div>
            <p>
              {bot.published
                ? "The published widget uses the approved website knowledge and capabilities."
                : "Publish the reviewed knowledge and approved capabilities to the widget."}
            </p>
            {canReview && remaining > 0 && (
              <p className="help">
                Review {remaining} pending{" "}
                {remaining === 1 ? "candidate" : "candidates"} to publish.
              </p>
            )}
            {canReview && (
              <button
                disabled={busy || remaining > 0}
                onClick={() =>
                  void mutate("/publish", { revision: bot.revision })
                }
              >
                {bot.published ? "Publish changes" : "Publish chatbot"}
              </button>
            )}
            {bot.published && (bot.versions || []).length>1 && <label>Restore published version
              <select value="" disabled={busy} onChange={event=>{
                const target=Number(event.target.value);
                if(target && window.confirm("Restore this version with only its still-authorized tools?"))
                  void mutate("/rollback",{revision:bot.revision,target});
              }}><option value="">Select a version</option>{bot.versions?.filter(v=>v!==bot.published_revision).map(v=><option key={v} value={v}>{v}</option>)}</select>
            </label>}
            {bot.published && !!bot.active_tools?.length && <details><summary>Active tool grants</summary>
              {bot.active_tools.map(tool=><button className="secondary" key={tool.id} disabled={busy} onClick={()=>{
                if(window.confirm("Withdraw this active grant immediately?")) void mutate("/withdraw",{revision:bot.revision,id:tool.id})
              }}>Withdraw {tool.name}</button>)}</details>}
            {bot.published && (
              <button
                className="secondary unpublish"
                disabled={busy}
                onClick={() => {
                  if (
                    window.confirm(
                      "Unpublish this chatbot and disable its live tools immediately?",
                    )
                  )
                    void mutate("/unpublish", { revision: bot.revision });
                }}
              >
                Unpublish
              </button>
            )}
            {bot.embed && (
              <>
                <label className="snippet">
                  Embed snippet
                  <textarea readOnly rows={4} value={bot.embed} />
                </label>
                <button
                  className="secondary"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(bot.embed!);
                      setCopied(true);
                    } catch {
                      setError("Select and copy the embed snippet.");
                    }
                  }}
                >
                  {copied ? "Copied" : "Copy snippet"}
                </button>
              </>
            )}
            {webLink(bot.host_url ?? bot.widget_url) && bot.published && (
              <a
                className="visit"
                target="_blank"
                rel="noopener noreferrer"
                href={webLink(bot.host_url ?? bot.widget_url)}
              >
                {bot.host_url ? "Open embedded demo" : "Preview chat"}
              </a>
            )}
          </section>
          <section className="panel">
            <h2>Connected sources</h2>
            {bot.sources.length ? (
              <ul>
                {bot.sources.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ul>
            ) : (
              <p>Website knowledge only</p>
            )}
            {extras.length > 0 && canAddSource && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void mutate("/sources", {
                    revision: bot.revision,
                    source: selected,
                    authorized,
                  });
                  setAuthorized(false);
                }}
              >
                <label>
                  Additional source
                  <select
                    value={selected}
                    onChange={(e) => {
                      setSource(e.target.value);
                      setAuthorized(false);
                    }}
                  >
                    {extras.map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                </label>
                <label className="check">
                  <input
                    type="checkbox"
                    required
                    checked={authorized}
                    onChange={(e) => setAuthorized(e.target.checked)}
                  />
                  I am authorized to connect this source.
                </label>
                <button className="secondary" disabled={busy || !authorized}>
                  Discover capabilities
                </button>
              </form>
            )}
          </section>
        </aside>
      </div>
    </>
  );
}

export function Dashboard() {
  const [account, setAccount] = useState<Account | null | undefined>(undefined);
  const [error, setError] = useState("");
  const [bots, setBots] = useState<Summary[]>([]);
  const [view, setView] = useState(location.hash.slice(1) || "list");
  const expired = useCallback(() => {
    setAccount(null);
    setBots([]);
    setError("");
  }, []);
  const loadAccount = useCallback(async () => {
    setError("");
    try {
      setAccount(await api<Account>("/v1/me"));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) expired();
      else setError(textError(err));
    }
  }, [expired]);
  useEffect(() => {
    void loadAccount();
  }, [loadAccount]);
  useEffect(() => {
    const update = () => setView(location.hash.slice(1) || "list");
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  const navigate = (next: string) => {
    location.hash = next;
    setView(next);
    setError("");
  };
  const refresh = useCallback(async () => {
    try {
      setBots(await api<Summary[]>("/v1/bots"));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) expired();
      else setError(textError(err));
    }
  }, [expired]);
  useEffect(() => {
    if (account) void refresh();
  }, [account, view, refresh]);
  if (account === undefined)
    return (
      <main className="shell">
        <Brand />
        {error ? (
          <>
            <Alert message={error} />
            <button onClick={() => void loadAccount()}>Retry</button>
          </>
        ) : (
          <p>Opening workspace…</p>
        )}
      </main>
    );
  if (!account) return <Login signedIn={setAccount} />;
  return (
    <>
      <header className="top">
        <div className="shell bar">
          <Brand />
          <span className="workspace">Owner workspace</span>
          <button
            className="signout"
            onClick={async () => {
              try {
                await api("/v1/logout", {});
                expired();
                navigate("list");
              } catch (err) {
                setError(textError(err));
              }
            }}
          >
            Sign out
          </button>
        </div>
      </header>
      <main className="shell content">
        <Alert message={error} />
        {view === "new" ? (
          <Setup
            account={account}
            back={() => navigate("list")}
            created={(id) => navigate(id)}
          />
        ) : view === "connections" ? (
          <Connections
            account={account}
            back={() => navigate("list")}
            refresh={loadAccount}
          />
        ) : view === "list" ? (
          <>
            <div className="page-head">
              <div>
                <p className="eyebrow">Workspace</p>
                <h1>Your chatbots</h1>
              </div>
              <div className="actions">
                <button
                  className="secondary"
                  onClick={() => navigate("connections")}
                >
                  Sites and sources
                </button>
                <button onClick={() => navigate("new")}>New chatbot</button>
              </div>
            </div>
            {bots.length === 0 ? (
              <section className="panel empty">
                <h2>No chatbots yet</h2>
                <p>
                  Connect a website to start reviewing knowledge and live
                  capabilities.
                </p>
              </section>
            ) : (
              <section className="bot-list" aria-label="Chatbots">
                {bots.map((b) => (
                  <button
                    className="bot-row"
                    key={b.id}
                    onClick={() => navigate(b.id)}
                  >
                    <span className="bot-monogram" aria-hidden="true">
                      {b.name[0]}
                    </span>
                    <strong>{b.name}</strong>
                    <Status>{b.stage}</Status>
                  </button>
                ))}
              </section>
            )}
          </>
        ) : (
          <BotView
            key={view}
            id={view}
            account={account}
            back={() => navigate("list")}
            changed={() => void refresh()}
            expired={expired}
          />
        )}
      </main>
    </>
  );
}
