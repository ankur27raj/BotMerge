CREATE TABLE IF NOT EXISTS bm_owner (
    tenant uuid PRIMARY KEY, name text UNIQUE NOT NULL, password_hash text NOT NULL
);
CREATE TABLE IF NOT EXISTS bm_session (
    digest bytea PRIMARY KEY, tenant uuid NOT NULL REFERENCES bm_owner, expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS bm_workspace (
    bot uuid PRIMARY KEY, tenant uuid NOT NULL REFERENCES bm_owner, name text NOT NULL,
    website text NOT NULL, sources jsonb NOT NULL, stage text NOT NULL, revision integer NOT NULL DEFAULT 1,
    page jsonb, profile jsonb, mapped jsonb NOT NULL DEFAULT '{}', error text,
    published_revision integer, created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(tenant,bot) REFERENCES bm_scope(tenant,bot)
);
CREATE TABLE IF NOT EXISTS bm_publication (
    tenant uuid NOT NULL, bot uuid NOT NULL, revision integer NOT NULL,
    snapshot jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(tenant,bot,revision), FOREIGN KEY(tenant,bot) REFERENCES bm_scope(tenant,bot)
);
ALTER TABLE bm_workspace ADD COLUMN IF NOT EXISTS request_id uuid;
CREATE UNIQUE INDEX IF NOT EXISTS bm_create_request ON bm_workspace(tenant,request_id);
CREATE TABLE IF NOT EXISTS bm_event (
    tenant uuid NOT NULL, bot uuid NOT NULL, revision integer NOT NULL, actor text NOT NULL,
    action text NOT NULL, detail jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(tenant,bot) REFERENCES bm_scope(tenant,bot)
);
CREATE TABLE IF NOT EXISTS bm_model_budget (
    day date PRIMARY KEY, attempts integer NOT NULL
);
CREATE TABLE IF NOT EXISTS bm_tester_budget (
    day date NOT NULL, tenant uuid NOT NULL REFERENCES bm_owner ON DELETE CASCADE,
    attempts integer NOT NULL, PRIMARY KEY (day, tenant)
);
CREATE TABLE IF NOT EXISTS bm_inference (
    tenant uuid NOT NULL, bot uuid NOT NULL, receipt jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(tenant,bot) REFERENCES bm_scope(tenant,bot)
);
CREATE TABLE IF NOT EXISTS bm_viewer (
    digest bytea PRIMARY KEY, invite_digest bytea UNIQUE NOT NULL,
    tenant uuid NOT NULL, bot uuid NOT NULL, expires_at timestamptz NOT NULL,
    FOREIGN KEY(tenant,bot) REFERENCES bm_scope(tenant,bot)
);
CREATE TABLE IF NOT EXISTS bm_site (
    tenant uuid NOT NULL REFERENCES bm_owner, website text NOT NULL, challenge text NOT NULL,
    verified boolean NOT NULL DEFAULT false, PRIMARY KEY(tenant,website)
);
ALTER TABLE bm_site ADD COLUMN IF NOT EXISTS registered_at timestamptz;
CREATE TABLE IF NOT EXISTS bm_source (
    tenant uuid NOT NULL REFERENCES bm_owner, website text NOT NULL, name text NOT NULL,
    origin text NOT NULL, original text NOT NULL, digest text NOT NULL,
    spec jsonb NOT NULL, actor text NOT NULL, authorized_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(tenant,website,name)
);
ALTER TABLE bm_workspace ADD COLUMN IF NOT EXISTS description text NOT NULL DEFAULT '';
ALTER TABLE bm_workspace ADD COLUMN IF NOT EXISTS documents jsonb NOT NULL DEFAULT '[]';
ALTER TABLE bm_source ADD COLUMN IF NOT EXISTS delegated jsonb;
ALTER TABLE bm_source ADD COLUMN IF NOT EXISTS version int NOT NULL DEFAULT 1;
CREATE TABLE IF NOT EXISTS bm_source_history (
    tenant uuid NOT NULL, website text NOT NULL, name text NOT NULL, version int NOT NULL,
    origin text NOT NULL, original text NOT NULL, digest text NOT NULL, actor text NOT NULL,
    delegated jsonb, authorized_at timestamptz NOT NULL, PRIMARY KEY(tenant,website,name,version)
);
CREATE TABLE IF NOT EXISTS bm_chat_admission (
    tenant uuid NOT NULL, viewer bytea NOT NULL, admitted_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS bm_chat_admission_window ON bm_chat_admission(admitted_at);
ALTER TABLE bm_workspace ADD COLUMN IF NOT EXISTS intake jsonb NOT NULL DEFAULT '{}';
ALTER TABLE bm_workspace ADD COLUMN IF NOT EXISTS collected jsonb NOT NULL DEFAULT '{}';
ALTER TABLE bm_workspace ADD COLUMN IF NOT EXISTS installation jsonb NOT NULL DEFAULT '{}';
ALTER TABLE bm_viewer ADD COLUMN IF NOT EXISTS installation text;
ALTER TABLE bm_workspace ADD COLUMN IF NOT EXISTS managed jsonb NOT NULL DEFAULT '{}';
ALTER TABLE bm_workspace ADD COLUMN IF NOT EXISTS identities jsonb NOT NULL DEFAULT '{}';
ALTER TABLE bm_viewer ADD COLUMN IF NOT EXISTS preview_session bytea REFERENCES bm_session(digest) ON DELETE CASCADE;
