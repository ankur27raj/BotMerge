# Neon PostgreSQL verification · 28 December 2026

The requested production branch was already provisioned. The CLI plan and deploy both reported that the branch matched the policy, with only Postgres in use. Deployment refreshed five variables in the ignored owner-only environment file. The application uses the direct connection with psycopg and ADK’s SQLAlchemy session store. No Render deployment, data import, live Gemini requests or token usage.

## Observed output

The root build returned zero. npm warned about install scripts for esbuild and fsevents. The Vite production build completed.

~~~text
$ npm run build
Checked 93 packages in 11ms
added 22 packages in 699ms
✓ 37 modules transformed.
✓ built in 283ms
~~~

Started the real local HTTP service with `npm start` against the linked Neon database. The initial check found zero public tables. The application initialized the existing BotMerge schema. A test client signed in with the initial local owner file and held the session cookie in memory across a full server restart. The following are selected redacted lines from the checks.

~~~text
GET /healthz 200
GET / 200
GET /embed.js 200
GET /mcp 404
GET /v1/me 401
POST /v1/login 200
GET /v1/me 200
GET /v1/bots 200
TLS True BotMerge tables 14
Owner cookie after restart: PASS
POST /v1/logout 200
GET /v1/me 401
ADK session persisted across clients and removed: PASS
~~~

A separate ASGI test used a uniquely named disposable schema on that same Neon branch, synthetic document and owner, scripted profile generation and the real worker, publication and widget endpoints. The second application instance found the published bot, rejected the signed-out visitor with 403 and admitted the owner with 200.

~~~text
Isolated schema confirmed
POST /v1/bots 201
Onboarding stage queued
Onboarding stage understanding
Onboarding stage review
POST publish 200
Restart, widget, unauthenticated denial and owner admission: PASS
Isolated test schema removed
~~~

## Failures and checks

- Global npm installation hit EACCES under /usr/local. The requested npx fallback completed without a pending sign-in. The CLI installed its user-level integrations and minted an account API key. No key values were recorded here.
- The default local libpq certificate store failed verification. The locked certifi root bundle passed with verify-full. An initial probe used an unavailable connection-info property. PostgreSQL's server-side SSL view reported false behind the endpoint. Verified the application-to-endpoint TLS connection using libpq’s client-side SSL flag.
- The first interactive stop produced a cancellation traceback during worker shutdown. The service restarted and passed the session check. The final server was stopped deliberately with SIGTERM to avoid idle polling. npm reported exit 1 after that signal.
- Two initial settings tests compared pytest's own changing environment marker. Restricted the comparison to application settings. Final browser-enabled regression suite passed 162/162 in 90.30 seconds. Ruff, formatting, mypy, Blueprint validation and the 57-file freeze verifier passed. No configured secret matched the frontend build or reviewed application changes.

See [Neon setup](../docs/NEON.md) for startup and [Render setup](../docs/RENDER.md) for the separate hosting step.
