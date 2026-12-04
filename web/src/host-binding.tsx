import { useEffect, useState, type FormEvent } from "react";
import { api, textError } from "./api";

type Connection = {
  grant: string;
  source: string;
  website: string;
  expires_at: number | null;
  connected: boolean;
};

export function HostBinding({
  bot,
  token,
  changedIdentity,
}: {
  bot: string;
  token: string;
  changedIdentity: () => void;
}) {
  const [entries, setEntries] = useState<Connection[]>([]);
  const [selected, setSelected] = useState("");
  const [nonce, setNonce] = useState("");
  const [error, setError] = useState("");
  const base = "/v1/widget/" + encodeURIComponent(bot);
  useEffect(() => {
    if (!token) return;
    let active = true;
    api<Connection[]>(base + "/connections", undefined, token)
      .then((items) => {
        if (active) setEntries(items);
      })
      .catch((err) => {
        if (active) setError(textError(err));
      });
    return () => {
      active = false;
    };
  }, [base, token]);
  useEffect(() => {
    const expiries = entries.flatMap((entry) =>
      entry.expires_at ? [entry.expires_at * 1000] : [],
    );
    if (!expiries.length) return;
    const earliest = Math.min(...expiries);
    const timer = window.setTimeout(
      () => {
        changedIdentity();
        setEntries((previous) =>
          previous.map((entry) =>
            entry.expires_at && entry.expires_at * 1000 <= earliest
              ? { ...entry, connected: false, expires_at: null }
              : entry,
          ),
        );
      },
      Math.max(0, earliest - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [entries, changedIdentity]);
  useEffect(() => {
    if (!nonce) return;
    const current = entries.find((entry) => entry.grant === selected);
    function completed(event: MessageEvent) {
      if (
        event.source !== window.parent ||
        event.origin !== current?.website ||
        event.data?.type !== "botmerge:binding-updated"
      )
        return;
      api<Connection[]>(base + "/connections", undefined, token)
        .then((items) => {
          setEntries(items);
          if (items.find((item) => item.grant === selected)?.connected) {
            changedIdentity();
            setNonce("");
          }
        })
        .catch((err) => setError(textError(err)));
    }
    window.addEventListener("message", completed);
    return () => window.removeEventListener("message", completed);
  }, [base, nonce, selected, entries, token, changedIdentity]);
  async function start(entry: Connection) {
    setError("");
    setNonce("");
    try {
      if (entry.connected) {
        await api(base + "/disconnect", { grant: entry.grant }, token);
        changedIdentity();
        setEntries(
          await api<Connection[]>(base + "/connections", undefined, token),
        );
      } else {
        const next = await api<{ nonce: string }>(
          base + "/challenge",
          { grant: entry.grant },
          token,
        );
        setSelected(entry.grant);
        setNonce(next.nonce);
        if (window.parent !== window)
          window.parent.postMessage(
            {
              type: "botmerge:host-challenge",
              source: entry.source,
              nonce: next.nonce,
            },
            entry.website,
          );
      }
    } catch (err) {
      setError(textError(err));
    }
  }
  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    form.reset();
    try {
      await api(
        base + "/bind",
        {
          grant: selected,
          assertion: values.get("assertion"),
          access_token: values.get("access_token"),
        },
        token,
      );
      changedIdentity();
      setNonce("");
      setError("");
      setEntries(
        await api<Connection[]>(base + "/connections", undefined, token),
      );
    } catch (err) {
      setError(textError(err));
    }
  }
  if (!entries.length && !error) return null;
  return (
    <details className="host-binding">
      <summary>Connected accounts</summary>
      {entries.map((entry) => (
        <button type="button" key={entry.grant} onClick={() => start(entry)}>
          {entry.connected ? "Disconnect" : "Connect"} {entry.source}
        </button>
      ))}
      {nonce && (
        <form onSubmit={connect} autoComplete="off">
          <label>
            Challenge for the signed-in synthetic host{" "}
            <input readOnly value={nonce} />
          </label>
          <label>
            Signed host assertion{" "}
            <input required name="assertion" type="password" maxLength={3000} />
          </label>
          <label>
            Synthetic access token{" "}
            <input
              required
              name="access_token"
              type="password"
              maxLength={3000}
            />
          </label>
          <button type="submit">Connect this session</button>
        </form>
      )}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}
