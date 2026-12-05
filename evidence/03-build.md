# Build checkpoint on 30 November 2026

**Environment.** macOS arm64, CPython 3.12.14, uv 0.13.10, official MCP SDK 1.30.0 and psycopg 3.3.9. The environment had neither Docker nor a system PostgreSQL executable on PATH. Used the locked development PostgreSQL distribution in a temporary directory. Codex model selection and reasoning effort were unobserved for this entry.

**Observed run.** The offline demonstration used the SDK client and Streamable HTTP over real loopback sockets. It negotiated protocol 2025-11-25. The first published source exposed catalog_snapshot with products equal to 12. Publishing the second added warehouse_snapshot in the same MCP client. Its allowed availability count changed from 7 to 9 after the fixture DB update. The internal note stayed out of the tool result. After grant revocation the same client's invocation returned an error. The Basic retriever cited the returns paragraph and abstained on international warranty. These results used deterministic discovery and simulated fixture-owner approval.

**Failures and fixes.** Package resolution first failed under restricted network access. Dependency-only downloads succeeded with approval. System Python was older than the project target, so the project uses an isolated Python 3.12 runtime. PostgreSQL startup initially failed when its development launcher needed a local runtime lock outside the sandbox. Running the temporary local services with approved permissions succeeded. A type check found a potentially absent MCP request context. The handler now denies that case. Negative coverage also exercises unsupported JSON Schema boolean forms.

**Limits.** The live probe reported that the dedicated API key was unset and exited before contacting Google. No Gemini results, embedding quality, paid usage or model selection were observed. Local concurrency tests cover both orderings at the guard/writer handoff. Browser delivery and customer-specific authorization remain separate release gates. No deployment was attempted.

**Final verification.** The local pytest run reported 26 passed in 3.28 seconds. It included two-tenant MCP discovery with the same server, unauthenticated endpoint denial, mixed DNS answer rejection before connection, unsupported schema shapes, and socket writer versus committed revocation in both orders. Ruff passed for 13 Python files. Mypy with untyped function body checking passed for 12 source files. The dedicated-key check exited with status 2 as designed. The README lists the reproducible verification commands.

## Live Gemini checkpoint on 4 December 2026

Ran `BOTMERGE_GEMINI_MODEL=gemini-3.5-flash-lite .venv/bin/python -m demo.run --gemini --simulate-owner` against the synthetic commerce fixture. One profile generation and one mapping generation per source used the approved provider adapter. No metadata or embedding calls were needed. The fixture supplied owner authorization and the scripted runtime client exercised the generated tools. [Run receipts, model output and tool configurations](2026-12-04-live-gemini.json)

| Run and provider request | Latency | Input tokens | Output tokens | Outcome |
|---|---:|---:|---:|---|
| First · domain profile | 2,084 ms | 101 | 178 | Structured profile returned |
| First · catalog mapping | 1,287 ms | Unknown | Unknown | Provider call failed; run stopped before publication |
| Second · domain profile | 12,076 ms | 101 | 165 | Three journeys grounded in exact website passages |
| Second · catalog mapping | 8,920 ms | 318 | 124 | Selected count, proposed its field and generated the indicator question |
| Second · warehouse mapping | 1,506 ms | 286 | 49 | Selected available stock and its response field |

The successful run took **24.275 s end to end**, including **22.502 s** in the three generation calls. Google reported **705 input + 338 output = 1,043 tokens** for that run. Across both runs there were **five provider attempts, four structured responses and 1,322 reported tokens**. The failed request supplied no usage receipt. These counts exclude the earlier authentication check. They measure a single fixture and give no basis for ranking models.

**Failed attempt and retry.** The first catalog mapping call returned a sanitized error. Its HTTP status and cause were unobserved. Before the manual retry, we simplified the mapping schema's optional journey reference to an integer index with -1 for an unlinked disposition and added safe exception-class and numeric-status reporting. The subsequent call succeeded. This sequence does not establish the cause of the earlier failure.

**Observed decisions.** Gemini identified viewing catalog/stock, returns and pickup from three passages. It proposed the catalog and warehouse reads with one necessary public field each. It asked “What is the intended behavior and public exposure for this indicator endpoint?” The simulated owner marked it internal; it remained unpublished. Deterministic gates excluded the reset GET and checkout POST before semantic mapping. The model had no access to the fixture exposure policy. That policy checked each proposal after inference.

**Execution.** The same SDK client negotiated MCP 2025-11-25 and listed first one, then two tools. The catalog returned 12 products. The warehouse returned availability 7, then 9 after the synthetic database update. Only approved fields reached the client. Fixture receipts show one catalog read and two warehouse reads; the revoked tool call produced no additional warehouse read. Both stale invocation and stale release were denied.

**Regression checks.** The offline pytest run reported 31 passed in 2.89 s. New cases check that a model cannot clear an evidence hold, must return a question for clarification, and cannot have its proposed field set silently widened at approval. Ruff checks, formatting and mypy passed. No dashboard or hosted deployment was part of this checkpoint.

## Persistent onboarding and owner authorization on 4 December 2026

The PostgreSQL worker saved the verified page, profile and completed source mappings independently. An owner session and the current draft revision were required to change a review. A repeated creation request produced one bot, including two simultaneous submissions. The tests rejected a stale approval, missing attestation, approval of a held or excluded operation, and an unrelated tenant. Publishing activated only the selected fields in the same transaction as the publication pointer. Revoking one operation prevented the final ASGI writer from releasing an already-buffered answer. Unpublishing invalidated viewer admission. These checks used deterministic inference, temporary PostgreSQL and synthetic input.

## Owner dashboard and embedded widget on 4 December 2026

Chrome drove the same sign-in, authorization, review and publication controls available to the owner. The live run used the dedicated Gemini adapter with `gemini-3.5-flash-lite`, the synthetic commerce site, PostgreSQL and the private MCP gateway. There were no CLI approvals, manual endpoint mappings or provider fallbacks. The fixture operator had pre-registered the two permitted source origins and their public-read exposure limits.

| Run and stage | Latency (ms) | Input / output tokens | Observed result |
|---|---:|---:|---|
| Initial browser run · profile | 1,603 | 101 / 178 | Valid profile |
| Initial · Basic question | 3,794 | 162 / 12 | Cited the fourteen-day return policy |
| Initial · catalog mapping | 2,001 | Unknown | Provider HTTP 503 |
| Independent-viewer run · profile | 5,092 | 101 / 173 | Valid profile |
| Independent viewer · Basic question | 4,639 | 162 / 19 | Cited the return policy in a fresh browser context |
| Catalog mapping | 1,464 | Unknown | Provider HTTP 503 |
| Explicit dashboard retry | 4,754 | Unknown | Provider HTTP 503 |
| Saved-draft retry after restart | 5,120 | 324 / 132 | Catalog field and held operation returned for review |
| Widget · published catalog | 5,120 | 177 / 21 | MCP returned 12 products |
| Widget · same publication after restart | 6,059 | 177 / 21 | MCP returned 12 products again |

Across these two browser runs there were **10 Gemini requests, seven structured responses, three HTTP 503s and 1,760 reported tokens**. The provider supplied no usage for the failed requests. The previous milestone’s unclassified mapping failure remains recorded above. The three new failures occurred at the provider call before any mapping was returned. A subsequent retry succeeded on the same stored profile with the same mapping prompt and schema. The provider’s underlying cause remains unknown.

The Basic publication stayed active during the failed Connected draft and review. The invited viewer had no owner cookie. A question about an unsupported warranty produced an abstention. In the dashboard, the owner-role browser explicitly attested to the catalog read and its projected field, rejected the held indicator, and saved a clarification that survived reload. The mutating GET and checkout POST stayed excluded. Publication revision 13 served the approved catalog count. A second service restart restored it. Unpublishing at revision 14 blocked both a new frame and the open viewer; the database then held zero active grants. The recovered review-to-widget browser segment took 12.547 s, and the restart-to-unpublish segment took 6.726 s. These timings exclude the delay between explicit retries.

The final browser-enabled pytest run passed 37 tests in 14.38 s. The deterministic Chrome regression uses fresh temporary PostgreSQL, synthetic model responses, real HTTP and MCP, and the normal owner and viewer interfaces. It covers a failed mapping, explicit retry, clarification, grant revocation and unpublication. Regression setup also found that the packaged PostgreSQL launcher split the ampersand in the checkout path when constructing its socket argument. The dashboard now uses a private, short socket directory independent of the persistent data path. The default launch and a path containing spaces and an ampersand were tested. The frozen Python setup, clean frontend install, TypeScript/Vite build, Ruff, mypy and the original MCP CLI demo passed. Codex model selection and reasoning effort were unobserved. No external deployment or held-out evaluation was performed.

## ADK compatibility check · 4 December 2026

An isolated copy of the lock resolved Google ADK 2.16.0 with google-genai 2.34.0 and MCP 1.30.0 on Python 3.12.16. The native MCP extra passed the existing 37 browser-enabled regressions in 18.96 s. The database extra supplied SQLAlchemy for ADK's PostgreSQL session service. ADK also selected websockets 15.0.1. `python -m demo.adk_check` exercises an ADK workflow and runner, persisted sessions, scoped gateway authorization, actual HTTP GET and grant withdrawal with synthetic inputs and zero provider calls by default.

| Live Gemini 3.5 Flash-Lite experiment | Outcome | Latency | Reported tokens |
|---|---|---:|---:|
| Sequential onboarding with native typed profile | HTTP 400 | 219 ms | Unknown |
| Runtime function selection, one MCP execution | Passed | 961 ms | 165 |
| Graph onboarding with original JSON Schema | HTTP 503 | 1,680 ms | Unknown |
| Graph onboarding, typed profile diagnostic | HTTP 400, unrecognized additional_properties in response_schema | 557 ms | Unknown |
| Graph onboarding, original JSON Schema retry | Passed citation and persisted-output validation | 1,839 ms | 279 |

Five generation attempts, two successes, 444 reported tokens. ADK's native generate-content configuration accepts the existing strict JSON Schema. Keep the Pydantic and citation checks after generation. The runtime tool result callback substituted a receipt before the ADK event was stored; the synthetic private marker and gateway bearer were absent from the inspected model input and stored session. The upstream fixture received one GET. The registry denied releasing the captured value after revocation. The tests used the existing dedicated-client factory and PostgreSQL, with model/provider caching disabled. These checks cover a single synthetic operation. Education remained held out.

## Configured public reads and knowledge ingestion · 5 December 2026

The owner dashboard accepted original OpenAPI documents, an authorized origin, a synthetic business description and an uploaded document. Chrome verified the saved configuration after reload. Website control uses a tenant-scoped challenge. The worker checks it again before crawling, strips HTML boilerplate, honors robots rules, deduplicates passages and indexes cited facts. The tests extract TXT, DOCX and PDF. The database holds the publication once per bot revision. New viewers reuse it; ADK receives ordered permitted terms and up to three relevant passages. Native MCP tools use the published grant schema. Responses are projected and buffered for the existing current-grant writer check.

Browser-enabled pytest passed 45 tests in 17.08 s. The running MCP regression discovered a newly published tool, dispatched two distinct path and query pairs, and refused incorrect arguments and a revoked grant without another upstream call. A separate test verified tenant-isolated website proof and original source bytes. The frontend production build and mypy passed. The independent API replay and provider failures are recorded separately below. Education was kept sealed.

### Independent public API evaluation

One running dashboard accepted and published both independently authored specifications with no provider-specific changes to the platform, prompt or document between registrations. The local evaluator used the owner login and real per-proposal decision and attestation endpoints. Its labeled approvals are automated. The separate Chrome run exercised the human registration controls. Both sources and their grants survived restart. The originals were [Open-Meteo forecast YAML](https://github.com/open-meteo/open-meteo/blob/main/openapi/forecast.yml) (137,096 bytes, SHA-256 `19cf8b43174a67d1964772e566fa7d438bb4d0a0d810a75a1f07a2c71d42a066`) and [NWS OpenAPI JSON](https://api.weather.gov/openapi.json) (122,897 bytes, SHA-256 `ae478b69cdac6449e3b834dca636300f830dde552ac6abc180b1d5e82e2f1d35`). Each answer identified its provider. Open-Meteo attribution accompanied its results.

| Synthetic request | Verified public result | Successful end-to-end latency |
|---|---|---:|
| Grid at 52.52, 13.41 | Both projected coordinates within 0.3° of the requested point | 1,842 ms |
| Grid at 39.74, −104.99 | Both projected coordinates within 0.3° of the requested point | 8,881 ms |
| Name of office LOT | Chicago | 9,580 ms |
| Name of office TOP | Topeka | 2,015 ms |

First four-case replay: two live coordinate results (2,276 and 3,955 ms) and two unnecessary office clarifications (8,156 and 9,843 ms). Enum matching had used whitespace boundaries. Preserving allowed terms in original order and matching codes adjacent to punctuation corrected the office cases. In the stricter value-checked replay 3/4 passed on the first attempt. The remaining coordinate case failed closed twice with an application 503 and local tool denial; both attempts had provider-reported token usage. The successful replay used the persisted publication with its compact business tasks. The two denial receipts lack sufficient detail to attribute their precise cause. All four labels eventually passed. Successful-case median 5,448 ms, nearest-rank p95 9,580 ms (n=4, includes a retry). Widget session admission measured 2–4 ms with no model calls.

Across three independent API evaluation workspaces there were 22 application generation attempts and 17,815 reported tokens, including five provider 503s, a schema-complexity 400, and two application tool denials. An early bounded mapping missed the relevant forecast field. Operation-field ranking now considers the evidenced domain before truncation. The mapping schema's maximum item count uses the supplied operation count, after a provider rejected the global ceiling. Earlier failures remain in evidence. The earlier five-call ADK compatibility probe has separate accounting. [Per-attempt redacted measurements](2026-12-05-public-apis.json)

### Synthetic retrieval comparison

Eight commerce passages and eight pre-labeled questions were scored separately from the public API evaluation. The published inverted index and PostgreSQL English full-text search each retrieved the supporting passage for 6/8 questions at ranks one and three. Gemini Embedding 2 and reciprocal-rank fusion each reached 8/8 on both measures. Eight local searches took 0.02 ms for the published index and 1.66 ms for PostgreSQL. One embedding batch over sixteen short inputs took 1,612 ms; provider token usage was unavailable. In-process semantic ranking took 1.36 ms and fusion 0.02 ms. The evaluator peaked at 92.5 MiB, excluding PostgreSQL. These are small development samples. The runtime retains the local index while evaluation of per-turn latency, safe query vocabulary and project quotas continues. Reproduce with `python -m demo.retrieval_check --embeddings`. [Evaluation labels](../eval/datasets/retrieval-commerce.json)

### Viewer-bound gateway replay

The dashboard's native ADK header provider resolves an internal credential for the admitted viewer and exact tool generation. It exists in the gateway map only during that turn. Dispatch takes the existing grant lock and verifies viewer expiry, tenant, bot and current publication immediately before handing the request to the transport. The toolset is shared by bot/revision. ADK partitions its discovery cache by request headers; opening a widget session performs no MCP or inference call.

A final same-build replay passed all four public cases consecutively under two distinct viewers. Session admission took 3 and 4 ms. The four response latencies were 2,388, 9,972, 5,453 and 6,391 ms respectively (median 5,922 ms; nearest-rank p95 9,972 ms; n=4). Four further Gemini calls used 5,319 reported tokens. Cumulative independent-API evaluation is now 26 attempts and 23,134 reported tokens, separate from the five ADK compatibility attempts and single embedding batch. The complete browser-enabled suite passed 46/46 in 17.61 s. The deterministic legacy demo also passed and observed the approved stock update from 7 to 9. Logout, wrong tenant, expired viewer and stale-publication handling are separate from an upstream customer's credential or record authorization.

### Scoped synthetic customer credentials

A live Gemini run onboarded a protected synthetic order service from its original spec, a tenant/site/source-bound signed validation receipt and an explicit owner decision through the dashboard API. The fixture operator checked both subjects against both records before signing. Both the manual test input and the host-server callback exercised the same nonce-bound credential verifier. A viewer could not replay a binding, use another viewer's challenge or submit an expired, wrong-audience or insufficient-scope credential.

Through native ADK and actual MCP, the independent business allowed both own-record reads and denied both cross-user reads with HTTP 403. The widget returned the matching results and denials in 1,859, 1,057, 5,647 and 1,257 ms. Replacing an identity before delivery suppressed the earlier buffered response for both viewers. Six live requests used 2,533 reported tokens. The evaluation inspected all six model inputs and twelve persisted ADK events for the downstream credentials, private result values and excluded field marker. No marker appeared. The fixture issuer and signing authority were local synthetic identities. The owner choices in this live run were driven by the evaluation client; Chrome coverage for the owner dashboard remains separately recorded. A deterministic version tests the same exchange and actual upstream authorization without provider calls. [Redacted protected-run measurements](2026-12-05-delegated.json)

Browser-enabled pytest passed 47/47 in 18.68 s. The frozen Python environment, frontend production build, Ruff and mypy passed. An intermediate bridge regression incorrectly parsed an empty HTTP 403 response as JSON; the verifier was corrected and the denial remained enforced. The support matrix covers Ed25519-signed synthetic host bindings and an independently validated origin, GET and field set. External issuer onboarding, service OAuth, production hosting and education evaluation remain outside this checkpoint.


The final browser-enabled run passed all 47 tests in 19.53 s against the completed frontend build. At a 375 px viewport Chrome opened a fresh protected widget invitation, connected and disconnected a synthetic account, and verified the assertion and token were absent from the URL, rendered text and browser storage. The gateway regression also denied a stale turn before upstream dispatch after an identity switch. The first combined rerun had overlapped a frontend rebuild and one dashboard test saw its output directory mid-replacement. Building first and running the suite afterward resolved that verification failure.

### Generic service OAuth · 5 December 2026

Two concurrent real MCP calls shared one client-credentials exchange. A synthetic issuer validated Basic client authentication, resource and exact scope. One 401 triggered one refresh, expiry and mounted-secret rotation each minted a new token, and a 403 triggered no retry. Removing the mount denied the next invocation before the resource received a GET. Total four token exchanges and seven authenticated resource GETs. All issued values stayed in the private fixture. The compiled manifest contained no client secret. The complete browser-enabled suite passed 48/48 in 21.15 s. No external inference requests were used.

### Versioned source replacement and rollback · 5 December 2026

The PostgreSQL lifecycle regression archived an original spec, rejected malformed input and a stale expected version, and withdrew a changed GET while an unchanged GET continued under its existing grant. A failed mapping preserved the last publication and the completed profile. Review and publication issued a new grant. Two subsequent rollbacks created new revisions and never resurrected either withdrawn grant. Other tenants could not list this bot's versions. The initial regression incorrectly expected even the unchanged grant to be withdrawn; its corrected assertion checks both sides of the change. Browser-enabled suite 49/49 in 20.66 s, production frontend build and type checks passed. No external requests.

### Shared publication, concurrent release and knowledge evaluation · 5 December 2026

The local commerce replay used six distinct labeled questions across two viewers, including one repeated combined question. It scored 7/7 turns with scripted native ADK selection and real retrieval, grant checks and MCP execution. The earlier expanded run scored 6/7. An invoice question matched an unrelated conflict on “available” and its concurrent replay also abstained. The correction requires stronger topical overlap for a lower-ranked conflict. Cases cover an explicit policy exception, quantitative and qualitative contradictions, an unsupported question, a straightforward policy and a cited policy plus an actual count. General paraphrased contradictions remain a live evaluation limitation.

Cold/warm admission took 2.06/1.92 ms and issued no model call. Cold/warm first combined messages took 64.27/42.62 ms. First subsequent policy messages took 25.63/26.01 ms. These are individual local samples with scripted inference. Two isolated ADK sessions reused one published context, one loaded grant manifest set and the same native toolset. The model-bound packets carried 1–3 of 17 passages and one input message each. No ingest, indexing or mapping ran on that path. Native MCP listing remains viewer-authorized. Revocation between actual dispatch and delivery withheld the combined answer with HTTP 409 and zero citations. The concurrent static reply succeeded. HTTP 429 supplied a 60-second retry interval and requests resumed after that interval.

The default evaluator made zero external model requests. Its nine scripted generation receipts have no provider token counts. The dedicated Gemini credential was unavailable in the launch environment, so fresh provider token consumption and model quality on this dataset are unmeasured. For comparison only, the earlier live public-API replay with gemini-3.5-flash-lite recorded session admission of 3/4 ms, first responses of 2,388/5,453 ms at 1,348/1,310 tokens, and second responses of 9,972/6,391 ms at 1,351/1,310 tokens. No education data or paid services were used. Browser-enabled suite 52/52 in 22.49 s. Ruff, formatting, mypy, frontend build and the two-source compatibility CLI passed. [Dataset](../eval/datasets/release-commerce.json) · [Local results](2026-12-05-release-runtime.json) · [Earlier live results](2026-12-05-public-apis.json)

### Knowledge refresh through an existing widget · 5 December 2026

A signed-in owner replaced a synthetic collection policy through the HTTP dashboard. The admitted viewer continued to see the original until publication, then received the replacement with its new digest-backed citation. Rolling back restored the original answer and original citation for that same viewer. A stale revision returned 409. Recrawling kept the current draft documents, and explicitly removing all documents removed their passages from the reviewed draft. The first test run used the MCP helper's path as the dashboard origin and received HTTP 403 before login. The corrected run used the dashboard origin and passed 53/53 browser-enabled regressions in 24.37 s. No provider requests or paid services.

### Administrative clinic development fixture · 5 December 2026

The same workspace imported the clinic's generated original OpenAPI without a business-specific connector. The fixture has its own SQLite database, website, hours page and embedded widget. Only the optional demo launcher and tests know its address. One scripted profile and one scripted mapping proposed a nested slot read. The owner test explicitly attested to the two projected fields. The booking POST was excluded. Five scripted native ADK chat selections exercised two distinct calendar dates, a missing-date clarification, source-cited opening hours and the tentative-slot policy. The second date reflected a direct update to the fixture database. A sixth request from the expired viewer returned HTTP 403 and issued no model call. The test inspected model packets and stored ADK events for excluded fields and private data. The changed live value also stayed out of both. Zero external requests and zero provider tokens consumed. This run does not score Gemini's clinic discovery.

The first full run passed the five widget questions and then failed in the evidence collector, which queried an outdated ADK column. Reading the installed schema's event_data column completed the redaction assertions. The final browser-enabled suite passed 55/55 in 26.91 s, with the clinic workflow taking 2.52 s. Ruff, formatting, mypy and the production frontend build passed. The 107 installed distributions represented in uv.lock matched their pinned versions. [Fixture](../fixtures/clinic/business.py) · [Scored cases](../tests/test_clinic.py)

### Simultaneous cold loads and final release replay · 5 December 2026

Four simultaneous readers of an older publication that lacked a stored index and conflict annotations shared one reconstructed publication and one tool manifest object. The index was built once and recovered both citations for a disputed policy. A valid empty index also remained cached. The first regression assumed an empty global worker queue and attempted publication before its own draft reached review. The corrected check waits for that draft's state. The final browser-enabled suite passed 56/56 in 27.19 s. Frozen uv sync checked 107 packages. A clean npm ci in a temporary directory produced the same frontend build. Ruff and mypy passed.

A separate final replay scored 7/7 commerce turns, including both real MCP combined reads. Cold and warm admission measured 2.11 and 5.90 ms, first combined messages 87.40 and 55.84 ms, and first subsequent policy messages 35.33 and 43.06 ms. These are individual loopback measurements with scripted model selections. The runner observed one context load, one manifest load, two isolated ADK sessions, one to three of seventeen passages per model input and no inference at admission. The quota and concurrent revocation checks passed again. No provider requests were made and fresh Gemini tokens remain unmeasured. The earlier live token baseline and failed mapping attempt are retained. [Final redacted replay](2026-12-05-final-runtime.json)
