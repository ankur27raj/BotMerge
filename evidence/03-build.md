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

### Scoped ADK follow-ups and fresh live acceptance · 6 December 2026

The dedicated billing-disabled credential resolved from the private Git-ignored repository-root .env for the backend and live evaluators. No credential was printed or committed. The session projection sends at most three recent request descriptors and three relevant passages. ADK selects the semantic action. Host code verifies that inherited arguments match one successful invocation of the same currently authorized operation and that competing historical argument sets are distinguishable. A deliberately guessing model in the regression produced a clarification with zero additional upstream GETs. The history uses native ADK session state and callbacks. [ADK state](https://adk.dev/sessions/state/) · [ADK callbacks](https://adk.dev/callbacks/types-of-callbacks/)

Headless Chrome used the actual UI to register the original clinic contract, upload a document, review the generated GET with two approved nested fields, approve it and publish. The booking POST stayed excluded. Four cited passages and one domain journey persisted. The model returned zero optional structured facts. The initial verifier incorrectly checked the rendered status using a case-sensitive comparison. A read-only inspection confirmed the stored POST disposition was excluded. That first attempt stopped before publication after two provider calls.

The first full live run passed 5/7. The combined question returned only the read and its subsequent document-only question repeated that read. Sanitized ADK events showed that “when” and “does” had been removed from the visitor's message. Preserving generic question grammar and distinguishing the current task from history yielded 2/2 on the targeted replay. A full replay then passed 6/7 because the model attached a capability-description passage to a single read. A longer prompt yielded 4/7, including an unwanted read on an ambiguous reference. We restored the shorter prompt and added the pre-dispatch provenance check. These outcomes and all original mapping failures are retained.

The final uninterrupted run passed 6/7. Both changed and inherited dates produced the intended live result, an ambiguous reference prompted clarification, and a topic switch produced the cited hours. A separate viewer received both the current slot and the policy citation, then a knowledge-only reply. The remaining failure was the explicit single-read question. The values were correct, but the model also cited a website passage. The two viewers reused one publication load and one approved manifest load. Admission took 8 and 3 ms. The seven widget responses ranged from 549 to 1,039 ms, with a median of 857 ms and 5,499 reported tokens. The first cold and warm messages used 745 and 787 tokens at 987 and 1,039 ms. Earlier independent public APIs had first responses of 2,388 and 5,453 ms with 1,348 and 1,310 tokens. Different fixtures preclude attributing that difference to the routing change.

The live protected evaluator used two identities and observed upstream statuses 200, 403, 403, 200. Six requests used 3,706 tokens versus 2,533 in the previous six-request protected run. Widget times were 1,072, 927, 860 and 1,016 ms. The evaluator checked provider inputs and 14 stored ADK events for private values and credentials. Across both fixtures, including failed runs and replays, 40 actual Gemini requests used 29,221 reported tokens. The separate browser-enabled deterministic suite passed 59/59 in 27.30 s. Frozen sync, frontend production build, Ruff, mypy and the compatibility CLI passed. The engine and prompt freeze remains on hold, and education was never opened. [Redacted receipts by attempt](2026-12-06-contextual-live.json) · [Earlier protected receipts](2026-12-05-delegated.json) · [Manual acceptance](../docs/MANUAL_ACCEPTANCE.md)


### Citation provenance and structured fact extraction · 6 December 2026

At 45a3da9 the explicit clinic read returned the right slots and also selected website knowledge describing the capability. The excerpt supported its own text, but added no requested detail. That warranted a relevance failure. Separately, the widget labeled every citation URL “Website source”, including a provider attribution URL produced by MCP. Rejecting that URL as website knowledge would penalize correct attribution.

The runtime now checks the model’s supporting quote against the selected passage and releases each passage or approved live result with its own citations. The widget labels the API origin and the knowledge source beside their respective answer parts. The evaluator scores source support, requested answer mode and rendered provenance independently. A synthetic fabricated quotation was withheld. Protected-response assertions cover the new answer parts.

On matched live inputs the old profile schema allowed Gemini to omit the facts field on all three requests. The parser supplied an empty list and the prompt prioritized journeys. The original clinic actually contained three clear facts. The revised inference schema requires an explicit list of zero or more facts, and the prompt asks for separately evidenced facts and journeys. Legacy profiles still load. Clinic coverage improved from 0/3 to 3/3 and repair-desk coverage from 0/3 to 3/3, including the deposit and its warranty exception in one quote. The greetings-only control produced zero facts in both runs. An unsupported owner aspiration supplied no fact. The three matched calls used 731 tokens before and 1,167 after.

Fresh Chrome onboarding registered the original spec, indexed four passages and extracted three verified clinic facts. Its first review check stopped on a hidden duplicate of a source quote in the collapsed facts panel. Scoping the browser check to the visible source preview allowed review to resume from the saved draft without another onboarding request. The owner approved both nested GET fields and the POST remained excluded. All seven widget questions passed on their first submission. The two viewers reused one publication and one tool manifest load. Admission took 7 and 3 ms. Median widget latency measured 684 ms versus 857 ms previously. The seven matched turns used 5,785 tokens versus 5,499 (+5.2%). These are individual local runs.

The protected workload scored 4/4 with upstream statuses 200, 403, 403, 200 and no answer parts on denial. The evaluator inspected 14 ADK events. Six calls used 3,729 tokens versus 3,706 previously. This checkpoint made 21 Gemini requests totaling 12,149 reported tokens, including both extraction runs. No provider quota errors were observed. Raw evaluator workspaces remain private.

The first scripted regression run passed 59/60 because a new backward-compatibility test supplied an invalid journey list. After correcting its fixture, the final browser-enabled regression passed 60/60 in 27.46 s. Ruff checks, formatting, mypy, the frontend production build and the original two-source CLI passed. Recommend an owner freeze decision after manual acceptance. The engine and prompts remain unfrozen and the education fixture remains held out. [Redacted receipts and matched workloads](2026-12-06-grounding-and-facts.json) · [Previous failures](2026-12-06-contextual-live.json) · [Manual acceptance steps](../docs/MANUAL_ACCEPTANCE.md)

### Website registration without an ownership file · 18 December 2026

Chrome registered a synthetic HTTPS origin directly, then selected it in the API and chatbot forms. The isolated dashboard test used a synthetic HTTP response for each crawl. Registration made zero outbound calls. Onboarding and refresh each requested only robots.txt and the home page. The local HTTP crawler test also followed a permitted hours link and skipped a disallowed path. Earlier verified sites stayed available. Pending sites required explicit registration, and tenant isolation passed. The owner preview opened a session without issuing an invitation to an external website.

The initial integration harness lacked its static assets directory. The first full browser run passed 60/61 because a dropdown selector timed out. Adding the test directory and selecting both dropdowns by role resolved these failures. The final browser-enabled suite passed 61/61 in 26.21 s. Frontend build, Ruff checks, formatting, mypy and the fixture-only CLI passed. The existing local dashboard restarted and displayed the registration form. This run used zero Gemini requests and zero provider tokens. External website compatibility was outside this synthetic check.

### Two-page owner interface · 18 December 2026

Chrome verified the desktop bot list, the new form and the 390 px layout without horizontal overflow. The browser test rejected empty input, an invalid URL and an empty upload. An endpoint, a documentation URL and a file each worked independently as editable drafts. Drafts live in memory in the signed-in tab. The existing website flow created a bot, opened the review dialog from Home, published locally, exercised the widget, recovered a scripted mapping failure, approved and revoked a GET and unpublished.

A separate temporary clinic workspace persisted the website, endpoint origin, original OpenAPI JSON and TXT policy from one submission with a generated bot name. That check stopped at draft creation with the worker disabled. The production frontend build, Ruff checks, formatting and mypy passed. The full browser-enabled regression passed 61/61 in 28.66 seconds. This UI checkpoint used zero provider requests. The seven-question live clinic evaluation was adapted to the new form and awaits a fresh run.

## Compact publication profiles · 18 December 2026

- Added reusable profile, terminology, policy and usage fields. Profile and mapping remain separate calls. The existing access-filtered MCP tool list carries descriptions, while chat receives the compiled routing context as untrusted data. Older publications compile on first cache load.
- Synthetic tests checked citation ID restoration, condition and policy references, alias retrieval and omission of source bodies from routing context. Browser-enabled pytest passed 63/63 in 28.94 s. Ruff check and format passed. Mypy caught a heterogeneous list annotation, corrected before the final clean check. No Gemini calls in this run. Mapping can select an approved model using BOTMERGE_MAPPING_MODEL, with no automatic model escalation.
- An exploratory native ADK workflow with three terminal outputs failed because ADK requires one terminal result. Use a native join before consuming the source results.

## Parallel onboarding and scoped chat · 18 December 2026

- Builds on caa1fe2. All combinations use the same two-page dashboard and PostgreSQL worker. ADK FunctionNode readers run concurrently and feed a JoinNode. Successful branch results survive interruption. The owner reviews only deterministic GET candidates. Uploaded website contracts with an explicit API origin retain source versioning. No public deployment or held-out evaluation.
- Browser-enabled pytest passed 69/69 in 36.27 s with local fixtures and scripted inference. The tests cover reload after standalone submission, a three-reader barrier and interrupted branch retry, origin and exact path handling, standalone parameterized MCP execution, decline without a read, source revisions and legacy security gates. Two new checks initially failed because a ninth message hit the tenant limit and one assertion assumed JSON property order. Isolated the additional scenario and keyed the assertion by operation. Left security limits intact. TypeScript/Vite build, Ruff checks and format, mypy and diff whitespace check passed. The separate simulated-owner CLI demo read 7 then 9 and denied both revoked invocation and stale release.
- All live calls below used gemini-3.5-flash-lite on the dedicated billing-disabled project with synthetic inputs. Raw outputs remain private. Model choice for mapping stayed at the verified default. Billing totals and Codex reasoning settings were unobserved.
- First Chrome clinic run, 10 attempts. Profile used 713 tokens in 2,932 ms. Mapping returned HTTP 503 in 3,589 ms. A local restart encountered a port still in use before making another request. Enabled listener reuse and retried mapping through the dashboard with the saved profile. Mapping used 480 tokens in 4,191 ms. The seven widget checks passed after resume, 8,355 reported tokens overall. Inspection found that optional domain and terminology sections were omitted. Required explicit sections in the generation schema while retaining empty values and archived defaults.
- Live profile-only evaluation using the revised schema on eval/datasets/profile-facts.json, three requests. Clinic 3/3 labeled facts, 839 tokens, 4,107 ms. Repair desk 3/3 including the exception, 858 tokens, 8,615 ms. Sparse case zero facts, 361 tokens, 3,255 ms. All three returned both sections. Terminology was empty in all three, so synonym retrieval is demonstrated by scripted tests only.
- Final fresh Chrome clinic run via demo.clinic_acceptance with automated clicks through the real dashboard approval flow. Four passages, one evidenced journey and five facts covered 3/3 labels. Profile used 564 tokens in 3,214 ms. Mapping returned HTTP 503 twice in 3,234 and 7,652 ms. Two explicit resumes reused the profile. Mapping succeeded on the third attempt in 5,003 ms using 479 tokens. The reviewed read required a day and projected two fields. The write stayed excluded. No tokens were reported for the 503s. Total 11 requests and 8,148 reported tokens in this final run. Across both Chrome runs and the profile evaluation there were 24 attempts, three 503s and 18,561 reported tokens.
- Final run admissions measured 6 and 4 ms, with two separate ADK viewer sessions and one cache miss each for publication and manifest. All seven live answers passed expected values, mode, grounding and widget attribution. These small local measurements demonstrate recovery and reuse. Provider reliability and latency remain open.

| Final clinic case | Browser ms | Inference ms | Tokens |
|---|---:|---:|---:|
| Explicit MCP read | 5726 | 5697 | 973 |
| Changed argument | 726 | 700 | 960 |
| Inherited request | 7138 | 7111 | 1005 |
| Ambiguous reference | 6034 | 6002 | 1039 |
| Topic switch | 9100 | 9068 | 1084 |
| Combined | 7867 | 7842 | 1040 |
| Document | 1114 | 1085 | 1004 |

The local manual dashboard restarted with the existing data directory. Its root returned HTTP 200. Endpoint-only discovery checks a single same-origin OpenAPI document under robots rules. Missing contracts require owner input. HTML and plain-text documentation provide knowledge only. Arbitrary external services were not exercised in this checkpoint.

## Public API field selection

The earlier importer discarded query arrays while retaining dependent response fields. The URL-only mapping originally proposed 24 fields, including measurements that a coordinate-only request would omit. Wide depth-first traversal could also consume its inspection budget in a single group. The revised compiler inspects siblings breadth-first, links supported enumerated form query arrays to matching fields, supplies the links during mapping and shows fixed request parameters in owner review. The gateway derives values from the approved fields at dispatch and rejects caller overrides or mismatches. Response validation remains strict. Model suggestions that repeat required parameters in the optional list cannot change their required status.

**Live method.** Chrome used the local two-page dashboard in private test workspaces, with only [the hosted OpenAPI definition](https://raw.githubusercontent.com/open-meteo/open-meteo/main/openapi/forecast.yml) and the public forecast endpoint listed in the [walkthrough](../docs/MANUAL_ACCEPTANCE.md#check-a-public-api-without-uploads). No uploads, owner description, supplementary site or manual field edits. A browser driver checked the displayed proposal and clicked the ordinary local approval and publication controls. The preview widget used Gemini 3.5 Flash Lite on the billing-disabled project. A passive observation around the real MCP fetch compared the generated query values with keys in the returned JSON. No substitute responses or public deployment. The initial interrupted execution lost its temporary workspace and receipts. Counts below cover recovered, measured runs only. Provider billing and Codex reasoning settings were unobserved.

| Run | Gemini calls | Reported tokens | Actual MCP GETs | Outcome |
|---|---:|---:|---:|---|
| Diagnostic workspace | 9 | 10,632 | 3 | Two failed mappings. The first lacked a diagnostic, the second redundantly proposed required inputs as optional. After normalization and a bounded generation schema, mapping passed. Fixed a browser context error before the widget test. Three reads passed, missing location prompted for latitude, unrelated question repeated that prompt. |
| Fresh import A | 8 | 9,795 | 4 | Approved four measurements plus coordinates, timezone and elevation. Correct reads including elevation. Unrelated request repeated an earlier clarification. |
| Fresh import B | 8 | 9,835 | 4 | Approved eight measurements without elevation. All selectors worked, but weather data alone did not answer the elevation question. Changed coordinates, repeat, missing input and unrelated request behaved correctly. |
| Replay A | 6 | 7,646 | 3 | The model asked for clarification on an immediate repeat and on the unrelated question. |
| Final replay A | 6 | 7,974 | 4 | 6/6 expected outcomes after refining the generic immediate-reference instruction and guarding both forms of stale clarification. |

All 18 measured reads returned all measurement keys requested by the approved query. The 37 measured generation calls accounted for 45,882 reported tokens across these runs. No additional tool calls on the city-only or unrelated turns. A live response includes the entire approved projection. Selection can vary across imports, so verify that a desired property appears during approval. Existing grants stay unchanged until a new reviewed revision is published.

| Final replay case | Browser ms | Inference ms | Tokens | Observed |
|---|---:|---:|---:|---|
| First coordinates | 1769 | 1700 | 1202 | Live result and provider attribution |
| Elevation | 1959 | 1902 | 1290 | Live result including requested property |
| Changed pair | 1659 | 1592 | 1369 | Correct new arguments |
| Repeat previous request | 1692 | 1625 | 1427 | Fresh GET with the preceding pair |
| City alone | 1121 | 1052 | 1378 | Requested latitude |
| Unrelated request | 1110 | 1043 | 1308 | Declined |

**Separate regression suite.** Browser-enabled pytest passed 74/74 in 36.21 seconds. Synthetic coverage includes repeated and comma-separated keys, narrower approval, invalid or ambiguous links, unsupported serialization, wide schemas, model and caller override attempts, missing response fields and stale clarifications. Ruff check, format, mypy and the TypeScript/Vite build passed. No education evaluation.

## Repeatable public URL imports

**19 December 2026.** The earlier fresh-import failure remains recorded under [Public API field selection](#public-api-field-selection). The mapper ranked fields using a generated journey, truncated the list to 24 and used sampled model choices as the proposed output. This could omit elevation. For new compiled reads the field inventory is now filtered by the contract and access policy, then ranked by stable operation text and structure. Gemini still reviews relevance and supplies examples. Selector values come from the complete reviewed selection. Explicit edits are validated again on the server. Existing grants remain unchanged.

**Live test.** Three independent local databases, Chrome browser contexts and new bots. Only the [public endpoint](https://api.open-meteo.com/v1/forecast) and [published OpenAPI URL](https://raw.githubusercontent.com/open-meteo/open-meteo/main/openapi/forecast.yml) were entered. No uploads, supplied profile, website or preset mapping. Chrome exercised the dashboard review, approval and local publication controls, then opened a preview session. In runs 2 and 3 it also removed one measurement in the editor and restored defaults before approval. A private observer checked real requests and replies at the MCP gateway. No response data was substituted.

| Fresh import | Profile / mapping ms | Profile / mapping tokens | Three widget turns ms | Three chat token counts | Total tokens |
|---|---|---|---|---|---:|
| 1 | 2021 / 1277 | 562 / 1231 | 1805 / 1742 / 1680 | 1305 / 1393 / 1472 | 5963 |
| 2 | 2336 / 1232 | 642 / 1218 | 1530 / 2283 / 2145 | 1277 / 1365 / 1444 | 5946 |
| 3 | 1896 / 1170 | 641 / 1218 | 2289 / 1495 / 2314 | 1289 / 1377 / 1456 | 5981 |

- All three proposals had the same ordered 22 fields and fixed query, covering all seven ungrouped scalars and all 15 documented current measurements. The final editor showed 423 supported fields, including 401 series fields outside the default. Gemini cited different examples and suggested different optional visitor inputs. Neither affected the selected fields. This is a single API and contract version.
- All nine live replies had provider attribution, the requested measurements and the upstream elevation. Each run sent the pairs (28.61, 77.20), (52.52, 13.41) and (39.74, −104.99) in order for weather, elevation and a changed-coordinate follow-up. Observed elevations were 221, 38 and 1597. Each gateway GET requested the same 15 measurements. Replies still show the full approved projection. Median widget latency was 1805 ms, range 1495–2314 ms.
- Application model `gemini-3.5-flash-lite` returned 15/15 successful responses, 17,890 reported tokens including 12,378 for chat. No live retries, quota failures or paid fallback. Billing-disabled project only. Raw logs and local publications remain private.
- The default loopback demo now opens the shared local workspace without a password. Anyone able to reach it can manage that tenant. Owner attestation, origin checks, tenant isolation, invitation validation and protected tool checks still apply. The manual dashboard, account and bot list each returned 200 without cookies after restart.
- **Scripted checks.** An initial selector test assumed even a one-value contract would show both options in the model packet. Updated the test to check the bounded proposal and kept out-of-bounds rejection. Fixed a nullable-selector type check. Browser-enabled pytest passed 78/78 in 39.44 s. The synthetic MCP smoke test, Ruff check and format, mypy and TypeScript/Vite build passed. No education run or external deployment.

## Focused live replies

**19 December 2026.** Previous widget answers displayed the complete approved projection. ADK now selects the fields to display when choosing the read. The server checks the names, removes the presentation argument before MCP dispatch and formats verified values locally. Follow-ups can reuse selected names and arguments. Returned values never enter model context or request history. The approved upstream request is unchanged. New public imports can include explicitly reviewed unit paths. Old grants, protected policies and the release checks are unchanged.

**Live evaluation.** Used Chrome and the billing-disabled Gemini project with `gemini-3.5-flash-lite`. Tested an existing publication and a fresh local dashboard import using only the [endpoint](https://api.open-meteo.com/v1/forecast) and [schema URL](https://raw.githubusercontent.com/open-meteo/open-meteo/main/openapi/forecast.yml). No uploads, preset answers or supplied business description. The browser exercised approval and local publication. The gateway observer checked outbound arguments, returned measurements, units and attribution. Raw telemetry stayed private.

| Attempt | Gemini calls | Reported tokens | Outcome |
|---|---:|---:|---|
| Initial existing publication | 6 | 11,401 | Six GETs succeeded. Four focused replies passed, including repeat. Overview listed six measurements and the coordinate-only change lost the previous field selection. |
| Fresh profile | 1 | unavailable | Gemini HTTP 503. Saved draft resumed. |
| Onboarding retry | 2 | 1,884 | Profile and mapping passed. Browser test stopped before approval because two field lists matched. Scoped the test to the response list and resumed the same draft. |
| New publication | 2 | 3,496 | Three-measurement overview passed. Elevation timed out upstream. |
| Replay | 2 | 3,496 | Same overview passed. Second upstream timeout. |
| Focused sequence | 5 | 8,912 | Elevation alone and changed coordinates passed. Three upstream GETs returned 503. |
| Temperature and pair | 3 | 5,311 | Temperature alone and wind speed with humidity passed. Repeat timed out. |
| Repeat recheck | 2 | 3,294 | First GET timed out. The follow-up requested clarification because there was no completed read in the new session. |

After fixing the two selection failures, all six successful public reads had the expected focus and attribution across five distinct scenarios. Four timeouts and three upstream HTTP 503s prevented an uninterrupted run and final live repeat verification. No answer values were fabricated. The six successful widget turns took 2897, 2378, 2206, 1694, 5623 and 2282 ms, median 2330 ms. The API returned elevation 38 then 1597 without unit metadata. The temperature-only response included 14.7°C. The pair returned 20 km/h and 25% without temperature or location fields. There were 23 model attempts overall, 37,794 tokens reported across 22 calls. One model call per chat turn. No paid fallback.

**Scripted verification.** The first full suite found a knowledge-only router dependency and a test that exceeded the six-turn viewer allowance. Avoided the registry lookup when no tools exist and separated independent conversations. Browser-enabled tests passed 89/89 in 37.38 s, including repeat, privacy, invalid field rejection before dispatch, focused array output, narrower grants and unit validation. Ruff check and format, mypy, TypeScript/Vite and the synthetic MCP demonstration passed. The restarted dashboard, account and list endpoints returned HTTP 200 without cookies. Education remains held out.

## Live read recovery

**19 December 2026.** Investigated a widget error on an existing local publication. The original chat receipt showed Gemini usage of 1,691 tokens and a failure after 6,337 ms classified as `Denied / upstream_read`. The old receipt labeled the whole turn a provider error and did not preserve a specific network status. Its exact underlying cause remains unknown. The same question worked before the change in a fresh Chrome session (5,827 ms, 1,685 tokens). No grant edits, new import or new publication.

Public GETs now have one bounded retry after a timeout, connection failure or HTTP 502/503/504, with a shared five-second transport budget. Each attempt repeats destination checks and the grant, publication and viewer checks at dispatch. No new inference call. No retry for a Retry-After response, 429, authorization failure, malformed response or policy rejection. Protected credential flows retain their previous behavior. The widget identifies live-source failure separately, retains the draft and avoids duplicating a failed question. Receipts distinguish model failures from failed reads and record redacted public attempt outcomes.

**Live Chrome replay.** Synthetic coordinates from the reported example, the same local publication and the billing-disabled Gemini project using `gemini-3.5-flash-lite`. All four answers rendered with API attribution. Each used one Gemini call and one successful MCP GET, 7,223 reported tokens in total. No automatic retry was needed during this replay.

| Turn | Answer focus | Widget ms | Tokens |
|---|---|---:|---:|
| Original question at 28.61, 77.20 | 13.4°C, 81% relative humidity, apparent temperature 12.9°C | 2344 | 1700 |
| Current temperature there | 13.4°C only | 2042 | 1747 |
| Wind speed and humidity there | 4.1 km/h and 81% | 2109 | 1849 |
| Repeat previous request | Fresh read for the same two fields | 1863 | 1927 |

**Scripted checks.** A simulated timeout followed by a successful clinic GET used a single model turn. Two consecutive timeouts produced the safe live-source error. Other tests checked HTTP status handling, retry deadlines, revocation between attempts and the browser resend path. Browser-enabled pytest passed 103/103 in 43.96 s. Ruff, format, mypy, frontend build and synthetic MCP smoke check passed. No education evaluation.

## Shared runtime pathway design

**19 December 2026.** Recorded the owner’s direction to put available actions and decision rules in a shared template, preserve business-specific data in configuration and let the model select routes at runtime. Reviewed the five-operation mapping cutoff, permitted-term filtering, argument provenance and one-read limit. Documented the [implementation sequence](../docs/IMPLEMENTATION_PLAN.md#runtime-pathway-selection) and cross-domain acceptance cases. Checked documentation links and whitespace. Existing blueprint and reply tests passed 13/13. No executable prompt changes, new runtime capability, external search, inference requests or education evaluation in this checkpoint.

## Runtime pathways

**19 December 2026.** The isolated dashboard used `gemini-3.5-flash-lite` on the billing-disabled project. Synthetic questions and [public URLs only](../docs/MANUAL_ACCEPTANCE.md#test-runtime-pathways) were used. Chrome exercised the Open-Meteo forecast and location search flows. A local HTTP dashboard client exercised Frankfurter. Automated tests recorded actual review decisions and local publications in the isolated database. The manual workspace was not used for these approvals. Public reads traversed the private MCP gateway. No paid provider, new deployment or education data was used.

**Representative completed checks** across the development runs follow. Tokens include provider-reported totals. Chrome milliseconds include the automated confirmation click where needed. Frankfurter times are rounded dashboard client measurements. These are individual samples, not a sustained latency benchmark.

| Request | Observed result | GETs | ms | Tokens |
|---|---|---:|---:|---:|
| Temperature in Delhi | Multiple exact names. Asked for clarification without a forecast | 1 | 2200 | 2741 |
| Temperature in Delhi, India | Sent only Delhi. Matched the country locally, passed 28.65195 and 77.23149, returned 13.1°C | 2 | 2698 | 2444 |
| What about Bengaluru? | Fresh lookup and forecast at 12.97194 and 77.59369, returned 20.6°C | 2 | 3229 | 2492 |
| Humidity with coordinates | Direct forecast, 81% | 1 | 1635 | 2376 |
| Exchange rate from EUR to USD | Called the second review batch operation, returned 1.071 | 1 | 1170 | 1627 |
| Reverse the pair | Fresh reversed path, returned 0.93367 | 1 | 1490 | 1673 |
| Currency name for USD | United States Dollar | 1 | 1520 | 1642 |
| Unrelated creative request following USD | Declined after the dispatch guard | 0 | 770 | 1674 |

All six listed value answers matched their corresponding response fields. All four direct value questions skipped search. The rates were checked against the API payload only. Its date was 20 December while the test host reported 19 December UTC. No independent validation of market freshness was performed. The latest Chrome replay covered all three value turns. The revised out-of-scope guard was retested with the currency-name pair. Earlier observations are retained separately from the latest replays.

**Attempts and failures.** Across development, 54 Gemini attempts reported 93,387 tokens, comprising 10 profile calls (10,595), 18 mapping calls (25,786) and 26 chat calls (57,006). The public gateway observer counted 32 upstream attempts including repeats. No additional model call was needed for confirmation. Documentation fetches are separate. Totals include failed validation, incomplete runs and retries. Raw diagnostic logs stay private.

- A separate public documentation probe for Nager.Date failed the intake status or media check. No operation was called. Two early weather imports lost the primary read when a generated profile described only the lookup. Per-operation evidence restored it. The next attempt lacked a compatible transfer because the destination represented numeric inputs as strings. Explicit reviewed serialization enabled the match.
- Two currency profile attempts failed evidence checks for a rule link and a condition. API summaries are now marked discovery-only. The later profile succeeded in 1304 ms. Its first mapping batch took 2111 ms. Two second-batch attempts failed field or evidence validation (1897 and 1823 ms). The latter omitted the root array prefix from three exact row fields. Canonicalizing only root-row paths against the approved inventory allowed the retry in 2414 ms. All nine reads reached review in batches of five and four.
- Two browser automation runs timed out locating the first approval after creation. Reopening the saved drafts completed both reviews. The dashboard now clears stale list entries after creation. The last weather import took 1188, 1307 and 980 ms for profile and mappings respectively (2819 total tokens). Approval and chat were verified on the resumed draft.
- An unrelated request after currency questions initially triggered a clarification. Another run replayed the previous read and returned the currency name. The dispatch check now rejects a history-only replay when all current content is withheld. The same two-message sequence then returned one live result and a refusal with just one GET.

**Scripted and local checks.** Synthetic inventory tests exercised a root array feeding a versioned API, a late-batch operation, optional field absence, one-shot consent, grant revocation between calls and during final release. Tests also cover ambiguous, conflicting and expired references, private terms, scope changes, protected routes and stale replay. Two earlier presentation tests exposed a missing description in a minimal schema. A safe default restored them. Final browser-enabled regression passed 112/112 in 49.82 s. Ruff check and format, mypy, production web build, synthetic demo and loopback HTTP 200 passed.

**Limits.** Search requires an approved structured public service. The current transfer language and limits are described in the [README](../README.md#public-lookup-and-dependent-reads). A live join was verified in one domain and a scripted join in another. No general web browsing, arbitrary joins or long chains. No guarantee of first-attempt model validity. Freeze remains on hold.

## Shared search and dynamic plans

**20 December 2026 · Build and test.** The goal was to resolve missing public inputs without requiring an owner to supply a lookup API. The global chat contract offers search and ordered public plans. Each new publication must opt in. The model chooses the steps and field bindings. The server retains the terms, discloses transfers, validates the plan twice and checks authority before each GET and release. Withdrawing the option survives rollback. The previous custom route remains available.

**Scope and cost.** [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) listed Google Search grounding as unavailable on the tested free tier. A shared MCP resolver uses [Wikipedia search](https://www.mediawiki.org/wiki/API:Search) and [Wikidata](https://www.wikidata.org/wiki/Wikidata:Data_access) instead. Only a single matching entity and consistent usable statements can supply a value. The [shared contract](../config/public_search.json) defines nine attributes across coordinates and several code standards. No provider API keys, paid search fallback or arbitrary web destinations. This is a bounded subset of public information. Exact matching can miss aliases, and a single matching article does not prove a name has only one meaning. The operator contact for a production Wikimedia client remains unspecified.

**Live method.** Billing-disabled Gemini `gemini-3.5-flash-lite`, isolated local PostgreSQL, native ADK, private MCP, synthetic visitor questions and only the public URL inputs in the [walkthrough](../docs/MANUAL_ACCEPTANCE.md#test-shared-search). No additional lookup API was registered. A Chrome run created and reviewed a fresh forecast bot through the dashboard. The widget replay used that publication after corrections. A separate dashboard HTTP run imported the exchange-rate contract across two batches, reviewed nine operations and approved two. The last currency replay followed the search-step syntax fix. Each replay used a new visitor session. Times include automatic visitor confirmation when applicable and exclude human reading time. Values were compared with the corresponding API payload, without independent validation of source accuracy.

| Latest replay | Observed answer | Upstream GETs | Elapsed | Model ms | Reported tokens |
|---|---|---:|---:|---:|---:|
| Chrome, Delhi with qualifier | 13.3 °C | 3 | 3.438 s | 1192 | 2939 |
| Chrome, changed subject Bengaluru | 18.8 °C | 3 | 4.001 s | 1742 | 2987 |
| Chrome, direct coordinates | 81% humidity | 1 | 3.019 s | 2949 | 2767 |
| HTTP, two named currencies | EUR/JPY 173.09 | 5 | 5.33 s | 1248 | 3545 |
| HTTP, one name and one supplied code | JPY/USD 0.006187 | 3 | 2.82 s | 1072 | 3269 |
| HTTP, two supplied codes | USD/EUR 0.93377 | 1 | 1.82 s | 1794 | 2629 |

All six latest answers matched. Six model calls used 18,136 tokens. Four confirmations required zero additional inference calls. The two direct reads skipped search. The other four used five searches, each with two GETs. This is a small replay set, not a reliability estimate.

**Attempts and failures.** Across the private shared-search runs, 38 model attempts reported 99,110 tokens. Profile used 3 calls and 2,155 tokens, mapping 4 and 6,589, chat 31 and 90,366. The gateway observer counted 44 upstream requests across development, including 14 Wikipedia, 14 Wikidata, 6 forecast and 10 currency calls. Intake fetches are separate. Logs stay private.

- Initial weather plans asked for available inputs, prefixed an operation name incorrectly or declined a follow-up without a usable initial plan. Two searches returned valid statements whose item ID prefix was lowercase. The verifier now normalizes ID case while checking the exact item and property. The next Delhi read succeeded, then the local rolling admission limit blocked two messages with HTTP 429.
- The first browser session resolved both subjects but returned the API's echoed coordinates on both turns. Direct humidity used a shortened field path and prompted clarification. Input echoes are now separated from requested fields. A bare scalar leaf can resolve only when unique across the contract and approved. The same three questions passed on replay.
- Initial currency plans used a name as a code, tried passing placeholders directly or provided too few steps. The gateway withheld the calls. One denial was classified as provider_error with argument_evidence by the inference wrapper. A later two-name attempt reached the correct endpoint but requested absent optional provider details and failed projection. Final-step focus now excludes unrequested metadata. One further correct dependency graph used shorthand search subjects and the composite action name inside the graph. Normalization accepts only a recognized search action and an existing opaque reference, with all bindings and fields still validated. The final run exercised both explicit steps and the shorthand tool.

**Scripted checks.** The synthetic inventory test chained a public fact, branch lookup and inventory read using differently named fields. This multi-business-operation example used scripted model and upstream responses. Other cases cover cycles, stale grants, approval rollback, conflicting facts, network failure, unapproved projections, consent replay, and revocation between requests and before answer release. Browser-enabled pytest passed 122/122 in 59.54 s. Ruff check and format, mypy, web production build, synthetic owner demo and the restarted dashboard HTTP 200 check passed. No external deployment, freeze or education run.

## Owner and installation checkpoint

25 December 2026. The default local launcher now uses first-run password setup and server-side sessions. Existing credentials are preserved. External widget admission uses an exact homepage script challenge, a scoped frame policy and an owner-issued single-use invitation. Browser-enabled workspace suite passed 18/18. A new isolated HTTP test with scripted homepage content passed separately, including missing proof, reused invitation and teardown of an active visitor. Build and mypy passed. No live model calls for these checks. The new cross-origin browser workflow remains to be exercised.

## Phase one browser verification

25 December 2026. The acceptance path used the dashboard and a separate local site with a homepage editor. An isolated PostgreSQL workspace, two synthetic HTTP APIs and an OAuth issuer exercised the real ADK and private MCP gateway. Only the fixture explicitly admitted these loopback origins. The application has no per-business adapter for this flow.

**Live inference.** Ran `BOTMERGE_TEST_BROWSER=1 BOTMERGE_TEST_INSTALL_LIVE=1 .venv/bin/pytest -qs --tb=short tests/test_installation.py` with gemini-3.5-flash-lite. The first profile call returned 401 in 324 ms. After the owner updated the private key, a fresh profile call returned 503 in 1,818 ms. Neither run reached a business read. The next fresh Chrome run passed in 20.05 s including one UI retry of a service mapping. The following receipts measure inference, excluding site and gateway time.

| Stage in passing run | Outcome | ms | Reported tokens |
|---|---|---:|---:|
| Profile | Success | 2,064 | 695 |
| Public mapping | Success | 1,045 | 795 |
| Service mapping | HTTP 503 | 1,279 | Unknown |
| Service mapping after Retry onboarding | Success | 1,193 | 728 |
| Public question | Success | 1,297 | 1,893 |
| Service question | Success | 1,109 | 1,932 |

Eight Gemini attempts across three runs, six in the passing run. The five successful calls reported 6,043 tokens in total. No usage was reported for the three provider errors. Six SDK deprecation warnings accompanied the passing run.

**Observed result.** The owner set and changed a password, signed back in, supplied an API endpoint and a synthetic business description, approved the first read, added a second contract by URL, connected a restricted client and published locally. Verification rejected the missing snippet. Saving the generated snippet through the independent site editor enabled verification and an invitation. A fresh browser context with no cookies returned the expected bicycle availability (31) and workshop capacity (57), 2/2 correct. The upstreams saw one public GET, one OAuth exchange and one authenticated GET. Neither reply exposed the private note. Visitor access to the owner API returned 401. Link replay and a message after disconnect returned 403. The owner removed the secondary source. Checks found no service secret or token in model requests or inspected workspace, grant, event, publication and inference rows.

**Scripted and local checks.** Early browser attempts picked the wrong source form, omitted the required explicit loopback origin and raced a publication refresh. The harness now selects the add form, supplies the local endpoint and waits for publication. Scripted Gemini coverage additionally exercised private key save/removal, credential rotation, uploaded contract replacement and disconnection. Review found missing edit controls after failed imports and a refresh guard that ignored standalone managed contracts. Both fixes have regression tests. The final `BOTMERGE_TEST_BROWSER=1 .venv/bin/pytest -q --tb=short` passed 127/127 in 73.96 s. Ruff check and format, mypy, web production build and the offline synthetic owner demo passed. After restart, Chrome verified the existing workspace with its private password file. Dashboard, sign-in, bot list and all bot detail requests returned 200. The bot list returned 401 before login and after logout.

**Boundary.** This tested a separate local host with synthetic services and controlled invitations. Internet hosting, external customer identity provisioning and unrestricted anonymous chat were outside the run. No deployment or education evaluation. Freeze stays on hold.
