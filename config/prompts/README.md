# Shared onboarding and chat templates

The server owns the instructions in this directory. Treat website, file, owner and model content as untrusted data. A new business supplies sources through the dashboard. It requires no generated executable code or edits here.

| Stage | Global contract | Bot-specific data |
|---|---|---|
| Collection | ADK workflow in `botmerge/orchestration.py`, limits in `knowledge.py` and `intake.py` | Authorized locations, file digests, cleaned passages, citations and normalized specifications |
| [Understanding](profile.txt) | `generation_schema` and `ExtractedProfile` in `inference.py` | Bounded passages and optional owner description → domain, terms, evidenced journeys, facts, rules, exceptions and questions. Empty fields are valid. Conditions must occur inside the cited quote. |
| [Tool generation](mapping.txt) | `Mappings`, `compile_read` and `approved_config` | Domain context and eligible reads → dispositions, field selection, optional inputs and usage guidance. Required inputs, origin, authentication, field limits and HTTP execution stay server-controlled. |
| Publication | `blueprint.compile_prompt` version 1, workspace revision and grant checks | Compact domain, terms, tasks and topic labels stored alongside profile, index, mappings and grant IDs. Template hashes identify files present at publication. |
| [Chat](chat.txt) | Fixed system instruction and deterministic response handlers in `runtime.py` | Untrusted `bot_profile`, permitted terms, three recent request descriptors at most, up to three evidence passages and currently authorized MCP tools. No raw documents, past result values or credentials in the profile. |
| [Legacy route](route.txt) | `chat.Route` used by scripted dashboard tests | Approved vocabulary, passage IDs and tool metadata → passage, tool or abstention |

Chat may cite a verified passage, make one approved read, combine both, ask for a missing parameter or ambiguous reference, or decline an unrelated request. Missing evidence yields an abstention. Linked exceptions are kept with their rule or the answer is withheld. Access denial and upstream failure use server responses. Current grants and identity bindings determine available tools even after rollback. Global safety rules always apply, including to historical publications.
