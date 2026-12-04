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
