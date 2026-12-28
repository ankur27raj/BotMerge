# BotMerge with Neon PostgreSQL

[neon.ts](../neon.ts) declares the database project policy. PostgreSQL is the only Neon service in use. The React app talks to FastAPI. Only the Python backend accesses the database. BotMerge keeps its own owner and visitor authentication, private MCP server and Gemini configuration.

## Set up a checkout

The configured checkout already has a private `.neon` link and `.env`. Skip initialization there. For a new checkout, use the intended organization, project and branch below. Review the plan before deploying changes to any shared database.

~~~sh
npm ci
umask 077
npx neon@latest init -y --org-id <organization-id> --project-id <project-id> --branch production --services postgres
npx neon@latest config plan
npx neon@latest deploy
~~~

Replace the placeholders before running the commands. Authenticate in the browser if prompted. Keep the CLI link, private settings and any account credentials outside Git. On an already linked checkout, `npx neon@latest env pull` refreshes the database credentials. The CLI writes to the existing `.env` or creates `.env.local`. Restrict that file to its owner with `chmod 600`. Add `BOTMERGE_GEMINI_API_KEY` for the billing-disabled project to the same file or set it in the launch environment. Do not use shell sourcing or frontend environment variables for secrets.

## Build and start

~~~sh
npm run build
npm start
~~~

1. Open [the local Neon dashboard](http://127.0.0.1:8790/). This binds only to loopback. Set `PORT` in the process environment if another local service uses that port.
2. Choose **Sign up** for your own workspace. For the deployment's existing account, select **Original owner sign-in**. A new database gets an owner on the first successful start. Unless you supplied `BOTMERGE_OWNER_PASSWORD`, use **Use an existing local password file** and select `.botmerge/neon/owner-password`. Change the password and keep the new one in a password manager. The file only holds the local bootstrap password. A new file or environment value cannot reset an existing account.
3. Confirm `/healthz` returns 200, then sign in and create a bot with synthetic material. Review its sources, approve the intended reads and publish. Restart with the same settings to check persistence. Stop the server when finished. While running, the background worker polls the database and can keep compute active.
4. When switching to [Render](RENDER.md), stop the local server and supply the same direct connection URL through Render’s private settings. A Render-generated initial password will have no effect on the existing account. Reissue external invitations on the new origin.

## How storage works

- The server uses psycopg 3 and ADK’s SQLAlchemy session store. Both connect over TLS with certificate and hostname verification. The launcher uses the locked certifi bundle by default and respects an explicitly supplied `PGSSLROOTCERT`.
- The CLI supplies both URLs. Use `DATABASE_URL_UNPOOLED` for this app. BotMerge needs session-scoped PostgreSQL advisory locks while a worker processes a job outside a transaction. [Neon transaction pooling](https://neon.com/docs/connect/connection-pooling) cannot retain those locks. An explicitly configured direct `DATABASE_URL` remains supported for existing deployments. Process settings take priority over local files. A pooled URL alone is rejected.
- The app initializes the BotMerge schema using the existing registry and [workspace SQL](../botmerge/workspace.sql). Bot records, knowledge, grants, publications and sessions live in the selected database. No data is copied from local pgserver. No local demo fixtures are added.
- `.botmerge/neon/` holds local bootstrap and invitation secrets. Keep this directory private. The hosted-style launcher uses the environment Gemini key. File-backed credential overrides need a private persistent directory as described in the Render guide.
- `uv run --frozen python -m demo.workspace` continues to use the old local database. Pick one startup command at a time.
