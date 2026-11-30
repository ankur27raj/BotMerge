# BotMerge repository instructions

Use PROJECT_SPEC.md for product scope and docs/IMPLEMENTATION_PLAN.md for the approved delivery plan. Read docs/STATUS.md before starting a milestone. Build is authorized. Obtain separate authorization for publication or deployment.

Keep fixture-specific terms, scripts and expected answers outside botmerge/. Keep education held out until core, prompts and retrieval settings are frozen. New features must include a working path and relevant tests. Run the commands in README.md and update status with observed results.

Check tenant and bot context, current grant, operation semantics and approved fields in deterministic code. Keep credentials, arbitrary destinations and permission decisions out of model arguments. Allow only approved read-only GETs. Route live API calls through the MCP gateway. Preserve grant and field provenance through release. Use synthetic inputs and the billing-disabled project only.

Write a brief redacted evidence entry for meaningful milestones and failures. Keep raw evidence private. Record Codex model or reasoning settings only when observable. Record application model, usage, evaluation dataset and scores separately. Treat the official cutoff, access rules and mandatory submission artifacts as unconfirmed until official submission instructions are supplied.
