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
