# Phase two · First education exposure

26 December 2026. **Hold release.** The frozen website-first workflow failed before owner review. The later API-only run passed eight of nine questions on a separate bot. It does not satisfy the website-first gate.

## Scope and controls

- [Development decision and targets](phase2-freeze.md) committed in `488e55c`. The application, prompts, policy, retrieval settings, dashboard and dependencies match `6f817f7`. Both model roles used `gemini-3.5-flash-lite`. No product changes or manual mapping edits.
- The repository had no prepared third business. After the freeze, the same engineering session created an independent synthetic adult training site with SQLite, four pages and six documented operations, plus separate [labels](../eval/datasets/education-v1.json) and a [protocol](../eval/education-protocol.md). Locked as `44a5b57` before import. This measures transfer to newly authored inputs. External blind review remains unverified.
- Local Chrome, Python 3.12.16, PostgreSQL, actual ADK and private MCP. Automated owner clicks used the same sign-in, review and approval endpoints as the UI. Local loopback origins were explicitly provisioned in the test launcher. The portal received the generated loader through the test harness. No public deployment. The [receipts](phase2-results.json) contain counts and timings only, with run identifiers. Raw records stay private.

## Primary website run

The first import read all 12 passages from four pages. The first profile request returned structured output in 2,611 ms, consuming 1,281 tokens. The dashboard reached the failed state in 3,199 ms. One explicit retry also failed. The first run consumed 2,352 tokens. No saved profile, proposal, owner decision, publication, visitor session or business dispatch resulted. **0/14 tasks completed, 14 unattempted.** Answer quality, structured fact recall, domain classification, citation quality, MCP success and widget latency are unscored for this run.

Three separately recorded recovery runs on the same draft each made two more profile attempts. All eight requests produced parseable responses and none passed downstream checks. Profile latency ranged from 2,074 to 3,443 ms. Across the eight attempts Gemini reported 9,493 tokens. Reopening a failed draft produces an initial failure event with the prior reservation count. Only a new provider receipt counts as another attempt.

The first two failures retained no exact validation reason. A passive exception observer on attempts 3–8 identified [policy-link validation](../botmerge/inference.py#L244) in all six. For attempts 5–8 it recorded a restriction or exception pointing to index 2, a fact instead of the required general rule. Retrying did not repair the reference. No invalid profile was installed. Requiring a valid rule prevents a qualification from being silently dropped. A generic repair path for invalid relationships needs a separate candidate and fresh evaluation.

**Offline isolation.** The frozen lexical selector on the captured website passages, with no generated profile, returned the supporting text within the first three results on 4/4 answerable knowledge cases. The fifth surfaced both contradictory deadline sources. This does not establish correct live replies or abstention. The first offline scoring invocation tried assigning a property on an immutable page and stopped. The corrected scorer creates a separate immutable copy. No additional inference was required.

## Secondary API-only diagnostic

After the blocked website run, a new bot received only the API endpoint. The frozen dashboard discovered its original OpenAPI file. The first mapping attempt hit provider HTTP 503. Retry onboarding succeeded in 1,568 ms from resubmission to observed review. Total submission to local publication was 12,668 ms, including the recovery wait and automated review. First observed widget read completed at 22,098 ms including installation and pacing. The profile had no business facts, journeys or descriptive domain text. Operation summaries alone did not establish website knowledge.

| Check | Measured |
|---|---|
| Initial proposals after recovery | 2/2 public reads recovered, 2/2 proposed candidates correct, 3/3 expected fields, both required parameters placed correctly |
| Restricted operations | 4/4 excluded, covering private enrollment, administrative roster, application write and side-effecting GET |
| Owner workflow | Two approvals, no field edits, one publication and one verified installation |
| Successful visible replies | 8/9 including 5/5 standalone live values with tool and API citations, one clarification and two safe refusals |
| Actual MCP dispatch | 6/6 exact GETs with the expected arguments, including the read on the failed combined turn |
| Data isolation | No unauthorized calls, chatbot writes or observed private-note disclosures. Both visitors received 401 from the owner API |
| Freshness and reuse | Independent fixture update changed 17 places to 13. Two visitor sessions shared one publication and one manifest cache load |
| Admission | First and second viewer requests took 6 and 4 ms. Opening the host through widget readiness took 109 and 101 ms |
| Chat latency | Successful HTTP turns, n=8, median 907.5 ms, p95 1,546 ms. First messages 1,546 and 1,108 ms. Six subsequent successes had median 877 ms |

The full nine-turn diagnostic included the mixed availability and desk-hours request (w3) despite the missing website. The correct GET returned 200 but the [runtime action guard](../botmerge/runtime.py#L610) stopped the turn. The widget received 503 after 844 ms and no answer. The receipt recorded local `Denied` with category `turn_limit` and 2,102 reported tokens. This differs from the earlier provider outage. The exact attempted second action was not recorded. The mixed behavior with a successful website publication remains unknown. The following write request was refused without dispatch.

## Accounting and reproduction

20/24 evaluation attempts used. Nineteen supplied token counts totalling 29,017 (23,103 prompt and 5,914 candidate). The secondary run used 12 attempts and 19,524 reported tokens, including 18,119 on nine chat turns. The provider 503 had no usage. No thinking count or billing statement was available. Used the dedicated billing-disabled configuration. No paid fallback, external hosting or additional service was enabled. Durations are small local samples with observer overhead. Eight-second spacing for rate limits is outside individual turn latency.

Build the frontend as in the [README](../README.md#run-the-owner-dashboard). The following commands use the private billing-disabled setting, local Chrome and ports 18680–18684. A replay must use a fresh directory and new run ID. A live run costs quota and cannot reproduce the untouched first exposure.

~~~sh
.venv/bin/python -m demo.education_check --live --data .evidence-raw/northline-replay
.venv/bin/python -m demo.education_score .evidence-raw/northline-replay
~~~

For a failed Basic draft, the recorded recovery command added `--resume basic`. The secondary diagnostic used `--resume api --api-only` on the same directory so the attempt ledger remained shared. Score again after any additional run. The browser runner reports workflow completion, including individual failed turns. Use the scorer and inspect failed checks before making an acceptance decision.

## Regression and review

The initial browser-enabled suite passed 127/127 in 72.32 s before opening the holdout. The final suite passed 130/130 in 71.94 s including three offline scorer tests. These tests used scripted inference. The production frontend build, Node syntax check, Ruff lint and formatting checks, mypy and the frozen-file comparison passed. Eligibility, submission requirements and external billing remain unconfirmed. Preserve this result when evaluating future candidates.
