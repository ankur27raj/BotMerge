# Deploy BotMerge on Render

Use this setup for a controlled demo with synthetic data. The [Blueprint](../render.yaml) runs one Free Python web service with the dashboard, widget, background onboarding and a private MCP gateway. Bring an empty PostgreSQL database and a billing-disabled Gemini key. The service starts with a new workspace. Your local bots, owner password, fixtures and `.env` stay on your machine.

## First deployment

1. Make the reviewed commit available on a Git branch that Render can read. A private repository works. Check that the branch contains `render.yaml` and `deploy/render.py`. Never upload `.env`, `.botmerge/`, database exports or raw evidence.
2. Create a dedicated [Neon Free](https://neon.com/pricing) project near your Render region, or use a compatible existing PostgreSQL service. Under **Connect**, turn **Connection pooling** off and copy the complete direct connection string. Keep the password URL-encoded. BotMerge uses session-level advisory locks, which [transaction pooling cannot preserve](https://neon.com/docs/connect/connection-pooling). The database role needs permission to create and update tables and indexes in its own schema.
3. In the [Render dashboard](https://dashboard.render.com/), select **New → Blueprint**, connect the repository, choose the reviewed branch, and keep the root `render.yaml`. Review the [Blueprint setup steps](https://render.com/docs/infrastructure-as-code). Expect **one Free web service** and no additional resources. Leave automatic sync off if you want to review Blueprint changes before applying them.
4. Supply the two private values below in Render. Confirm the plan before applying the Blueprint. Wait for **Live** and open the service's HTTPS URL.
5. In the service's **Environment** settings, privately retrieve the generated `BOTMERGE_OWNER_PASSWORD`. Sign in at the root URL and select **Change password**. Save the new password in a password manager. The initial value only creates a missing owner. Redeploying or editing this variable cannot reset an existing password.

| Prompt | Value |
| --- | --- |
| `DATABASE_URL` | Direct `postgresql://` URI with user, password, host and database. Neon’s `sslmode=require&channel_binding=require` is supported. The launcher enforces certificate and hostname verification. |
| `BOTMERGE_GEMINI_API_KEY` | Key for the dedicated billing-disabled project. Rotate through Render’s environment settings and redeploy. |

Render also generates `BOTMERGE_INVITE_KEY`. Preserve it across restarts. Changing it invalidates outstanding signed invitations. Keep all secrets on the server and out of build logs and frontend variables. [Blueprint environment settings](https://render.com/docs/blueprint-spec)

## Verify before sharing access

- Open `/healthz` on the service URL. Expect HTTP 200 with an empty body. In a signed-out window, `/v1/me` should return 401 and `/mcp` should return 404. The first visitor cannot claim the workspace.
- Sign in and choose **New bot**. For a public API smoke test use the [URL-only examples and exact questions](../submission/README.md#try-the-live-dashboard). Skip the local setup instructions. Review the proposed GET and output fields, approve only the permitted reads, then publish the bot and open **Preview chat**. Check a follow-up and a question outside the bot's scope.
- Restart the service once. Confirm the changed password still works and the same bot and publication are visible. Repeat after an idle period. Watch the Render logs, memory and provider quotas. An interrupted onboarding job resumes from its stored stage. A job marked failed needs an owner retry.
- For external testing, use a separate authorized HTTPS site. Enter its exact origin under **Widget website**, choose **Prepare installation**, put the generated snippet in the site's home page HTML, then choose **Verify installation** and **Create visitor link**. Use a fresh browser to check a single-use link. A bare widget URL does not grant anonymous chat. Check that disconnecting the site blocks further messages.

## Operation and limits

- The [native runtime](https://render.com/docs/native-runtimes) builds locked Python dependencies with uv and compiles the frontend with npm. The [launcher](../deploy/render.py) uses Render’s [external URL](https://render.com/docs/environment-variables) for host, origin and secure cookie checks. Only the public HTTP listener binds to `0.0.0.0:$PORT`. Leave the instance count at one and use the supplied start command. The gateway, temporary credentials and active tool sessions stay in process.
- Use the default HTTPS URL first. For a [custom domain](https://render.com/docs/custom-domains), verify DNS and TLS, then set `BOTMERGE_PUBLIC_URL` to its exact lowercase HTTPS origin without a path or port. Use one canonical host for the UI and [health checks](https://render.com/docs/health-checks). Regenerate and verify installed snippets after a domain change. A wrong host or POST origin returns 403.
- [Render Free](https://render.com/docs/free) sleeps after 15 idle minutes and has ephemeral local storage. Wake-up can delay a request. Free Render Postgres expires after 30 days, so the Blueprint leaves database selection to you. While awake, the worker polls PostgreSQL every three idle seconds. Monitor both providers’ usage. Disable paid upgrades and avoid keep-alive services.
- On Free, use environment-managed Gemini and public API reads. File-backed Gemini overrides and dashboard OAuth client-secret storage need a durable private directory. If you already have a [persistent disk](https://render.com/docs/disks), optionally set `BOTMERGE_PRIVATE_DIR` to its existing absolute mount point. The Blueprint provisions no disk. Never point this setting at temporary storage. Delegated reads still require a separately trusted identity bridge and `BOTMERGE_VALIDATOR_PUBLIC_KEY`.
- Code auto-deploy is off. Review changes and back up the database before a manual deploy. A service rollback restores application code only. Revert incompatible database changes using a tested backup. Preserve the signing key and any private mount. If startup fails, check the direct database URL, TLS trust, schema privileges, secret values and frontend build. Repeated 503s on the health endpoint indicate a worker, database or private gateway problem. Health checks never spend model quota.
- Before sharing with judges, confirm host availability, HTTPS egress to intended sources and Gemini, and invite expiry. Keep prompts synthetic. The local rehearsal cannot establish Render resource limits, remote connectivity or uptime.
