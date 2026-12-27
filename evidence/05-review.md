# Local security review · 27 December 2026

Reviewed checkpoint `4f573dd` against the approved isolation, revocation and read-only requirements. Scope covers the loopback dashboard, ADK, the private MCP gateway and synthetic upstreams. This is an engineering review with deterministic negative and concurrency tests. A hosted environment, third-party identity issuer and independent audit are outside the evidence.

## Finding resolved

The buffered writer used PostgreSQL transaction time for session expiry. A turn waiting for a publication lock could keep a timestamp from before the wait. The delivery check now uses database wall time after acquiring the lock and again after validating grants and bindings. A real PostgreSQL regression holds the publication row, waits for the writer to block, expires the viewer, then releases the lock. The writer returned 409 without the buffered text. Replacing only the approved field set under the same tool name also suppressed the old reply.

## Boundaries checked

| Boundary | Review and observed regression evidence |
| --- | --- |
| Dashboard and viewer identity | Host and mutation-origin checks, authenticated owner routes, session logout, cross-tenant failures, verified installation withdrawal and revoked viewer links in [workspace tests](../tests/test_workspace.py). Shared dashboard mode remains loopback-only. |
| Request construction and disclosure | [Gateway](../botmerge/mcp_runtime.py) resolves the scoped grant and registered origin, enforces GET and validates the argument schema before dispatch, then projects approved fields. [Foundation tests](../tests/test_foundation.py) cover conflicting DNS answers, origin-relative targets, tool identity, unsafe syntax and approval expansion. The model cannot grant itself an operation or a new field. |
| Customer and service credentials | [Bridge test](../tests/test_bridge.py) verifies two separate identities with upstream 200, 403, 403, 200. [Service OAuth test](../tests/test_service_oauth.py) exercises token acquisition, rejection, renewal and projected results. Authentication is injected server-side. OAuth exchange is separate from customer data reads. |
| Concurrency and revocation | [Release test](../tests/test_release_check.py) checks two ADK sessions sharing one context and manifest, no model call on admission, and 409 with zero citations on a revoked combined answer while an independent static answer remains available. Database admission counters, simultaneous sessions and rollback without regranting withdrawn authority are covered by workspace tests. |
| Search and chained tools | [Public plans](../tests/test_public_plans.py) and [lookup tests](../tests/test_pathways.py) exercise invalid source bindings, private references, single-use confirmation, ambiguity, stale permission and withdrawal before dispatch or release. Service and delegated reads cannot participate in public chains. |
| New provider retry | [Provider boundary tests](../tests/test_provider_recovery.py) cover repeat failure, blocked budget, Retry-After, response already delivered, 400, 401, 403 and 429. The [clinic test](../tests/test_clinic.py) records two charges against the attempt ledger per recovered stage with a single downstream read. Error bodies stay out of receipts. Two competing reservations for the final slot admitted only one. |
| New extraction | [Profile tests](../tests/test_blueprint.py) check source IDs, no promotion of API summaries, bounded capacity, invalid labels, invented quotes or conditions and invalid qualification links. Only server-selected text enters the indexed facts. A label alone cannot authorize a read. |

## Limitations

The request limiter and model budget are shared by processes on the same database. Multiple independent installations have separate counters. A host must supply verified customer identity for personal data. The current demonstration uses synthetic data and a billing-disabled project. The tests cover the local handoff and known failure cases and give no uptime guarantee. Raw evidence and environment settings remain Git-ignored.
