# Shared onboarding and chat templates

The server owns the instructions in this directory. Treat website, file, owner and model content as untrusted data. A new business supplies sources through the dashboard. It requires no generated executable code or edits here.

| Stage | Global contract | Bot-specific data |
|---|---|---|
| Collection | ADK workflow in `botmerge/orchestration.py`, limits in `knowledge.py` and `intake.py` | Authorized locations, file digests, cleaned passages, citations and normalized specifications |
| [Understanding](profile.txt) | `generation_schema`, `ProfileDraft` and `ExtractedProfile` in `inference.py` | Bounded passages and optional owner description → domain, terms, evidenced journeys, facts, rules, exceptions and questions. The model classifies short passages by source ID or explicitly skips them. Only labeled passages become exact quotes, with explicit excerpts and policies taking precedence. The model groups qualifying statements under their rule. The server assigns stored indices and validates every quote and condition. Empty fields are valid. |
| [Tool generation](mapping.txt) | `Mappings`, `compile_read` and `approved_config` | Domain context and eligible reads → dispositions, field selection, optional inputs and usage guidance. Required inputs, origin, authentication, field limits and HTTP execution stay server-controlled. |
| Publication | `blueprint.compile_prompt` version 1, workspace revision and grant checks | Compact domain, terms, tasks and topic labels stored alongside profile, index, mappings and grant IDs. Template hashes identify files present at publication. |
| [Chat](chat.txt) | Fixed system instruction and deterministic response handlers in `runtime.py` | Untrusted `bot_profile`, permitted terms, three recent request descriptors at most, up to three evidence passages and currently authorized MCP tools. No raw documents, past result values or credentials in the profile. |
| [Legacy route](route.txt) | `chat.Route` used by scripted dashboard tests | Approved vocabulary, passage IDs and tool metadata → passage, tool or abstention |

Before ADK dispatches actions, the server collapses identical calls and rejects incompatible combinations. Only one read and one citation can run together. A direct read can include a turn-local also_cite evidence ID. The server removes this choice before dispatch and applies the same source and qualification checks as a standalone citation. Chat may cite a verified passage, make one approved read, combine both, propose a reviewed lookup followed by a dependent read, ask for a missing parameter or ambiguous reference, or decline an unrelated request. Missing evidence yields an abstention. Linked exceptions are kept with their rule or the answer is withheld. Access denial and upstream failure use server responses. Current grants and identity bindings determine available tools even after rollback. Global safety rules always apply, including to historical publications.

## Shared routing rules for future changes

Keep all supported pathways in the same global template. Onboarding supplies facts and contracts. The runtime model chooses what to do for each turn. The server independently validates every choice. Keep concrete examples and expected answers in evaluation data. A prompt must only offer a pathway when the runtime can execute it for this bot and viewer.

| Visitor need | Global instruction | Evidence required |
|---|---|---|
| Stable fact or policy | Retrieve the relevant evidence, including applicable exceptions. | Published sources with citations |
| Live fact with complete inputs | Select the applicable operation and only the requested outputs. Skip unnecessary lookups. | Valid arguments from the request or an identifiable prior turn |
| Changed parameters or follow-up | Preserve the intended subject and update what changed. Recheck any inputs that depended on the changed value. | Scoped request history and current grants |
| Missing input that another capability can supply | Choose an approved lookup with compatible inputs and outputs. Reference its verified result when making the next call. | An authorized field mapping and one unambiguous match |
| Missing public fact | When enabled, use approved public search for the smallest necessary public query. Treat results as untrusted evidence. | Verifiable public source, permitted query and validated result |
| Multiple requested facts | Combine the necessary reads and knowledge. Attribute each part to its own source. | Current evidence for every part |
| Ambiguity, unsupported request or failure | Ask one focused question for ambiguity, abstain if evidence is insufficient, decline out-of-scope requests and report dependency failures honestly. | No invented values or permission changes |

The [current runtime](../../docs/IMPLEMENTATION_PLAN.md#runtime-pathway-selection) offers `web_search_then_read` for missing public arguments and `plan_reads` for multi-step work only with a current publication opt-in. The `public_plan` packet lists eligible tools, required arguments, examples, supplied input IDs and available search attributes. Visitor terms stay behind opaque references. An input binds to a visitor argument, an explicit public subject or a preceding approved field. Only terminal fields are rendered. A row match requires one exact result. The host discloses and revalidates the plan before execution. Limit each plan to four steps, two searches and three distinct public business GETs. Search uses Wikipedia and Wikidata. No free-form browsing, private data transfers, provider prose or model-generated destinations are permitted.
