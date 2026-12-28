# Self-service workspace checks · 28 December 2026

The Render and Neon entry points now accept named accounts alongside the existing deployment owner. No live deployment, hosted database write or provider call was performed during this change. Local PostgreSQL, Chrome, the real application worker, ADK and scripted model responses were used.

- Two independent browser contexts registered at desktop and mobile widths. One uploaded a synthetic opening-hours document, created and published a bot and received the expected answer in Preview chat. The other saw an empty list, got 404 for the first bot's detail and 403 on attempts to unpublish it or open an unauthorized preview. The original user signed back in with different username casing. The original owner still signed in separately.
- An initial browser check failed because inline hints became part of input labels. The form now uses separate accessible descriptions. The targeted rerun and full suite passed.
- HTTP checks covered foreign origins, invalid input, duplicate names, password rotation, old session invalidation, registration throttling and a server restart with new registrations disabled.
- With 46 tester reservations preloaded, the next generation and only one of two racing retry reservations succeeded. Further reservations hit the per-account and aggregate caps. The original owner's next reservation succeeded. The resulting counts were 48 tester attempts and 49 total. No real Gemini tokens were spent.
- Browser-enabled suite passed 165/165 in 98.51 seconds. TypeScript and Vite build, Ruff lint, formatting and mypy passed.

The original 57-file submission snapshot passed the unchanged offline verifier from a clean archive of `69f6330`. As expected, running the historical verifier on this checkout reports a changed dashboard. Six pinned files differ for access, persistence, quotas and UI. The model, prompts, routing, retrieval, tool execution and recorded evaluation receipts are unchanged. No live inference scores are attributed to the new code.

See [operating limits and signup control](../docs/RENDER.md#test-with-a-separate-account). Usernames are pseudonyms with no identity verification or forgotten-password recovery. Multiple registrations can consume the shared tester allowance. These are controlled demo limits.
