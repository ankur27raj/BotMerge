import { useState, type FormEvent } from "react";
import { api, textError, type Account } from "./api";
import { Alert } from "./common";

type Challenge = { challenge: string; path: string };

function SiteVerification({ verified }: { verified: () => Promise<void> }) {
  const [website, setWebsite] = useState("");
  const [proof, setProof] = useState<Challenge | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const button = (event.nativeEvent as SubmitEvent)
      .submitter as HTMLButtonElement;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      if (button?.value === "verify") {
        await api("/v1/sites/verify", { website: website.trim() });
        await verified();
        setProof(null);
        setNotice("Website verified.");
      } else {
        setProof(
          await api<Challenge>("/v1/sites", { website: website.trim() }),
        );
      }
    } catch (err) {
      setError(textError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="panel form-panel" onSubmit={submit}>
      <h2>Verify a website</h2>
      <label>
        Website origin
        <input
          type="url"
          required
          value={website}
          disabled={busy}
          onChange={(e) => {
            setWebsite(e.target.value);
            setProof(null);
            setNotice("");
            setError("");
          }}
        />
      </label>
      {proof && (
        <div className="proof">
          <p>
            Place a plain text file at <code>{proof.path}</code> on this
            website. Use the following text as its contents, then select Verify
            website.
          </p>
          <label>
            Verification file contents
            <textarea readOnly rows={2} value={proof.challenge} />
          </label>
        </div>
      )}
      <Alert message={error} />
      {notice && <p role="status">{notice}</p>}
      <div className="actions">
        <button value="challenge" disabled={busy}>
          Get verification file
        </button>
        <button className="secondary" value="verify" disabled={busy}>
          Verify website
        </button>
      </div>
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
            Verified website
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
        <p>Verify a website to register an API source.</p>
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
          <h2>Verified websites</h2>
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
      <SiteVerification verified={refresh} />
      <RegisterSource account={account} registered={refresh} />
    </>
  );
}
