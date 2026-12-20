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

import { Onboarding } from "./onboarding";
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
          <h1>Your bots</h1>
          <p>Sign in to create and manage your bots.</p>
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
  const [edits, setEdits] = useState<string[]>();
  const [filter, setFilter] = useState("");
  const fields = edits ?? p.fields;
  const options = p.review;
  const groups = new Map<string, string[]>();
  if (options) {
    for (const field of fields) {
      const link = options.links[field];
      if (!link?.parameter) continue;
      const values = groups.get(link.parameter) ?? [];
      values.push(link.value);
      groups.set(link.parameter, values);
    }
  }
  const query = options ? Object.fromEntries(groups) : (p.fixed_query ?? {});
  let warning = "";
  if (options) {
    if (!fields.length || fields.length > options.maximum)
      warning = `Select between 1 and ${options.maximum} fields.`;
    for (const [name, values] of groups) {
      const [min, max] = options.limits[name];
      if (values.length < min || values.length > max)
        warning = `Select ${min} to ${max} values for ${name}, or clear that group.`;
    }
  }
  function changeFields(next: string[] | undefined) {
    setAttest(false);
    setEdits(next);
  }
  const decide = (decision: "approved" | "rejected") =>
    mutate("/decisions", {
      id: p.id,
      revision,
      decision,
      attest: decision === "approved" && attest,
      ...(decision === "approved" && edits ? { fields } : {}),
      ...(decision === "rejected" &&
      p.status === "clarify" &&
      clarification.trim()
        ? { clarification: clarification.trim() }
        : {}),
    });
  const canApprove =
    review && !busy && p.status === "candidate" && p.decision !== "approved";
  const canReject =
    review && !busy && p.status !== "excluded" && p.status !== "pending" && p.decision !== "rejected";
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
      {p.origin && <p>API origin · {p.origin}</p>}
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
      {Object.keys(query).length > 0 && (
        <div className="operation-inputs">
          <strong>Fixed query parameters</strong>
          <ul>
            {Object.entries(query).map(([name, values]) => (
              <li key={name}><code>{name}</code> · {[...values].sort().join(", ")}</li>
            ))}
          </ul>
          <p className="help">The gateway adds these values to request the approved fields.</p>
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
          {fields.map((f) => (
            <code key={f}>{f}</code>
          ))}
        </p>
      )}
      {fields.some(f => p.unit_sources?.[f]) && (
        <p className="field-list">
          <strong>Unit labels included with these measurements</strong>{" "}
          {fields.map(f => p.unit_sources?.[f] && <code key={f}>{p.unit_sources[f]}</code>)}
        </p>
      )}
      {canApprove && options && options.fields.length > 1 && (
        <details className="field-review">
          <summary>Adjust fields ({fields.length} of {options.fields.length} selected)</summary>
          <label>
            Filter response fields
            <input type="search" value={filter} onChange={e => setFilter(e.target.value)} />
          </label>
          <div className="field-options">
            {options.fields.filter(f => f.toLowerCase().includes(filter.trim().toLowerCase())).map(f => (
              <label className="check" key={f}>
                <input
                  type="checkbox"
                  checked={fields.includes(f)}
                  onChange={e => changeFields(e.target.checked ? [...fields, f] : fields.filter(k => k !== f))}
                />
                <code>{f}</code>
              </label>
            ))}
          </div>
          <button className="secondary" onClick={() => changeFields(undefined)}>Restore defaults</button>
        </details>
      )}
      <Alert message={warning} />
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
            disabled={!!warning}
            checked={attest}
            onChange={(e) => setAttest(e.target.checked)}
          />
          I have business authority for this API origin. I confirm this
          read-only operation, selected fields and listed unit labels can be exposed to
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
              disabled={!attest || busy || !!warning}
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
      <p className="help">Refresh sources and review the resulting draft before publishing.</p>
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
  const [dynamicRevision, enableDynamic] = useState<number>();
  const [transfers,setTransfers]=useState<{revision:number;keys:string[]}>({revision:0,keys:[]});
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
          Close
        </button>
        <p role="status">Opening chatbot…</p>
        <Alert message={error} />
      </>
    );
  const extras = (
    account.sites.find((s) => s.url === bot.website)?.sources || []
  ).filter((s) => !bot.sources.includes(s));
  const selected = extras.includes(source) ? source : extras[0];
  const routes = bot.revision===transfers.revision ? transfers.keys : [];
  const canReview = bot.stage === "review";
  const canAddSource = canReview || bot.stage === "published";
  const remaining = bot.proposals.filter(
    (p) => p.status === "candidate" && !p.decision,
  ).length;
  return (
    <>
      <button className="back" onClick={back}>
        Close
      </button>
      <div className="page-head">
        <div>
          <h1>{bot.name}</h1>
          <p className="subtitle">{bot.website}</p>
        </div>
        <Status>{bot.stage}</Status>
      </div>
      <Alert message={error || bot.error || ""} />
      {bot.source_warning && !bot.error && <p role="status">{bot.source_warning}</p>}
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
              {bot.profile.domain?.purpose && <p>{bot.profile.domain.purpose}</p>}
              {bot.profile.terminology?.map((term, i) => (
                <p key={i}><strong>{term.entity}</strong> · {term.meaning}</p>
              ))}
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
              {canAddSource && bot.proposals.some(p=>p.status==="pending") && (
                <button disabled={busy} onClick={()=>void mutate("/continue",{revision:bot.revision})}>
                  Review next batch
                </button>
              )}
              {bot.proposals.map((p) => (
                <ProposalCard
                  key={p.id + "/" + bot.revision}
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
            {canReview && remaining === 0 && bot.proposals.some(p => p.chainable && p.decision === "approved") && (
              <div>
                <h3>Resolve missing inputs</h3>
                <label className="check">
                  <input type="checkbox" disabled={busy} checked={dynamicRevision === bot.revision}
                    onChange={e => enableDynamic(e.target.checked ? bot.revision : undefined)} />
                  Allow web search and chaining across the approved public reads below.
                </label>
                <p className="help">Visitors confirm the search terms and transfers. Wikipedia and Wikidata can supply public facts. Only approved public fields can feed another read.</p>
                <ul>{bot.proposals.filter(p => p.chainable && p.decision === "approved").map(p =>
                  <li key={p.id}>{p.origin}{p.path}</li>)}</ul>
              </div>
            )}
            {canReview && Object.entries(bot.routes ?? {}).map(([key,r])=>(
              <div key={key}>
                <h3>Optional public lookup</h3>
                <p>{r.lookup} at {r.from_origin} searches by {r.input}. Require one exact match on {r.match} before calling {r.target} at {r.to_origin}.</p>
                {!!r.qualifiers?.length && <p>Optional local matching fields · {r.qualifiers.join(", ")}</p>}
                <ul>{Object.entries(r.transfer).map(([arg,field])=>
                  <li key={arg}>{field} → {arg} ({r.types[arg]})</li>)}</ul>
                <label><input type="checkbox" checked={routes.includes(key)} disabled={busy || (!routes.includes(key) && routes.length>=8)}
                  onChange={e=>setTransfers({revision:bot.revision,keys:e.target.checked?[...routes,key]:routes.filter(k=>k!==key)})}/>
                  Allow this transfer after visitor confirmation. I verified the public fields have matching meanings and units.</label>
              </div>
            ))}
            {canReview && (
              <button
                disabled={busy || remaining > 0}
                onClick={() =>
                  void mutate("/publish", { revision: bot.revision, routes, dynamic_reads: dynamicRevision === bot.revision })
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

function BotDialog({
  close,
  children,
}: {
  close: () => void;
  children: React.ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);
  return (
    <dialog
      className="bot-dialog"
      ref={dialog}
      aria-label="Bot details"
      onCancel={close}
    >
      {children}
    </dialog>
  );
}

export function Dashboard() {
  const [account, setAccount] = useState<Account | null | undefined>(undefined);
  const [error, setError] = useState("");
  const [bots, setBots] = useState<Summary[]>();
  const [selected, setSelected] = useState<string>();
  const [creating, setCreating] = useState(location.hash === "#new");

  const expired = useCallback(() => {
    setAccount(null);
    setBots(undefined);
    setSelected(undefined);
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
    const update = () => {
      const next = location.hash === "#new";
      setCreating(next);
      setSelected(undefined);
      setError("");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  function home() {
    location.hash = "list";
  }

  const refresh = useCallback(async () => {
    try {
      setBots(await api<Summary[]>("/v1/bots"));
      setError("");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) expired();
      else setError(textError(err));
    }
  }, [expired]);

  const pending = bots?.some((bot) =>
    ["queued", "understanding", "mapping"].includes(bot.stage),
  );
  useEffect(() => {
    if (!account || creating || selected) return;
    void refresh();
    if (pending) {
      const timer = setInterval(refresh, 3000);
      return () => clearInterval(timer);
    }
  }, [account, creating, selected, pending, refresh]);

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
          <p role="status">Opening workspace…</p>
        )}
      </main>
    );
  if (!account) return <Login signedIn={setAccount} />;
  return (
    <div className="owner">
      <header className="top">
        <div className="shell bar">
          <a href="#list" aria-label="BotMerge home">
            <Brand />
          </a>
          {!account.open_dashboard && <button
            className="signout"
            onClick={async () => {
              try {
                await api("/v1/logout", {});
                expired();
                home();
              } catch (err) {
                setError(textError(err));
              }
            }}
          >
            Sign out
          </button>}
        </div>
      </header>
      <main className="shell content">
        <Alert message={error} />
        {creating ? (
          <Onboarding
            account={account}
            cancel={home}
            expired={expired}
            created={() => {
              setBots(undefined);
              home();
              void loadAccount();
            }}
          />
        ) : (
          <>
            <div className="home-heading">
              <h1>Your bots</h1>
              <button
                onClick={() => {
                  location.hash = "new";
                }}
              >
                <span aria-hidden="true">+</span> New bot
              </button>
            </div>
            {!bots && !error && <p role="status">Loading bots…</p>}
            {bots?.length === 0 && (
              <section className="panel empty">
                <span className="bot-icon" aria-hidden="true">
                  <i />
                </span>
                <h2>No bots yet</h2>
                <p>Choose New bot to start with a link or file.</p>
              </section>
            )}
            <section className="bot-list" aria-label="Your bots">
              {bots?.map((bot) => (
                <button
                  key={bot.id}
                  className="bot-row"
                  data-bot-id={bot.id}
                  onClick={() => setSelected(bot.id)}
                >
                  <span className="bot-icon" aria-hidden="true">
                    <i />
                  </span>
                  <strong>{bot.name}</strong>
                  <Status>{bot.stage}</Status>
                  <span className="chevron" aria-hidden="true" />
                </button>
              ))}
            </section>
            {selected && (
              <BotDialog close={() => setSelected(undefined)}>
                <BotView
                  key={selected}
                  id={selected}
                  account={account}
                  back={() => setSelected(undefined)}
                  changed={() => void refresh()}
                  expired={expired}
                />
              </BotDialog>
            )}
          </>
        )}
      </main>
    </div>
  );
}
