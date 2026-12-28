# BotMerge

[Judge guide](submission/README.md) · [Two-page brief](output/pdf/BotMerge.pdf) · [Walkthrough video](submission/BotMerge.mp4) · [Architecture](submission/architecture.svg) · [Public API results and limitations](evidence/07-ship.md)

Open `submission/index.html` locally for the presentation. Use the [historical checkout instructions](submission/README.md#fast-verification-without-a-model-key) to verify the frozen public evaluation separately from the newer account screens.

BotMerge discovers customer-facing capabilities from a registered website and authorized API documentation. The local workspace connects a React owner dashboard and an embedded chat widget to PostgreSQL, Gemini and a private MCP gateway.

For a personal walkthrough with dashboard URLs, synthetic inputs, expected answers and usage accounting, see the [manual acceptance guide](docs/MANUAL_ACCEPTANCE.md).

## Run with Neon Postgres

The root commands use Neon for durable state. Use Python 3.12, uv and Node 22.12 or newer. If the checkout already has a private Neon `.env` you can start here.

~~~sh
npm ci
npm run build
npm start
~~~

Open [the dashboard](http://127.0.0.1:8790/). Testers choose **Sign up**, pick a nickname and a password of at least 12 characters, then choose **Create account**. Each account gets an empty workspace with its own bots and preview access. Use synthetic data only. Return with **Sign in**. There is no email or forgotten-password recovery.

For the original deployment account, select **Original owner sign-in**. On first use of an empty database, choose **Use an existing local password file** and select `.botmerge/neon/owner-password`. On macOS, press Cmd+Shift+G in the file picker to open the hidden directory. Change the password after signing in. On a previously initialized database, use that owner's current password. Stopping the local server with Ctrl+C allows Neon to idle.

On another checkout, link the intended project and branch using the Neon CLI and pull its private settings before starting. Follow the [Neon guide](docs/NEON.md). The local demo below uses an independent database and includes test sites.

## Deploy on Render

Follow the [Render setup and verification guide](docs/RENDER.md). The [Blueprint](render.yaml) builds the dashboard and runs one Free web service. Supply a direct TLS PostgreSQL URL and a billing-disabled Gemini key. Render generates the initial owner password and invitation signing key. Local demo data stays on your machine.

## Run the owner dashboard

Use Python 3.12, uv and Node 22.12 or later. Use the dedicated billing-disabled project. After sign-in, open **Gemini settings** and save a workspace key. The dashboard stores this override in a private file in its data directory. Removing the override restores the inherited setting. For the standalone evaluators or to share a default with the dashboard, set `BOTMERGE_GEMINI_API_KEY` in the launch environment or enter one literal `BOTMERGE_GEMINI_API_KEY=...` line in the repository-root `.env`. Create the file privately with `(umask 077 && touch .env) && chmod 600 .env`, then edit it locally. Git ignores this file. The environment takes precedence over the repository file. These defaults are resolved on provider initialization, including after file rotation. The local workspace uses `gemini-3.5-flash-lite` by default.

~~~sh
uv sync --frozen --python 3.12
npm --prefix web ci
npm --prefix web run build
uv run --frozen python -m demo.workspace
~~~

Open [the local owner dashboard](http://127.0.0.1:8790/). On a new private workspace, choose your owner password in the browser. Setup is loopback-only and closes when the account exists. An existing workspace keeps its password. If the launcher previously generated one, use **Use an existing local password file** to select the private `owner-password` file from that workspace. Use **Change password** to replace it and sign out other owner sessions. Only use a trusted machine and keep the port private. Stop and restart the service with the same data directory and port to recover drafts, decisions and publications. The two synthetic API origins use the next two ports.

1. From **Your bots**, choose **New bot**. Enter at least one website, API endpoint, API documentation URL or file. A bare host such as `www.example.com` uses HTTPS. The name is optional.
2. Choose **Create bot** to save the inputs and start onboarding. The form accepts one OpenAPI JSON or YAML file up to 1 MiB and up to three TXT, PDF or DOCX files up to 512 KiB each. File-only bots and documentation links work without a website. Open Home after reload to see progress.
3. For live reads, supply a documented API origin or exact operation path. With only an endpoint, BotMerge checks robots rules and requests the origin’s `/openapi.json`. It makes no trial operation calls. A documentation link can point to OpenAPI, HTML or plain text. Prose supplies knowledge. An uploaded or linked OpenAPI document with one absolute HTTPS server origin can propose that destination for review. Supply the API origin explicitly for other specs. Use public links without queries, credentials or fragments. Check the origin, method, arguments and fields before approval.
4. Select a created bot on Home to open its review dialog. Inspect the proposed GETs, fields and evidence. Approve or reject each candidate, then publish locally. Use **Preview chat** for external sites or **Open embedded demo** for built-in hosts. The embedded demo uses a ten-minute, single-use invitation and a 20-minute widget session.
5. **Revoke access** withdraws a capability immediately. **Unpublish** disables live tools and active widget sessions. **Retry onboarding** resumes a failed stage.
6. In **Connected sources**, use **Add API source** to import another authorized contract by endpoint, document URL or upload. **Update** and **Disconnect** apply to this bot. Replacing a source withdraws its grants and stored service credentials immediately. Review new tools before publishing. For OAuth see [Service OAuth](#service-oauth).
7. For a separate host use **Install on your website**. Place the generated snippet in the static homepage HTML using the site's editor, verify it, then create a private visitor link. See the [external widget walkthrough](docs/MANUAL_ACCEPTANCE.md#test-owner-access-sources-and-an-external-website).

The service binds to loopback. Local knowledge ingestion does not require installation proof. A separate host must pass installation verification before receiving visitor links. The local snippet points to the current loopback service. Serving remote visitors requires a separately authorized HTTPS deployment. The crawler checks public network destinations, TLS and robots.txt. All business API calls use approved GETs through MCP. The gateway admits public reads with supported scalar path/query parameters, bounded JSON responses and reviewed output fields. It supplies its own identification header. Request bodies and unsupported credentials stay unavailable. Validated synthetic delegated reads use the separate host-binding flow below. The compatibility CLI still supports the original parameterless fixtures.

Runtime reuses the published profile, lexical index and current tools across admitted sessions. ADK receives the current permitted terms, up to three relevant passages and up to three recent request descriptors from the viewer’s scoped session. Descriptors contain completed operation names, supplied arguments and citation IDs. Prior response values and credentials stay outside inference. A follow-up can reuse arguments only from an identifiable successful read of the same operation. The gateway checks the current grant, binding, argument schema and allowed fields on every read. The dashboard caps model reservations at 60 per database per Pacific day (including retries) and widget requests at 6 per viewer, 8 per tenant and 10 globally per rolling minute across processes sharing the database.

## Onboarding templates and runtime

The worker runs website crawling, supporting document extraction and API documentation analysis as independent ADK workflow nodes. PostgreSQL stores completed branch results for retry. After the join, Gemini fills the business profile and cites passages. For up to 16 short passages it classifies or skips each statement. The server attaches the exact original text and prioritizes verified policy excerpts and their qualifications within the 16-statement profile limit. The full indexed passages remain available for bounded retrieval. Mapping proposes fields and usage descriptions in batches of up to five operations per source. **Review next batch** resumes discovery without discarding decisions. Pending operations cannot execute. `BOTMERGE_MAPPING_MODEL` can select an approved model for this stage on the billing-disabled project. It defaults to the configured Gemini model.

The [template contracts](config/prompts/README.md) define the reusable rules. Publication stores each bot’s compact routing context and template digests. API operation summaries alone support discovery and cannot be quoted as customer evidence. Website + explicit API origin + original uploaded specification retains versioned source registration. Standalone and linked contracts stay scoped to the bot. Refresh knowledge rereads linked documentation and prompts for a new review. A missing or incompatible specification leaves live reads unavailable.

## Run the demonstration

Use Python 3.12 and uv. The development dependency pgserver supplies PostgreSQL binaries for the temporary demo and tests. Run these commands as an ordinary local user. A tested setup is macOS on Apple Silicon.

~~~sh
uv sync --frozen --python 3.12
uv run --frozen python -m demo.run
~~~

Review the proposed reads and allowed fields at the prompts. Confirm the internal-only ambiguous operation or leave it open. For a repeatable run with a labeled simulated owner, use the following command.

~~~sh
uv run --frozen python -m demo.run --simulate-owner
~~~

The JSON report includes a cited excerpt, an abstention, operation dispositions, the negotiated MCP revision, two successive tool lists, a live warehouse count before and after a synthetic database update, and a denied invocation after revocation. The demo provisions temporary identities, database files and sockets and cleans them up on exit. This legacy demonstration performs management actions through the CLI. The Basic excerpt retriever and default discovery baseline use lexical matching.

## Optional live configuration evaluation

Supply BOTMERGE_GEMINI_API_KEY through the process environment from the dedicated billing-disabled project. Keep it outside the repository and chat. BOTMERGE_GEMINI_MODEL can select one of the approved evaluation models. The default candidate is gemini-3.5-flash-lite. The program does not change billing or try an alternate provider.

~~~sh
uv run --frozen python -m demo.probe
uv run --frozen python -m demo.run --gemini
~~~

The probe requests model metadata, one synthetic structured generation and one embedding. The live demo separately permits at most three generation attempts for one evidenced domain profile and two mapping steps. A missing setting, access failure or invalid model output stops live evaluation. The demo records per-attempt latency and provider-reported token usage. Live mapping proposes relevant operations, exposed fields and owner questions. Deterministic exclusions and the fixture owner's independent publication policy remain in force. See the [measured live checkpoint](evidence/03-build.md#live-gemini-checkpoint-on-4-december-2026). The CLI review restricts published fields to the synthetic fixture owner's exposure contract. The CLI uses scripted runtime questions and tool choices. The dashboard widget uses the published configuration and the runtime Gemini router.

## Request parameters derived from approved fields

For a public URL-only check, follow [the manual walkthrough](docs/MANUAL_ACCEPTANCE.md#check-a-public-api-without-uploads). The review dialog lists fixed query parameters separately from visitor arguments. A fixed selector requests the response fields the owner approved. The MCP caller cannot set it. A new import or a knowledge refresh followed by review and publication is required to change an existing grant.

BotMerge supports optional OpenAPI `form` query arrays of enumerated strings. It matches enum values to members of a same-named response group, or to a unique set of top-level field names. The gateway encodes repeated query keys or comma-separated values according to `explode`. For compiled OpenAPI reads, the importer ranks eligible fields from the contract before Gemini reviews the operation. Gemini cites examples without determining the final projection. **Adjust fields** searches the complete supported inventory. The defaults prioritize scalar results, fields that match inputs, and documented groups. An approval allows up to 24 fields in total, with at most 16 values per scalar selector or eight for a selector containing series. Stricter documented limits apply. Changing the selection resets attestation and updates the fixed query. Missing requested fields still fail validation. Public replies validate the requested subset so an absent, unrelated optional property does not block an answer. Dependencies expressed only in prose, arbitrary filter expressions, custom serialization and undocumented relationships need additional review.

## Public lookup and dependent reads

Use the [URL-only walkthrough](docs/MANUAL_ACCEPTANCE.md#test-shared-search) to try shared search without registering a lookup API. After reviewing the bot's public GETs, enable **Allow web search and chaining** when publishing locally. The setting defaults to off for each publication. Existing bots need a fresh review to gain this permission. A custom lookup API and its separately reviewed transfer are still available.

ADK chooses direct reads, knowledge, clarification, refusal or a short plan. A plan can combine up to four steps, including at most two searches and three distinct approved public reads. The visitor reviews the public terms, destinations and field transfers before any plan runs. Permission is single-use and expires after two minutes, another question or restart. The private MCP gateway rechecks the viewer, publication and grants at dispatch. Protected and service-authenticated reads cannot participate.

Shared search uses English Wikipedia to identify an article and Wikidata to verify a [supported structured value](config/public_search.json). The bot cannot browse arbitrary sites or use search as the final business answer. Missing, ambiguous or conflicting evidence prompts clarification. There is no paid fallback.

The first supported join uses one required string query, a corresponding label in an array of records, and matching field names for all required target inputs. Case, hyphens and underscores may differ. Safe numeric widening and number-to-string serialization are shown for review. Arbitrary transformations, general text search and protected chains are unavailable.

## Focused replies

ADK selects the fields that answer the visitor’s question in the same call that chooses the read and its arguments. The backend validates the selection and removes it from the arguments before MCP dispatch. The gateway still executes the approved query. The widget receives a sentence containing only selected results and the source attribution. The model and session history receive no live values. A change of arguments alone preserves the last requested fields for that read. A general overview normally includes up to three facts.

When a public schema declares an unambiguous companion string such as `quantity_unit`, `units.quantity` or `measurements_units.mass`, the review dialog lists its path with the measurement. The gateway can attach short unit labels only for those reviewed paths. Missing labels are omitted. Old publications need a new review to add unit sources. Protected policies never gain additional fields from this convention.

If an approved public GET times out, loses its connection or returns HTTP 502, 503 or 504, the gateway can retry once within the shared five-second transport budget. A Retry-After header suppresses automatic retry. Both attempts use the same target and require fresh authorization at dispatch. This read retry never repeats model inference. If a live read fails, the widget retains the question for editing or resending. The local inference receipt records redacted public read attempts separately from model errors.

The dashboard also permits one Gemini retry for HTTP 502, 503 or 504 within the first five seconds, before any model output. It waits 1.5 seconds and reserves another attempt against the same daily cap. No automatic replay occurs after output, on validation or authorization failure, on quota rejection, or with a Retry-After header. If onboarding stops, use **Retry onboarding** to resume the last saved stage. See the [live evaluation](evidence/priority1.md) and [security review](evidence/05-review.md).

## Independent public API evaluation

Use the unchanged [Open-Meteo forecast specification](https://github.com/open-meteo/open-meteo/blob/main/openapi/forecast.yml) and [US National Weather Service specification](https://api.weather.gov/openapi.json). The evaluator registers both originals on the running local dashboard and exercises its owner decision endpoints with labeled synthetic choices. The browser flow supports human review of each proposal. Pass the downloaded paths. Only when running with `--require-password`, supply the local owner password through `BOTMERGE_OWNER_PASSWORD`. The evaluation compares returned elevations and office names against four labels. Use the printed bot ID with `--resume` after a transient failure and `--case forecast-1`, for example, to repeat a single turn.

~~~sh
uv run --frozen python -m demo.public_check forecast.yml openapi.json
~~~

## Verification

~~~sh
uv run --frozen pytest -q
uv run --frozen ruff check botmerge demo fixtures tests deploy
uv run --frozen ruff format --check botmerge demo fixtures tests deploy
uv run --frozen mypy --ignore-missing-imports --check-untyped-defs botmerge fixtures demo deploy
~~~

For a deterministic browser regression, build the frontend, install Chrome or Chromium, and run the following command. The test signs in, injects one mapping failure, retries via the UI, publishes, calls the gateway, revokes and unpublishes. Set `BOTMERGE_CHROME_PATH` if Chrome is in a nonstandard location. It uses local ports 18930–18932 by default, configurable with `BOTMERGE_TEST_PORT`.

~~~sh
BOTMERGE_TEST_BROWSER=1 uv run --frozen pytest -q
~~~

For an opt-in live browser check, run `node web/qa.mjs` against a running dashboard. Provide the current owner password privately through `BOTMERGE_OWNER_PASSWORD` for this script. It creates a synthetic test bot and unpublishes it at the end. A successful verification uses several real Gemini requests.

Integration tests require local TCP, Unix sockets and PostgreSQL startup. Ordinary tests make zero external inference requests. Test databases use temporary directories. The locked package artifacts originate from PyPI.

See [project status](docs/STATUS.md) for verified scope and outstanding gates, [the release plan](docs/IMPLEMENTATION_PLAN.md) for the three-business roadmap, and [Build evidence](evidence/03-build.md) for observed failures and results.

## Synthetic delegated reads

For an offline integration check run `uv run --frozen python -m demo.bridge_check`. It uses deterministic model responses, native ADK, PostgreSQL, the private MCP gateway and an independent SQLite-backed business. `--live` opts into up to six dedicated-project Gemini requests. Supply an unused directory with `--data PATH` to keep private run state and redacted measurements there.

The local operator can configure one Ed25519 **public** validation authority with `BOTMERGE_VALIDATOR_PUBLIC_KEY` (32 bytes in hex). The same authority covers new compatible source registrations on a running server. The owner API at `POST /v1/sources` accepts the original OpenAPI document and an optional signed validation receipt. The authority signs the tenant, registered website, source identifier, exact API origin, original file digest, GET path, documented HTTP bearer scheme, allowed fields, required scope, issuer public key, expiry and digest of a controlled two-user test. The synthetic fixture signs a receipt only after testing both authorized records under both identities. The dashboard still requires a separate owner decision on the proposed exposure. Public registrations need no validation key or receipt.

For an admitted viewer, **Connected accounts** can start a two-minute, single-use challenge. A compatible host listens for `botmerge:host-challenge` from the widget origin and its expected iframe, verifies its own signed-in session, then posts the nonce, signed host assertion and scoped access token from its server to `POST /v1/bridge/bindings`. The host can notify the originating frame with `botmerge:binding-updated`. The widget reads connection status from BotMerge. The test form also accepts synthetic credentials directly. Both paths use the same verifier. The [fixture host](fixtures/commerce/delegated.py) shows the signed claims. The bridge requires matching subject, host session, token hash, issuer, audience, scope and expiry. Keys, tokens and destinations stay outside model arguments. Source signing keys belong to the issuer. BotMerge keeps downstream tokens in process memory. Bindings are valid for at most two minutes. Broker access prunes expired entries, and disconnect or restart drops the binding.

Each admitted tool call and buffered reply checks the current grant, viewer and publication. A different host binding invalidates even a reply already prepared for that viewer. Upstream code checks record ownership. Secure delegated demo support covers the documented Ed25519 bearer subset. Service OAuth is separate from customer identity. Opaque-token introspection and hosted identity-provider operations remain later release work.

## Service OAuth

For a bot with a compatible OpenAPI client credentials flow, select **Connect OAuth service** under **Connected sources**. Verify the exact token URL, resource, operations and scopes before entering a restricted client ID and secret for audience-safe data. The local dashboard stores credentials in private files under the workspace data directory. It never returns them. Review field exposure separately. The gateway obtains the token on the first approved use. **Manage service credentials** allows rotation or disconnection and withdraws the source's current grants. Reapprove and republish to restore access.

For the optional operator-managed alternative, set `BOTMERGE_SERVICE_SECRETS` to an operator-owned private mount at server startup. New identities and rotations use files in that directory while the server runs. Use `botmerge.service_oauth.reference(tenant_uuid, website_origin, source_name) + ".json"` for the filename. The authenticated owner response at `/v1/me` includes the tenant UUID. Supply the following keys from the synthetic service operator through a private atomic file replacement:

~~~json
{"origin":"https://resource.example","token_url":"https://issuer.example/token","scheme":"serviceOAuth","scopes":["summary.read"],"operations":{"/summary":["count"]},"client_id":"<mounted client ID>","client_secret":"<mounted secret>"}
~~~

The source's unmodified OAuth2 clientCredentials declaration must match the pinned token URL, scheme and scopes. The operator lists only reads and fields authorized for the bot's public audience. The owner separately reviews and approves them. Re-run discovery after changing exposure policy. Removing the file denies future service reads. Tokens stay in gateway memory. A 401 permits one refresh and replay of the approved read. A 403 is final. Issuers must accept HTTP Basic client authentication, the resource parameter and a bounded bearer-token lifetime. [Client credentials grant](https://www.rfc-editor.org/rfc/rfc6749#section-4.4) · [Resource indicators](https://www.rfc-editor.org/rfc/rfc8707#section-2)

## Update and restore

In the dashboard, **Update** a source and select **Replace source** to import a new snapshot for one bot. For a shared registered source, the operator can instead send the replacement specification with the same website and source identifier and its current `expected_version` to the authenticated `POST /v1/sources` endpoint. The server checks the expected version and records the original bytes of the preceding revision. A changed operation loses its active grant immediately. Unchanged operations continue to serve while the owner reviews the new mapping. Changes to shared components, security requirements or the origin conservatively withdraw all affected source grants. Failed parsing leaves both the draft and publication intact.

In **Website and documents**, refresh the registered website and keep, replace or remove the attached documents. Preview the new passages and their citations in the draft. Publish after reviewing its knowledge and capabilities. Current viewers continue using the previous publication until that decision.

The chatbot publication panel lists historical versions. Restoring creates a new publication revision, preserves the current draft, and retains only grant IDs that are both active and present in the chosen snapshot. Older snapshots without grant identities restore knowledge only. **Active tool grants** lets an owner withdraw a live grant while discovery is running.

## Verify the release gates locally

Run `uv run --frozen python -m demo.release_check --data /tmp/botmerge-release-01` with a fresh private directory after building the frontend. The default exercises actual HTTP, ADK, PostgreSQL and MCP with scripted model outputs, including recovery after a 60-second rate window. The redacted JSON records admission, turns, packet sizes, cache reuse and guarded release. Add `--live` with the dedicated billing-disabled credential for fresh Gemini receipts on the same knowledge and tool cases.

## Run the administrative clinic fixture

Start the loopback demo with `uv run --frozen python -m demo.workspace --clinic`. At the default port, the clinic site is `http://localhost:8793`. In **New bot**, enter the clinic URL as both website and API endpoint, upload its original `/openapi.json` as `calendar.json`, and choose **Create bot**. Select the bot on Home, review the GET fields and publish the reviewed draft locally. The site serves the embedded widget from the same dashboard as commerce and uses an independent SQLite appointment database.

Ask about slots on 2026-12-14 and 2026-12-15. The generic executor supports documented ISO calendar dates and reviewed array projections. The synthetic data distinguishes tentative and confirmed slots. The booking POST stays excluded, and the internal note stays outside the approved field set. The deterministic integration check is `uv run --frozen pytest -q tests/test_clinic.py`.
