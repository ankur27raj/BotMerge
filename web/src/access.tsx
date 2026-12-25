import { useEffect, useState, type FormEvent } from "react";
import { api, textError, type Account, type Detail } from "./api";
import { Alert, Brand } from "./common";
import { sourceURL } from "./onboarding";

export function Login({ signedIn }: { signedIn: (a: Account) => void }) {
  const [setup, setSetup] = useState<boolean>();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    api<{ available: boolean }>("/v1/setup")
      .then((r) => setSetup(r.available))
      .catch(() => setSetup(false));
  }, []);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fields = new FormData(e.currentTarget);
    if (setup && password !== fields.get("confirm"))
      return setError("Passwords do not match.");
    setBusy(true);
    setError("");
    try {
      await api(setup ? "/v1/setup" : "/v1/login", { password });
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
          <p>Manage the sources, permissions and websites your chatbots use.</p>
        </div>
      </section>
      <form className="login-form" onSubmit={submit}>
        <h2>{setup ? "Set up your workspace" : "Sign in"}</h2>
        {setup && <p>Choose an owner password with at least 12 characters.</p>}
        <label>
          Owner password
          <input
            type="password"
            autoComplete={setup ? "new-password" : "current-password"}
            minLength={12}
            maxLength={256}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {setup ? (
          <label>
            Confirm password
            <input
              type="password"
              name="confirm"
              autoComplete="new-password"
              required
            />
          </label>
        ) : (
          <details>
            <summary>Use an existing local password file</summary>
            <p className="help">
              Choose the owner-password file from your private workspace folder.
              You can change the password after signing in.
            </p>
            <input
              aria-label="Local password file"
              type="file"
              onChange={async (e) => {
                const f = e.target.files?.[0];
                if (!f) return;
                if (f.name !== "owner-password" || f.size > 256)
                  return setError(
                    "Choose your workspace’s owner-password file.",
                  );
                setPassword((await f.text()).trim());
                setError("");
              }}
            />
          </details>
        )}
        <Alert message={error} />
        <button type="submit" disabled={busy || setup === undefined}>
          {busy ? "Please wait…" : setup ? "Create workspace" : "Sign in"}
        </button>
      </form>
    </main>
  );
}

export function PasswordForm({ close }: { close: () => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function change(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fields = new FormData(e.currentTarget);
    const password = fields.get("password");
    if (password !== fields.get("confirm"))
      return setError("Passwords do not match.");
    setBusy(true);
    try {
      await api("/v1/password", { current: fields.get("current"), password });
      close();
    } catch (err) {
      setError(textError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="stack access-form" onSubmit={change}>
      <h2>Change password</h2>
      <p>
        Use at least 12 characters. This signs out all other owner sessions.
      </p>
      <label>
        Current password
        <input
          type="password"
          autoComplete="current-password"
          name="current"
          required
        />
      </label>
      <label>
        New password
        <input
          type="password"
          autoComplete="new-password"
          name="password"
          required
          minLength={12}
          maxLength={256}
        />
      </label>
      <label>
        Confirm password
        <input
          type="password"
          autoComplete="new-password"
          name="confirm"
          required
        />
      </label>
      <Alert message={error} />
      <div className="row">
        <button disabled={busy}>Save password</button>
        <button type="button" className="secondary" onClick={close}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export type Mutation = (
  path: string,
  body: Record<string, unknown>,
) => Promise<void>;

export function Installation({
  bot,
  account,
  mutate,
  busy,
}: {
  bot: Detail;
  account: Account;
  mutate: Mutation;
  busy: boolean;
}) {
  const [host, setHost] = useState(bot.website);
  const [error, setError] = useState("");
  const [link, setLink] = useState("");
  const [copied, setCopied] = useState("");
  const installed = bot.installation;
  async function invite() {
    setError("");
    setLink("");
    setCopied("");
    try {
      const result = await api<{ url: string }>(
        "/v1/bots/" + bot.id + "/invite",
        { revision: bot.revision },
      );
      setLink(result.url);
    } catch (e) {
      setError(textError(e));
    }
  }
  async function copy(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(value);
    } catch {
      setError("Select and copy the text above.");
    }
  }
  if (account.open_dashboard) return null;
  return (
    <div className="stack controls">
      <h3>Install on your website</h3>
      {!installed ? (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            setError("");
            try {
              const url = sourceURL(host, "website", account);
              if (!url || url.pathname !== "/")
                throw Error("Use the website homepage address.");
              void mutate("/installation", {
                action: "start",
                origin: url.origin,
                revision: bot.revision,
              });
            } catch (err) {
              setError(textError(err));
            }
          }}
        >
          <label>
            Widget website
            <input
              required
              value={host}
              placeholder="https://www.example.com"
              onChange={(e) => setHost(e.target.value)}
            />
          </label>
          <button className="secondary" disabled={busy}>
            Prepare installation
          </button>
        </form>
      ) : (
        <>
          <strong>
            {installed.verified ? "Verified" : "Awaiting verification"} ·{" "}
            {installed.origin}
          </strong>
          <p className="help">
            Paste this script into the homepage HTML before the closing body
            tag. Save the page, then verify it here. Verification lasts 30 days.
          </p>
          <label>
            Embed snippet
            <textarea rows={6} readOnly value={bot.embed ?? ""} />
          </label>
          <button className="secondary" onClick={() => copy(bot.embed!)}>
            {copied === bot.embed ? "Copied" : "Copy snippet"}
          </button>
          <button
            disabled={busy}
            className={installed.verified ? "secondary" : ""}
            onClick={() =>
              mutate("/installation", {
                action: "verify",
                revision: bot.revision,
              })
            }
          >
            {installed.verified ? "Verify again" : "Verify installation"}
          </button>
          {installed.verified && (
            <>
              <p className="help">
                Only share with eligible testers using synthetic data. Each
                private link opens chat once within 10 minutes. The session
                lasts 20 minutes.
              </p>
              <button disabled={busy} onClick={invite}>
                Create visitor link
              </button>
              {link && (
                <>
                  <label>
                    Private visitor link
                    <textarea rows={3} readOnly value={link} />
                  </label>
                  <button className="secondary" onClick={() => copy(link)}>
                    {copied === link ? "Link copied" : "Copy visitor link"}
                  </button>
                  <a href={link} target="_blank" rel="noopener noreferrer">
                    Test as visitor (uses link)
                  </a>
                </>
              )}
            </>
          )}
          <button
            className="secondary"
            disabled={busy}
            onClick={() => {
              if (
                confirm(
                  "Disconnect this website and end all its visitor sessions?",
                )
              )
                void mutate("/installation", {
                  action: "disconnect",
                  revision: bot.revision,
                });
            }}
          >
            Disconnect website
          </button>
        </>
      )}
      <Alert message={error} />
    </div>
  );
}

export function ProviderForm({
  status,
  close,
}: {
  status: Account["provider"];
  close: () => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function update(key: string | null) {
    setBusy(true);
    try {
      await api("/v1/provider", { key, billing_disabled: true });
      close();
    } catch (err) {
      setError(textError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form
      className="stack access-form"
      autoComplete="off"
      onSubmit={(e) => {
        e.preventDefault();
        const key = new FormData(e.currentTarget).get("key") as string;
        e.currentTarget.reset();
        void update(key);
      }}
    >
      <h2>Gemini settings</h2>
      <p>
        {status === "workspace"
          ? "A private workspace key is saved."
          : status === "inherited"
            ? "Using the launcher or private .env key."
            : "No readable key is configured."}{" "}
        Saving a key here applies to this workspace only. The next request will
        use it.
      </p>
      <label>
        Gemini API key
        <input
          type="password"
          name="key"
          autoComplete="new-password"
          minLength={12}
          maxLength={512}
          required
        />
      </label>
      <label className="check">
        <input type="checkbox" required />
        This is a dedicated billing-disabled project. I will use only synthetic
        data.
      </label>
      <Alert message={error} />
      <div className="row">
        <button disabled={busy}>Save key</button>
        <button className="secondary" type="button" onClick={close}>
          Close
        </button>
      </div>
      {status === "workspace" && (
        <button
          type="button"
          disabled={busy}
          className="secondary"
          onClick={() => {
            if (
              confirm(
                "Remove this workspace key and use the launcher’s default if available?",
              )
            )
              void update(null);
          }}
        >
          Remove workspace key
        </button>
      )}
    </form>
  );
}
