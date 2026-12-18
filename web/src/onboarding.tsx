import { useRef, useState, type FormEvent } from "react";
import { api, ApiError, textError, type Account } from "./api";
import { Alert } from "./common";
import { readDocuments } from "./documents";

export type Draft = {
  id: string;
  name: string;
  website: string;
  endpoint: string;
  docs: string;
  files: File[];
};

const fields = [
  { key: "website", label: "Website", placeholder: "www.example.com" },
  {
    key: "endpoint",
    label: "API endpoint",
    placeholder: "https://api.example.com/products",
  },
  {
    key: "docs",
    label: "API documentation URL",
    placeholder: "https://docs.example.com/api",
  },
] as const;

const isSpec = (file: File) => /\.(json|ya?ml)$/i.test(file.name);

function sourceURL(value: string, label: string, account: Account) {
  const input = value.trim();
  if (!input) return;
  let url: URL;
  try {
    url = new URL(input.includes("://") ? input : "https://" + input);
  } catch {
    throw new Error("Enter a valid URL for " + label + ".");
  }
  const fixture =
    url.protocol === "http:" &&
    account.sites.some((site) => site.url === url.origin);
  if (
    /\s|\\/.test(input) ||
    url.username ||
    url.password ||
    (!fixture && (url.protocol !== "https:" || !url.hostname.includes("."))) ||
    url.hostname
      .split(".")
      .some((part) => !/^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/i.test(part))
  ) {
    throw new Error("Enter a valid HTTPS URL for " + label + ".");
  }
  return url;
}

async function validateFiles(files: File[]) {
  if (files.filter(isSpec).length > 1)
    throw new Error("Choose one API specification at a time.");
  if (files.filter((file) => !isSpec(file)).length > 3)
    throw new Error("Choose up to three supporting documents.");
  for (const file of files) {
    if (!/\.(pdf|docx|txt|json|ya?ml)$/i.test(file.name))
      throw new Error("Choose PDF, DOCX, TXT, JSON or YAML files.");
    if (file.name.length > 120)
      throw new Error("Use file names up to 120 characters.");
    if (file.size > (isSpec(file) ? 1024 : 512) * 1024)
      throw new Error(file.name + " exceeds the file size limit.");
    if (!file.size) throw new Error(file.name + " is empty.");
    if (/\.(pdf|docx)$/i.test(file.name)) {
      const header = await file.slice(0, 5).text();
      const signature = /\.pdf$/i.test(file.name) ? "%PDF-" : "PK";
      if (!header.startsWith(signature))
        throw new Error(file.name + " has an invalid file format.");
    } else {
      const content = await file.text();
      if (!content.trim()) throw new Error(file.name + " is empty.");
      if (/\.json$/i.test(file.name)) {
        try {
          JSON.parse(content);
        } catch {
          throw new Error(file.name + " contains invalid JSON.");
        }
      }
    }
  }
}

type Props = {
  account: Account;
  draft?: Draft;
  save: (draft: Draft) => void;
  created: (id: string) => void;
  cancel: () => void;
  expired: () => void;
};

export function Onboarding({
  account,
  draft,
  save,
  created,
  cancel,
  expired,
}: Props) {
  const [form, setForm] = useState<Draft>(
    () =>
      draft ?? {
        id: crypto.randomUUID(),
        name: "",
        website: "",
        endpoint: "",
        docs: "",
        files: [],
      },
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const submitting = useRef(false);
  const registered = useRef<{
    website: string;
    origin: string;
    file: File;
    source: string;
  } | null>(null);
  const spec = form.files.find(isSpec);
  const hasWebsite = Boolean(form.website.trim());
  const hasEndpoint = Boolean(form.endpoint.trim());
  const draftOnly =
    Boolean(form.docs.trim()) ||
    (!hasWebsite && (hasEndpoint || form.files.length > 0)) ||
    hasEndpoint !== Boolean(spec);

  function update(change: Partial<Draft>) {
    setError("");
    setForm((old) => ({ ...old, ...change }));
  }

  function addFiles(files: FileList | null) {
    if (files && files.length)
      update({ files: [...form.files, ...Array.from(files)] });
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      const website = sourceURL(form.website, "Website", account);
      const endpoint = sourceURL(form.endpoint, "API endpoint", account);
      const docs = sourceURL(form.docs, "API documentation", account);
      if (!website && !endpoint && !docs && !form.files.length)
        throw new Error(
          "Add a website, API endpoint, documentation link or file.",
        );
      if (
        website &&
        (website.pathname !== "/" || website.search || website.hash)
      )
        throw new Error(
          "Use the main website address without a page path, such as www.example.com.",
        );
      await validateFiles(form.files);
      const name =
        form.name.trim() ||
        (website ?? endpoint ?? docs)?.hostname.replace(/^www\./, "") ||
        form.files[0].name.replace(/\.[^.]+$/, "") ||
        form.files[0].name;
      if (!website || draftOnly) {
        save({ ...form, name: name.slice(0, 80) });
        return;
      }
      const documents = await readDocuments(
        form.files.filter((file) => !isSpec(file)),
      );
      const site = account.sites.find((item) => item.url === website.origin);
      if (!site) await api("/v1/sites", { website: website.origin });
      const sources: string[] = [];
      if (spec && endpoint) {
        const previous = registered.current;
        if (
          previous &&
          previous.file === spec &&
          previous.website === website.origin &&
          previous.origin === endpoint.origin
        ) {
          sources.push(previous.source);
        } else {
          const stem = spec.name
            .replace(/\.[^.]+$/, "")
            .toLowerCase()
            .replace(/[^a-z0-9_]/g, "_");
          const base = (/^[a-z]/.test(stem) ? stem : "api_" + stem).slice(
            0,
            23,
          );
          const source = site?.sources.includes(base)
            ? base + "_" + form.id.slice(0, 8)
            : base;
          await api("/v1/sources", {
            website: website.origin,
            source,
            origin: endpoint.origin,
            spec: await spec.text(),
            authorized: true,
          });
          registered.current = {
            website: website.origin,
            origin: endpoint.origin,
            file: spec,
            source,
          };
          sources.push(source);
        }
      }
      await api("/v1/bots", {
        name: name.slice(0, 80),
        website: website.origin,
        documents,
        sources,
        request_id: form.id,
        authorized: true,
      });
      created(form.id);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) expired();
      else setError(textError(err));
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  return (
    <section className="onboarding">
      <button className="return-home" onClick={cancel} disabled={busy}>
        <span aria-hidden="true">←</span> All bots
      </button>
      <h1>New bot</h1>
      <p>Add at least one link or file to get started.</p>
      <form className="source-form" noValidate onSubmit={submit}>
        <fieldset disabled={busy}>
          <label>
            Bot name (optional)
            <input
              placeholder="Defaults to the site or file name"
              maxLength={80}
              value={form.name}
              onChange={(e) => update({ name: e.target.value })}
            />
          </label>
          {fields.map(({ key, label, placeholder }) => (
            <label key={key}>
              {label}
              <input
                type="text"
                inputMode="url"
                autoCapitalize="none"
                spellCheck={false}
                placeholder={placeholder}
                value={form[key]}
                onChange={(e) => update({ [key]: e.target.value })}
              />
            </label>
          ))}
          <div>
            <label
              className={"upload" + (dragging ? " dragging" : "")}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                if (!busy) addFiles(e.dataTransfer.files);
              }}
            >
              <input
                className="sr-only"
                type="file"
                multiple
                aria-label="Upload files"
                accept=".pdf,.docx,.txt,.json,.yaml,.yml"
                onChange={(e) => {
                  addFiles(e.target.files);
                  e.target.value = "";
                }}
              />
              <span className="upload-icon" aria-hidden="true">
                ↑
              </span>
              <span>
                <strong>Choose files</strong> or drop them here
                <small>
                  PDF, DOCX, TXT up to 512 KB each · JSON or YAML up to 1 MB
                </small>
              </span>
            </label>
            {form.files.map((file, i) => (
              <div className="selected-file" key={i}>
                <span>{file.name}</span>
                <button
                  type="button"
                  aria-label={"Remove " + file.name}
                  onClick={() =>
                    update({
                      files: form.files.filter((_, index) => i !== index),
                    })
                  }
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        </fieldset>
        <Alert message={error} />
        <div className="submit-row">
          <p>
            {draftOnly
              ? "Drafts stay in this tab until you reload or sign out."
              : "By creating this bot, you confirm you’re authorized to use these sources."}
          </p>
          <button disabled={busy}>
            {busy ? "Checking…" : draftOnly ? "Save draft" : "Create bot"}
          </button>
        </div>
      </form>
    </section>
  );
}
