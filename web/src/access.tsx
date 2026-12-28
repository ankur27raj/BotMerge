import { useEffect, useState, type FormEvent } from "react";
import { api, textError, type Account, type Detail } from "./api";
import { Alert, Brand } from "./common";
import { sourceURL } from "./onboarding";

export function Login({ signedIn }: { signedIn: (a: Account) => void }) {
  const [access, setAccess] = useState<{
    available: boolean;
    accounts?: boolean;
    signup?: boolean;
  }>();
  const [mode, setMode] = useState<"login" | "signup" | "owner">("login");
  const setup = access?.available;
  const named = access?.accounts && mode !== "owner";
  const signup = mode === "signup";
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    api<{ available: boolean; accounts?: boolean; signup?: boolean }>(
      "/v1/setup",
    )
      .then(setAccess)
      .catch(() =>
        setError("Could not load sign-in options. Refresh and try again."),
      );
  }, []);
  function switchTo(next: typeof mode) {
    setMode(next);
    setPassword("");
    setError("");
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fields = new FormData(e.currentTarget);
    if ((setup || signup) && password !== fields.get("confirm"))
      return setError("Passwords do not match.");
    setBusy(true);
    setError("");
    try {
      const path = setup ? "/v1/setup" : signup ? "/v1/signup" : "/v1/login";
      await api(path, {
        password,
        ...(named && { username: fields.get("username") }),
      });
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
          <h1>Build your chatbot</h1>
          <p>
            Start with a website, document or API. Review what your bot can do,
            then try it in chat.
          </p>
        </div>
      </section>
      <form className="login-form" onSubmit={submit} key={mode}>
        <h2>
          {setup
            ? "Set up your workspace"
            : signup
              ? "Create your workspace"
              : mode === "owner"
                ? "Owner sign-in"
                : "Sign in"}
        </h2>
        {named && access?.signup && (
          <p className="login-switch">
            {signup ? "Already have an account? " : "New to BotMerge? "}
            <button
              type="button"
              disabled={busy}
              onClick={() => switchTo(signup ? "login" : "signup")}
            >
              {signup ? "Sign in" : "Sign up"}
            </button>
          </p>
        )}
        {named && (
          <div>
            <label>
              Username
              <input
                name="username"
                aria-describedby={signup ? "username-hint" : undefined}
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                required
                minLength={3}
                maxLength={32}
                pattern="[A-Za-z0-9][A-Za-z0-9_\-]{2,31}"
                title="Use 3–32 letters, numbers, underscores or hyphens. Start with a letter or number."
              />
            </label>
            {signup && (
              <p id="username-hint" className="help">
                Use a nickname, 3–32 characters. Keep personal info out of the
                demo.
              </p>
            )}
          </div>
        )}
        {setup && <p>Choose an owner password with at least 12 characters.</p>}
        <div>
          <label>
            {named ? "Password" : "Owner password"}
            <input
              type="password"
              aria-describedby={signup ? "password-hint" : undefined}
              autoComplete={
                setup || signup ? "new-password" : "current-password"
              }
              minLength={12}
              maxLength={256}
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {signup && (
            <p id="password-hint" className="help">
              Use at least 12 characters. Save your password, as this demo has
              no password reset.
            </p>
          )}
        </div>
        {setup || signup ? (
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
          !named &&
          access && (
            <details>
              <summary>Use an existing local password file</summary>
              <p className="help">
                Choose the owner-password file from your private workspace
                folder. You can change the password after signing in.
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
          )
        )}
        {signup && (
          <p className="help">
            Use synthetic data only. Each workspace has up to 12 AI requests per
            day, subject to shared availability.
          </p>
        )}
        <Alert message={error} />
        <button type="submit" disabled={busy || !access}>
          {busy || !access
            ? "Please wait…"
            : setup
              ? "Create workspace"
              : signup
                ? "Create account"
                : "Sign in"}
        </button>
        {access?.accounts && !signup && (
          <button
            type="button"
            className="account-switch"
            disabled={busy}
            onClick={() => switchTo(named ? "owner" : "login")}
          >
            {named ? "Original owner sign-in" : "Back to user sign-in"}
          </button>
        )}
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
