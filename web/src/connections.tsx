import { useState, type FormEvent } from "react";
import { api, textError, type Account } from "./api";
import { Alert } from "./common";

function RegisterWebsite({ refresh }: { refresh: () => Promise<void> }) {
  const [website, setWebsite] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await api<{ website: string }>("/v1/sites", {
        website: website.trim(),
      });
      await refresh();
      setWebsite("");
      setNotice("Registered " + result.website + ".");
    } catch (err) {
      setError(textError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="panel form-panel" onSubmit={submit}>
      <h2>Register a website</h2>
      <label>
        Website origin
        <input
          type="url"
          required
          placeholder="https://example.com"
          value={website}
          disabled={busy}
          onChange={(e) => {
            setWebsite(e.target.value);
            setNotice("");
            setError("");
          }}
        />
      </label>
      <Alert message={error} />
      {notice && <p role="status">{notice}</p>}
      <button disabled={busy}>Register website</button>
    </form>
  );
}

function RegisterSource({
  account,
  registered,
}: {
  account: Account;
  registered: () => Promise<void>;
}) {
  const [choice, setChoice] = useState("");
  const [source, setSource] = useState("");
  const [origin, setOrigin] = useState("");
  const [validation, setValidation] = useState<File | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [authorized, setAuthorized] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const website =
    account.sites.find((s) => s.url === choice)?.url ??
    account.sites[0]?.url ??
    "";
  const version = account.sites.find(site => site.url===website)?.versions?.[source.trim()];
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!file || !authorized || !website || busy) return;
    const form = e.currentTarget;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      if (!/\.(json|ya?ml)$/i.test(file.name))
        throw new Error("Choose an OpenAPI JSON or YAML file.");
      if (file.size > 1024 * 1024)
        throw new Error("The OpenAPI document must be 1 MiB or smaller.");
      const spec = await file.text();
      if (validation && validation.size > 6000)
        throw new Error("Validation receipt exceeds 6 KB.");
      const result = await api<{changed_paths?:string[]}>("/v1/sources", {
        ...(version ? {expected_version:version}:{}),
        website,
        source: source.trim(),
        origin: origin.trim(),
        spec,
        ...(validation ? { validation: (await validation.text()).trim() } : {}),
        authorized,
      });
      await registered();
      setNotice(version ? "Updated " + source.trim() + ". Changed paths: " + (result.changed_paths?.join(", ") || "none") : "Registered " + source.trim() + ".");
      form.reset();
      setSource("");
      setOrigin("");
      setFile(null);
      setValidation(null);
      setAuthorized(false);
    } catch (err) {
      setError(textError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="panel form-panel" onSubmit={submit}>
      <h2>Register an API source</h2>
      {website ? (
        <>
          <label>
            Registered website
            <select
              value={website}
              disabled={busy}
              onChange={(e) => {
                setChoice(e.target.value);
                setAuthorized(false);
              }}
            >
              {account.sites.map((s) => (
                <option key={s.url}>{s.url}</option>
              ))}
            </select>
          </label>
          <label>
            Source identifier
            <input
              required
              value={source}
              disabled={busy}
              onChange={(e) => {
                setSource(e.target.value);
                setAuthorized(false);
              }}
            />
          </label>
          <label>
            API origin
            <input
              type="url"
              required
              value={origin}
              disabled={busy}
              onChange={(e) => {
                setOrigin(e.target.value);
                setAuthorized(false);
              }}
            />
          </label>
          <label>
            OpenAPI document (JSON or YAML, up to 1 MiB)
            <input
              type="file"
              required
              accept=".json,.yaml,.yml"
              disabled={busy}
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setAuthorized(false);
              }}
            />
          </label>
          <label>
            Signed two-user validation receipt (protected test reads only)
            <input
              type="file"
              disabled={busy}
              onChange={(e) => {
                setValidation(e.target.files?.[0] ?? null);
                setAuthorized(false);
              }}
            />
          </label>
          <label className="check">
            <input
              type="checkbox"
              required
              checked={authorized}
              disabled={busy}
              onChange={(e) => setAuthorized(e.target.checked)}
            />
            I have business authority to register this API origin and its
            synthetic specification for discovery.
          </label>
          <button disabled={busy || !authorized || !file}>
            {version ? "Update version " + version : "Register source"}
          </button>
        </>
      ) : (
        <p>Register a website to add an API source.</p>
      )}
      <Alert message={error} />
      {notice && <p role="status">{notice}</p>}
    </form>
  );
}

export function Connections({
  account,
  refresh,
  back,
}: {
  account: Account;
  refresh: () => Promise<void>;
  back: () => void;
}) {
  return (
    <>
      <button className="back" onClick={back}>
        All chatbots
      </button>
      <h1>Sites and sources</h1>
      {account.sites.length > 0 && (
        <section className="panel form-panel">
          <h2>Registered websites</h2>
          {account.sites.map((s) => (
            <div key={s.url}>
              <strong>{s.url}</strong>
              <p>
                {s.sources.length
                  ? s.sources.join(", ")
                  : "No API sources registered."}
              </p>
            </div>
          ))}
        </section>
      )}
      <RegisterWebsite refresh={refresh} />
      <RegisterSource account={account} registered={refresh} />
    </>
  );
}
