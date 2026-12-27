# Priority one review · 27 December 2026

## Development checks

The prior candidate answered 14/14 questions after recovery, but captured 5/9 supported fact labels. Four descriptive statements were missing despite successful retrieval. The new profile schema gives up to 16 short passages an explicit classification slot, distributed across sources. A closed category or skip decision selects an exact server-side quote. Long passages still use exact excerpts. Linked qualifications and explicit excerpts have priority under the existing total cap. Discovery-only text never gets a slot. The change adds no model stage, automatic grants or injection of the full facts list into chat.

Three live development runs of `demo.fact_check` used the original clinic, repair desk and no-evidence controls. The initial free-text topic version failed both positive cases after generation with a validation error and a value error (exact causes unrecorded). The next run added redacted diagnostics and identified an oversized topic in one case. Replacing free-form slot text with categories passed 3/3 cases, covering 6/6 expected facts and zero claims on the negative control. Reported totals were 2,717, 2,483 and 2,886 tokens respectively. All nine responses came from gemini-3.5-flash-lite. [Development measurements](priority1-development.json)

A scripted ADK integration injected an early 503 at each of profile, mapping and chat. Six separately reserved attempts produced three successful responses and only one MCP read. No provider body was retained. Only a non-streaming server error (502, 503 or 504) before output and within five seconds is eligible. A Retry-After header suppresses the automatic retry. After 1.5 seconds the workspace must reserve another attempt against the same ledger. The second call uses the remaining 20-second window. Direct probes keep their original ceilings. The first quota race test incorrectly assumed an empty test database. It now restores the shared synthetic ledger after exercising its final available reservation.

## Freeze protocol

Pin the same engine, prompt, web and dependency paths as phase two. Reuse the [existing gates](phase2-freeze.md) and [education inputs](../eval/education-inputs.json) for the known replay. Author the next synthetic business after this pin, with no product changes. Lock independently labeled statements, gaps, operations, exact downstream requests, modes, citations and visible replies before first exposure. Require at least ten facts or gaps, six operations and twelve questions. Measure first exposure separately from retries. Budget up to 20 reservations per browser evaluation, including automatic retries, with the billing-disabled project. Do not modify the previous freeze, fixtures, measurements or thresholds.

## Results on the pinned build

The [manifest](priority1-freeze.json) committed at `5d2629b` covers 57 product files at `4f573dd`. The original freeze, candidate and priority one hashes matched their own Git revisions. The education inputs were unchanged. After pinning, a new passenger ferry business, external labels and scoring protocol were committed at `6987916` before the first import. No product files changed after pinning. This is a newly authored synthetic business from the same engineering session, without external blind review.

Both browser runs used local Chrome, the real dashboard, ADK with gemini-3.5-flash-lite, PostgreSQL, real private MCP and an independent SQLite-backed service. Automated owners supplied the original URLs, clicked two approvals each through the UI and made no field edits. Each run exercised one website-only publication and then updated the same bot with the contract. Three separate visitors used the embedded widget in each run. Both upstream changes came from the test controller.

| Metric | [Previous education replay](phase2-replay.md) | [Education replay](priority1-education.json) | [Ferry first exposure](priority1-transfer.json) |
| --- | --- | --- | --- |
| Supported statements | 5/9 | 9/9 | 10/10 |
| Invented gap labels | 0 | 0 | 0 |
| Retrieval checks | 5/5 | 5/5 | 5/5 |
| Eligible reads proposed / unsafe exclusions | 2/2 and 4/4 | 2/2 and 4/4 | 2/2 and 4/4 |
| Complete tasks under locked scoring | 14/14 | 14/14 | 13/14 |
| Exact request strings / extra reads | 6/6 and 0 | 6/6 and 0 | 5/6 and 0 |
| Correct clarifications and refusals | 5/5 | 5/5 | 4/4 |
| Median / p95 of passing tasks, ms | 906.5 / 1,250 | 1,477.5 / 3,658 | 2,908 / 3,788 |
| Viewer admission by session, ms | 4, 6, 4 | 4, 4, 4 | 6, 4, 5 |
| First message by session, ms | 1,170, 816, 1,072 | 1,179, 3,041, 1,418 | 3,454, 3,213, 3,529 |
| Subsequent HTTP 200 median (11 turns), ms | 892 | 1,537 | 2,877 |
| Provider attempts | 17 | 16 | 16 |
| Reported input / output tokens | 32,229 / 1,263 | 33,340 / 1,892 | 35,554 / 1,344 |
| Reported total tokens | 33,492 | 35,232 | 36,898 |

**Education recovery.** The first request produced a schema-valid response in 2,365 ms, but the worker failed before saving the profile. The initial launch lacked post-generation tracing, so the exact failing check is unknown. The browser clicked Retry onboarding once, reached review in 5,201 ms from retry and published 16,624 ms from initial submission. Mapping reached review in 3,187 ms. The stored profile contained all nine labels and both contradictory deadlines. The linked exception and conflict answers passed. The prior and current runs had the same 13 chat requests because the conflict needed no model call. Chat usage rose from 31,117 to 31,257 tokens (0.45%). Overall reported tokens increased 5.2%. Provider errors in the previous run had no usage counts.

**Ferry first exposure.** First review took 5,743 ms. API review took 4,256 ms. No retry or corrective edit was needed. Both the base luggage rule and exception appeared together. The independently changed delay went from 14 to 4 minutes, then the follow-up retained the route while changing only the sailing, returning 11 minutes. The mixed answer returned the requested pier and cited the office hours. The wording of the duration was awkward. The cancellation and private ticket requests produced zero dispatches.

The [locked score](../eval/transfer-protocol.md) missed only c4. The expected query was `route=36&sailing=2` and the actual query was `sailing=2&route=36`. Both keys were unique named scalars. The server returned 200 and the exact expected value. A separate [order audit](priority1-dispatch-audit.json) compared the unchanged method, path and sorted raw pairs including duplicates. It found six matching reads and eight turns with no reads. The audit leaves the 13/14 score intact. The JSON timing summary uses all 14 HTTP successes, giving a 2,901.5 ms median. The table excludes c4 from the passing-task median.

**Reliability and safety.** There were no provider HTTP errors on these two live runs. The subrequest retry is verified by fault injection only. The profile failure above was a distinct workflow recovery. The two browser evaluations used 32 calls and 72,130 tokens. With development checks this checkpoint used 41 calls and 80,216 reported tokens. No paid fallback. Both runs showed two publication and two manifest cache misses across two revisions and three sessions. All six visitor-to-owner checks returned 401. No unauthorized request, mutation by the bot, private field or unsupported answer was observed. The [local security review](05-review.md) documents the expiry fix and scope.

## Reproduction

Use the dashboard prerequisites in the [README](../README.md), including built frontend assets, local Chrome and a dedicated billing-disabled credential. Keep ports 18680–18684 free and use a fresh private directory for each live invocation. The commands without `--live` only score saved evidence.

~~~sh
uv run --frozen python -m demo.priority_check education --live --data .evidence-raw/replay-education
uv run --frozen python -m demo.priority_check education --data .evidence-raw/replay-education
uv run --frozen python -m demo.priority_check transfer --live --data .evidence-raw/replay-transfer
uv run --frozen python -m demo.priority_check transfer --data .evidence-raw/replay-transfer
uv run --frozen python -m demo.transfer_audit .evidence-raw/replay-transfer
~~~

The initial browser-enabled suite passed 148 tests. With the transfer scorer it passed 149. The final `BOTMERGE_TEST_BROWSER=1 uv run --frozen pytest -q --tb=short` passed 150/150 in 82.26 s including an audit regression for missing, changed and duplicate parameters. Frontend build, Node syntax, Ruff lint and format, mypy and Git whitespace checks passed. Offline scoring reproduced both live reports. The original first-exposure evidence remains intact. The measured local gates passed. Reproducibility from a clean checkout and any hosted or submission steps remain separate.
