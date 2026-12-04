# BotMerge

BotMerge discovers customer-facing business capabilities from a website and authorized API documentation. This first executable Build checkpoint runs a synthetic e-commerce website, independent catalog and inventory API origins, a PostgreSQL tool registry, and an authenticated MCP server on loopback.

## Run the demonstration

Use Python 3.12 and uv. The development dependency pgserver supplies PostgreSQL binaries for the temporary demo and tests. Run these commands as an ordinary local user. A tested setup is macOS on Apple Silicon. The package environment occupied approximately 201 MB on that machine.

~~~sh
uv sync --frozen --python 3.12
uv run --frozen python -m demo.run
~~~

Review the proposed reads and allowed fields at the prompts. Confirm the internal-only ambiguous operation or leave it open. For a repeatable run with a labeled simulated owner, use the following command.

~~~sh
uv run --frozen python -m demo.run --simulate-owner
~~~

The JSON report includes a cited excerpt, an abstention, operation dispositions, the negotiated MCP revision, two successive tool lists, a live warehouse count before and after a synthetic database update, and a denied invocation after revocation. The demo provisions temporary identities, database files and sockets and cleans them up on exit. Management actions are local CLI actions. The Basic excerpt retriever and default discovery baseline use lexical matching.

## Optional live configuration evaluation

Supply BOTMERGE_GEMINI_API_KEY through the process environment from the dedicated billing-disabled project. Keep it outside the repository and chat. BOTMERGE_GEMINI_MODEL can select one of the approved evaluation models. The default candidate is gemini-3.5-flash-lite. The program does not change billing or try an alternate provider.

~~~sh
uv run --frozen python -m demo.probe
uv run --frozen python -m demo.run --gemini
~~~

The probe requests model metadata, one synthetic structured generation and one embedding. The live demo separately permits at most three generation attempts for one evidenced domain profile and two mapping steps. A missing setting, access failure or invalid model output stops live evaluation. The demo records per-attempt latency and provider-reported token usage. Live mapping proposes relevant operations, exposed fields and owner questions. Deterministic exclusions and the fixture owner's independent publication policy remain in force. See the [measured live checkpoint](evidence/03-build.md#live-gemini-checkpoint-on-4-december-2026). The CLI review restricts published fields to the synthetic fixture owner's exposure contract. Runtime questions and tool choices in this checkpoint are scripted.

## Verification

~~~sh
uv run --frozen pytest -q
uv run --frozen ruff check botmerge demo fixtures tests
uv run --frozen ruff format --check botmerge demo fixtures tests
uv run --frozen mypy --ignore-missing-imports --check-untyped-defs botmerge fixtures demo
~~~

Integration tests require local TCP, Unix sockets and PostgreSQL startup. Ordinary tests make zero external inference requests. Test databases use temporary directories. The locked package artifacts originate from PyPI.

See [project status](docs/STATUS.md) for verified scope and outstanding gates, [the release plan](docs/IMPLEMENTATION_PLAN.md) for the three-business roadmap, and [Build evidence](evidence/03-build.md) for observed failures and results.
