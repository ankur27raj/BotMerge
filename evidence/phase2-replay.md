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
