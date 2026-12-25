export interface Site {
  url: string;
  versions?: Record<string,number>;
  sources: string[];
}
export interface Account {
  owner: string;
  open_dashboard?: boolean;
  provider?: 'workspace'|'inherited'|'unreadable'|'missing';
  sites: Site[];
}
export interface Summary {
  id: string;
  name: string;
  stage: string;
  published: boolean;
  revision: number;
}
export interface Proposal {
  id: string;
  origin?: string;
  path: string;
  source: string;
  status: string;
  reason: string;
  fields: string[];
  review?: {
    fields: string[];
    maximum: number;
    links: Record<string, { parameter: string; value: string }>;
    limits: Record<string, [number, number]>;
  } | null;
  unit_sources?: Record<string, string>;
  fixed_query?: Record<string, string[]>;
  inputs?: { name: string; location: string; required: boolean }[];
  auth?: string[];
  delegated?: boolean;
  chainable?: boolean;
  description: string;
  decision: "approved" | "rejected" | null;
  method: string;
  evidence?: string;
  clarification?: string | null;
  active?: boolean;
}
export interface Connection {
  name:string; origin:string; endpoint:string; path:string; version:number; editable:boolean;
  docs_url:string; service:boolean;
  flows:{id:string;scheme:string;token_url:string;scopes:string[];operations:string[]}[];
}
export interface Detail extends Summary {
  connections:Connection[];
  website: string;
  documents: string[];
  sources: string[];
  error?: string;
  source_warning?: string;
  profile?: {
    domain?: { purpose: string };
    terminology?: { entity: string; meaning: string }[];
    facts?: { topic: string; passage: number; quote: string }[];
    journeys: { task: string; passage: number; quote: string }[];
    gaps: string[];
  } | null;
  proposals: Proposal[];
  routes?: Record<string, {
    lookup: string; target: string; input: string; match: string;
    qualifiers?: string[]; transfer: Record<string,string>; types: Record<string,string>;
    from_origin: string; to_origin: string;
  }>;
  versions?: number[];
  published_revision?: number;
  active_tools?: {name:string;id:string}[];
  widget_url?: string | null;
  installation?: { origin:string; verified:boolean } | null;
  embed?: string | null;
  host_url?: string | null;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(
  url: string,
  body?: unknown,
  token?: string,
): Promise<T> {
  const response = await fetch(url, {
    method: body === undefined ? "GET" : "POST",
    credentials: token ? "omit" : "same-origin",
    cache: "no-store",
    headers: {
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: "Bearer " + token } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = payload?.detail ?? payload?.error;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail
              .map((issue) =>
                [issue?.loc?.slice(1).join("."), issue?.msg]
                  .filter(Boolean)
                  .join(" — "),
              )
              .filter(Boolean)
              .join(". ") || "Invalid form submission."
          : "Request could not be completed.";
    throw new ApiError(response.status, message);
  }
  return payload as T;
}

export function textError(value: unknown): string {
  return value instanceof Error
    ? value.message
    : "The request failed. Please try again.";
}

export function webLink(value?: string | null): string | undefined {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    if (url.protocol === "https:" || url.protocol === "http:") return url.href;
  } catch {
    /* Keep malformed source references as text. */
  }
  return undefined;
}
