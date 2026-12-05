# Fresh live acceptance attempt on 965c9fe

**Decision — hold the engine and prompt freeze.** The dedicated Gemini credential was absent in the default process, the approved evaluator launch context and the desktop launch environment. The normal dashboard was initially offline. No fresh Gemini request reached the provider. Authentication, latency and token usage on this revision remain unmeasured.

| Fresh check | Observed result |
|---|---|
| Live commerce evaluator | `demo.release_check --live` exited at its dedicated-credential check. Zero requests and zero retries. Intended model `gemini-3.5-flash-lite`. |
| Dashboard and ingestion | In a newly provisioned local workspace, Chrome signed in, uploaded the clinic’s original OpenAPI contract through Connections, selected the source, attached a synthetic TXT file and started onboarding. The real crawler and document reader persisted four passages from three distinct sources, including the linked hours page and the uploaded policy. The owner could preview them after the failure. |
| Profile, tool generation and publication | The standard ADK adapter stopped during domain understanding before it could create the provider client. PostgreSQL recorded one application budget reservation, zero inference receipts, no profile, zero mapped sources and no publication. Chrome displayed **Retry onboarding**. |
| Runtime and protected reads | The unpublished draft could not serve a widget. Fresh Gemini tool selection, arguments, knowledge-only, MCP-only and combined responses, session reuse, protected reads and model-input credential isolation have no live score from this attempt. |
| Context-dependent conversation | Source inspection found a separate freeze concern. For “And 2026-12-15?” the production tokenizer returned an empty set of content words. The runtime then returns an abstention before argument extraction. ADK persists viewer sessions and uses `include_contents="none"` for model calls. Two fully specified questions in one viewer session cannot establish that the bot can resolve this follow-up. The manual guide includes it as its own acceptance case. |

The first Chrome rehearsal timed out selecting the website by exact accessible label after a successful source registration. The immediate retry encountered an occupied port during local startup. The completed rehearsal used the form’s website selector and fresh loopback ports. All three ran without provider traffic. The earlier failed mapping remains in [build evidence](03-build.md).

The separate browser-enabled regression command `BOTMERGE_TEST_BROWSER=1 .venv/bin/pytest -q --tb=short` passed 56/56 in 27.53 s using deterministic inference. No engine or prompt files changed.

## Comparison with earlier measurements

| Source | Measured outcome | Response latency | Provider usage |
|---|---|---|---|
| Earlier live public APIs, two viewers | 4/4 value-checked dynamic reads | First messages 2,388 / 5,453 ms. Second messages 9,972 / 6,391 ms. Admission 3 / 4 ms. | First messages 1,348 / 1,310 tokens. Second messages 1,351 / 1,310. Total 5,319 across four calls. |
| Earlier live protected reads | Two own-record successes and two cross-customer denials. Twelve stored ADK events inspected. | Own-record messages 1,859 / 1,257 ms. Denied messages 1,057 / 5,647 ms. | 2,533 reported tokens across six calls, including profile and mapping. |
| Accepted scripted commerce replay | 7/7 turns with real MCP. At most three of seventeen passages per model input. | First messages 87.40 / 55.84 ms. First subsequent messages 35.33 / 43.06 ms. | Zero provider calls. |
| Fresh live acceptance attempt | Stopped before first inference | No model or widget-response latency sample | Zero provider requests. No usage receipt. |

Both earlier live runs used `gemini-3.5-flash-lite`. The fixtures differ and the fresh sample count is zero, so a timing or token delta cannot be calculated. [Public API receipts](2026-12-05-public-apis.json) · [Protected receipts](2026-12-05-delegated.json) · [Scripted commerce measurements](2026-12-05-final-runtime.json)

Resume with the billing-disabled credential in the launch environment. Use the [manual acceptance guide](../docs/MANUAL_ACCEPTANCE.md) for owner onboarding, dependent turns and a second viewer. Run the existing protected evaluator with `--live`, retain first failures and review the counts before any retry. Education remains sealed.
