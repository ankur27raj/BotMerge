import { useState, type FormEvent } from "react";
import { type Connection, type Detail, type Account, textError } from "./api";
import { Alert } from "./common";
import { sourceURL, validateFiles } from "./onboarding";
import type { Mutation } from "./access";

type Props = {
  bot: Detail;
  account: Account;
  mutate: Mutation;
  busy: boolean;
  editable: boolean;
};
function SourceForm({
  bot,
  account,
  busy,
  mutate,
  item,
}: Props & { item?: Connection }) {
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const value = (key: string) => String(form.get(key) ?? "").trim();
    setError("");
    setLoading(true);
    try {
      const endpoint = sourceURL(value("endpoint"), "API endpoint", account);
      const docs = sourceURL(value("docs"), "OpenAPI URL", account);
      const file = form.get("file") as File;
      if (!endpoint && !docs && !file.name)
        throw Error("Add an endpoint, OpenAPI URL or specification file.");
      if (file.name) {
        if (!/\.(json|ya?ml)$/i.test(file.name))
          throw Error("Choose a JSON or YAML specification.");
        await validateFiles([file]);
      }
      const spec = file.name ? await file.text() : "";
      await mutate("/contracts", {
        source: item?.name ?? value("source"),
        action: item ? "replace" : "add",
        revision: bot.revision,
        authorized: true,
        endpoint: endpoint?.href,
        docs_url: docs?.href,
        spec,
        validation: value("validation"),
      });
    } catch (err) {
      setError(textError(err));
    } finally {
      setLoading(false);
    }
  }
  return (
    <form className="stack" onSubmit={submit}>
      {!item && (
        <label>
          Source identifier
          <input
            required
            name="source"
            pattern="[a-z][a-z0-9_]{0,31}"
            placeholder="e.g. inventory"
            maxLength={32}
          />
          <small>
            Use lowercase letters, numbers and underscores. Start with a letter.
          </small>
        </label>
      )}
      <label>
        API endpoint or origin
        <input
          name="endpoint"
          defaultValue={item?.endpoint ?? ""}
          placeholder="https://api.example.com"
        />
      </label>
      <label>
        OpenAPI URL
        <input
          name="docs"
          defaultValue={item?.docs_url}
          placeholder="https://example.com/openapi.json"
        />
      </label>
      <label>
        OpenAPI file
        <input type="file" name="file" accept=".json,.yaml,.yml" />
      </label>
      <p className="help">
        Provide a contract URL or file. With only an endpoint, discovery checks
        the API’s /openapi.json.
      </p>
      {bot.website && (
        <details>
          <summary>Signed customer access (optional)</summary>
          <p className="help">
            Only for a validated host bridge. Supply the original file and the
            signed validation receipt from your identity operator.
          </p>
          <label>
            Validation receipt
            <textarea name="validation" autoComplete="off" />
          </label>
        </details>
      )}
      <label className="check">
        <input type="checkbox" required />I have permission to connect this API.
        {item
          ? " Replacing it withdraws this bot’s current access and service credentials immediately."
          : ""}
      </label>
      <Alert message={error} />
      <button disabled={busy || loading}>
        {loading
          ? "Reading contract…"
          : item
            ? "Replace source"
            : "Import source"}
      </button>
    </form>
  );
}

function ServiceForm({
  item,
  bot,
  busy,
  mutate,
}: Props & { item: Connection }) {
  const [selected, setSelected] = useState(item.flows[0]?.id);
  const flow = item.flows.find((f) => f.id === selected);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    e.currentTarget.reset();
    await mutate("/service", {
      revision: bot.revision,
      source: item.name,
      flow: selected,
      authorized: true,
      client_id: form.get("client_id"),
      client_secret: form.get("secret"),
    });
  }
  return (
    <details>
      <summary>
        {item.service ? "Manage service credentials" : "Connect OAuth service"}
      </summary>
      {flow && (
        <form className="stack" onSubmit={submit} autoComplete="off">
          <label>
            Client credentials flow
            <select
              value={selected}
              onChange={(e) => setSelected(e.target.value)}
            >
              {item.flows.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.scheme} · {f.scopes.join(", ")}
                </option>
              ))}
            </select>
          </label>
          <p>
            Token endpoint · <code>{flow.token_url}</code>
          </p>
          <p>
            Resource · <code>{item.origin}</code>
          </p>
          <p>Requested scopes · {flow.scopes.join(", ")}</p>
          <p>Documented reads · {flow.operations.join(", ")}</p>
          <p className="help">
            Check both destinations before entering credentials. Use a
            restricted service identity for public answers. Customer records
            require a host bridge.
          </p>
          <label>
            Client ID
            <input
              required
              name="client_id"
              autoComplete="off"
              maxLength={256}
            />
          </label>
          <label>
            Client secret
            <input
              required
              name="secret"
              type="password"
              autoComplete="new-password"
              maxLength={2048}
            />
          </label>
          <label className="check" key={selected}>
            <input required type="checkbox" />I authorize this issuer, resource
            and scope set. Saving withdraws existing reads for review.
          </label>
          <button disabled={busy}>
            {item.service ? "Rotate credentials" : "Save credentials"}
          </button>
        </form>
      )}
      {item.service && (
        <button
          className="secondary"
          disabled={busy}
          onClick={() => {
            if (
              confirm(
                "Forget the credentials and revoke this source’s active reads?",
              )
            )
              void mutate("/service", {
                revision: bot.revision,
                source: item.name,
                authorized: true,
                disconnect: true,
              });
          }}
        >
          Disconnect service
        </button>
      )}
    </details>
  );
}

export function SourceControls(props: Props) {
  const { bot, account, busy, mutate, editable } = props;
  return (
    <>
      {!bot.connections?.length && <p>No API sources connected yet.</p>}
      {bot.connections?.map((item) => (
        <div className="controls" key={item.name}>
          <strong>
            {item.name} ·{" "}
            {item.version ? `v${item.version}` : "No active contract"}
          </strong>
          <p className="help">
            {item.origin}
            {item.path === "/" ? "" : item.path}
          </p>
          {item.service && <p>OAuth service connected</p>}
          {editable && (
            <>
              {!account.open_dashboard &&
                (item.flows.length > 0 || item.service) && (
                  <ServiceForm {...props} item={item} />
                )}
              {item.editable && (
                <details>
                  <summary>Update {item.name}</summary>
                  <SourceForm {...props} item={item} />
                </details>
              )}
              <button
                disabled={busy}
                className="secondary"
                onClick={() => {
                  if (
                    confirm(
                      "Disconnect " +
                        item.name +
                        " from this bot and revoke its tools immediately?",
                    )
                  )
                    void mutate("/contracts", {
                      revision: bot.revision,
                      source: item.name,
                      action: "remove",
                      authorized: true,
                    });
                }}
              >
                Disconnect {item.name}
              </button>
            </>
          )}
        </div>
      ))}
      {editable && (
        <details className="controls">
          <summary>Add API source</summary>
          <SourceForm {...props} />
        </details>
      )}
    </>
  );
}
