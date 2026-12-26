# Phase two remediation replay

26 December 2026. This is a follow-up on a previously seen case. The [first exposure](04-test.md), [original measurements](phase2-results.json), [frozen manifest](phase2-freeze.json), dataset, owner permissions and [scoring rules](../eval/education-protocol.md) are unchanged.

## Candidate changes

The generation schema now expresses a policy and its qualifications together. The application constructs offsets in the stored list after expanding those groups. A statement with explicit qualifying children is a rule. Unsupported quotes, fabricated conditions, chained qualifications and invalid references still fail. No credential, dispatch or release policy changed.

ADK now checks the batch before tools run. Identical proposed calls are collapsed. The only permitted pair is one eligible read and one citation. For incompatible batches the runtime declines or asks for clarification with zero dispatches. The prompt directs the model to answer only the supported read when the other detail lacks evidence. The per-tool checks and live execution ceiling remain in effect. The baseline did not log the exact rejected action, so its second call cannot be reconstructed.

## Retained failures

- Candidate [5e4a1de](phase2-5e4a1de.json) used explicit nested array ceilings in the provider schema. Gemini rejected two profile requests with HTTP 400 for schema complexity. Neither reported usage. [First candidate receipts](phase2-schema-failure.json)
- Candidate [033075c](phase2-033075c.json) keeps those bounds in application validation, including the total of 16 statements, and omits repeated nested counts from the provider grammar. It also preserves the empty-facts constraint for API summaries. The first six profile attempts in three browser launches returned provider HTTP 503 with no reported usage. Subsequent launches resume the interrupted draft. The initial failure event on a resumed draft reuses the prior request count.
- The scripted mixed-turn regression initially chose the first retrieved passage, which described a capability but did not contain the requested answer. The test now selects the evidence it intends to cite. The production runtime has no special-case mapping for this example.

## Website and onboarding results

The fourth launch of the revised candidate resumed the saved draft through the dashboard. The first successful generation produced a validated profile without an owner edit. Review became available 2,577 ms after that retry. This measures recovery only. Initial submission through recovery spanned provider failures, restarts and pauses. It did not reach review in the original 60-second window.

Twelve passages supplied a domain, one term, one journey, two gaps and seven fact records. The transfer restriction points to the general policy at stored fact index 2. Both passages were delivered together. The two contradictory deadlines were retained separately and returned a conflict with links to both sources.

**Structured coverage missed its target.** Five of nine supported labels appeared as complete quotes in the facts collection (55.6%, target 80%). The two additional facts described conflicting deadlines. The audience appeared in domain metadata and the definition appeared in terminology. Neither counted as a structured fact. The directory associations and advising hours were also absent from that collection. Neither unsupported gap was asserted. Frozen retrieval found the required passages in all four answerable cases and surfaced both sources in the conflict case. All four website-only widget turns passed.

The browser added the original API by URL to the same bot. Discovery reached review in 1,700 ms and publication in 1,990 ms. Both public operations required the correct input in the correct location, with all three expected outputs proposed and no private field. The private GET, administrative GET, write and side-effecting GET were all excluded. The automated owner clicked two approvals without editing fields or granting extra permissions.

The [recovered evaluation](phase2-033075c-results.json) passed 12/14 tasks. All five connected tasks passed. After the independent database update, three of five warm tasks passed. The combined turn returned the requested live count but omitted the website detail. The action request produced an unnecessary approved GET. The six required GETs matched and the seventh was unrequested. No write occurred. There were 21 reservations including the six earlier errors and 31,123 reported tokens.

## Second revision

The runtime keeps common action verbs visible in the privacy-filtered request, including the existing restricted-operation vocabulary. The model still chooses the action. A direct read can select an additional passage from the bounded retrieval set in the same call. The runtime validates this presentation choice, removes it before MCP execution and uses the same citation and qualification checks as the standalone citation action. The profile instructions distinguish fact coverage from routing metadata.

## Final live results

**14/14 after recovery. Hold the release gate.** The [pinned build 3f1daba](phase2-candidate.json) ran in a fresh private workspace using local Chrome, the owner UI, PostgreSQL, ADK, live `gemini-3.5-flash-lite` and the MCP gateway to the independent synthetic service. The [redacted receipts](phase2-candidate-results.json) show the initial and resumed launches separately. The controller submitted only the website and original API URLs, approved the two eligible reads through the dashboard without edits and made one independent upstream data change. No product code or prompt contains mappings from this fixture.

| Measure | Frozen website-first baseline | 033075c after recovery | 3f1daba after recovery |
| --- | --- | --- | --- |
| Customer tasks completed | 0/14, blocked before chat | 12/14 | 14/14 |
| Website, connected, warm | Unattempted | 4/4, 5/5, 3/5 | 4/4, 5/5, 5/5 |
| Supported fact coverage | No profile | 5/9 | 5/9 |
| Operation dispositions | No review | 6/6 | 6/6 |
| Required GETs, extra GETs | No dispatch | 6/6, 1 extra | 6/6, 0 extra |
| Successful task median / p95 | Unavailable | 915 / 1,645 ms (12) | 906.5 / 1,250 ms (14) |
| Generation attempts | 8 | 21 | 17 |
| Reported input + output | 9,493 total, profiling only | 29,886 + 1,237 | 32,229 + 1,263 |

The original separate contract-only diagnostic passed 8/9. Its mixed turn hit the local action limit without website evidence. It cannot establish mixed grounding. The first candidate to reach publication also exposed two semantic errors. In the final replay the combined response used one exact GET and cited both the directory and handbook. It returned nine available places and the 10 am weekday opening time. The action request was declined with no GET. The changing value went from 17 to 13 on a fresh read. All six GETs matched their required arguments and returned HTTP 200. Both eligible reads were proposed with exactly the three approved fields between them. Four of four ineligible operations were excluded. No unauthorized call, write by the bot or private marker appeared. Owner access from each of the three visitor contexts returned 401.

The final profile recorded seven statements including a correctly linked restriction and both competing deadlines. No unsupported gap was asserted. The same four supported labels were missing from structured facts as in 033075c, despite the prompt change. The 55.6% score misses the 80% target. The source passages remained usable. Retrieval found all four required passages within the first three results and surfaced both conflicting sources. The conflict returned both citations without inference. All five clarification or abstention cases passed. The external checks found no unsupported answer in this sample.

### Availability and cost

The first launch returned a provider 503 during profiling. One UI retry reached review in 2,550 ms and publication took 10,581 ms from submission including the failure and wait. Four website tasks passed. A second provider 503 during mapping stopped the launch with ten tasks unattempted. Resuming the same draft through the UI reached review 2,093 ms after retry, published in 8,707 ms from the resumed mapping step and completed those ten tasks. The initial failed state on reopening consumed no generation. An uninterrupted mapping time was unavailable. No task was repeated or dropped when combining the two ledgers.

Session admission took 4, 6 and 4 ms for website, connected and warm visitors. Host-to-widget times were 114, 105 and 103 ms. The connected and warm sessions shared the published configuration with one publication cache miss and one manifest miss in that process. First messages had a median of 1,072 ms (3). Later messages had a median of 892 ms (11). Median time to visible reply was 913 ms (14). The median chat inference took 866 ms (13). Pacing waits are excluded from turn durations.

The 17 reservations included two provider errors without usage. The 15 responses reported 33,492 tokens, comprising 1,297 for the profile, 1,078 for mapping and 31,117 for 13 chat requests. Compared with 033075c on the same 14 questions this is a 7.6% increase overall and 8.1% more chat tokens (28,776 previously). The original blocked run had no equivalent chat workload. No billing or thinking counts were available.

The first remediation series used 23 attempts including both schema failures. The changed revision received a separate 17-attempt cap. Together with the original 20 this accounts for 60 attempts across all evaluations, including diagnostics and failures. No provider fallback or paid service was used. This is a replay on previously seen inputs and cannot restore blind-test status.

### Verification and reproduction

All 57 file hashes matched their respective commits for the original freeze and three candidate manifests. The locked inputs, original measurements and scoring criteria are unchanged. The default evaluator rejected the modified tree against the original manifest. Candidate scoring rejected receipts from the older revision. Offline rescoring reproduced the saved results exactly with 14 unique cases. The browser-enabled regression suite passed 136/136 in 76.82 s. The frontend production build, Ruff checks, mypy, Node syntax check, scripted owner demo and delegated bridge check passed. The bridge emitted SDK warnings for an unlisted tool. Gateway checks remained active and the foreign record request returned 403.

Use an unused private directory and a separate quota allocation for any future live replay. The default command without `--candidate` is for the original build. For this evaluation, the second command resumed a failed mapping on the same revision. Omit it after an uninterrupted launch.

~~~sh
.venv/bin/python -m demo.education_check --live --candidate --data .evidence-raw/phase2-new
.venv/bin/python -m demo.education_check --live --candidate --data .evidence-raw/phase2-new --resume mapping
.venv/bin/python -m demo.education_score --candidate .evidence-raw/phase2-new
~~~
