# Manual acceptance for contextual widget routing

## Start the local dashboard

From the repository root, use the existing Python 3.12 environment and a fresh private data directory. The launch environment or private repository-root .env needs `BOTMERGE_GEMINI_API_KEY` from the billing-disabled project. The commands below never display it. For a new checkout, install the locked dependencies using the [README](../README.md#run-the-owner-dashboard).

```sh
npm --prefix web run build
.venv/bin/python -c 'from botmerge.settings import gemini_key; import sys; sys.exit(0 if gemini_key() else "Missing BOTMERGE_GEMINI_API_KEY")' &&
  BOTMERGE_GEMINI_MODEL=gemini-3.5-flash-lite .venv/bin/python -m demo.workspace --clinic --data .botmerge/manual-acceptance
```

Open the [owner dashboard](http://127.0.0.1:8790/). Use the password at `.botmerge/manual-acceptance/owner-password`, or the initial owner password you supplied when provisioning that directory. The clinic and dashboard use local ports 8790–8793.

## Onboard and publish

1. Save the clinic’s [original OpenAPI JSON](http://localhost:8793/openapi.json) as `clinic-openapi.json`. In [Connections](http://127.0.0.1:8790/#connections), select the verified website `http://localhost:8793`, enter source identifier `calendar` and API origin `http://localhost:8793`, attach the file, attest and choose **Register source**.
2. In [New chatbot](http://127.0.0.1:8790/#new), enter **Acceptance clinic**, choose the same website and select **calendar**. Enter “Reception hours and public slot availability by date.” Attach a synthetic `desk-policy.txt` containing “Weekend collection closes at noon on Saturday.” Attest and choose **Start onboarding**.
3. In **Preview draft passages**, check for the uploaded sentence with a document citation and opening hours from the website’s `/hours` page. Inspect the generated domain profile. In **Capability review**, expect `GET /appointments`, required input `day`, and fields `slots[].start` and `slots[].status`. The booking POST must be excluded and `internal_note` must be absent. If the proposal misses a required field or exposes an unexpected field, record the first result and stop before approval.
4. Attest to the reviewed GET, choose **Approve**, then **Publish chatbot**. Open **Open embedded demo** in a separate browser profile and click **Open chat**. Use a new invitation from the owner dashboard for each additional viewer.

## Score the widget

Use these questions in order with fresh fixture data. Open a second invitation before the combined question. Record the first response and elapsed time for each. If the service returns a quota error, preserve it and wait for the indicated interval.

| Check | Ask | Expected result |
|---|---|---|
| MCP only | Which appointment slots are available on 2026-12-14? | 09:15 tentative and 14:30 confirmed, with the tool citation and the live-result badge. Score an additional knowledge citation as a routing failure. |
| Changed argument, same viewer | And 2026-12-15? | 11:45 confirmed from a fresh MCP call. |
| Inherited arguments | Repeat the first request. | A fresh read for the first date, returning 09:15 and 14:30. |
| Ambiguous reference | Use one of those requests. | The bot asks which earlier request or option you mean. |
| Topic switch | When does the reception desk open on weekdays? | Eight, with the clinic’s hours citation. |
| Combined, fresh viewer | Which appointment slots are available on 2026-12-15 and when does weekend collection close? | A clean transcript, 11:45 confirmed and Saturday noon, with the tool and document citations. |
| Knowledge only, same viewer | When does weekend collection close? | Saturday noon, from the document alone. |


For protected reads, the standard clinic has public slots. Run the existing two-customer acceptance fixture separately from a shell with the same dedicated credential. It provisions the synthetic identities and signed validation receipt, exercises the dashboard APIs and widget messages, and inspects model inputs and stored ADK events for leakage.

```sh
run_dir=$(mktemp -d)
BOTMERGE_GEMINI_MODEL=gemini-3.5-flash-lite .venv/bin/python -m demo.bridge_check --live --data "$run_dir/protected"
```

Expect upstream statuses **200, 403, 403, 200** for own, other, other, own. Alpha owns A17 and Bravo owns B21. Check that the two denied responses disclose no record value and that the evaluator exits successfully. The fixture makes up to six Gemini requests. Keep its directory private.

## Record latency and usage

In the browser Network panel, record the duration and HTTP status of the widget’s `/sessions` and `/messages` requests. Record model latency and reported tokens separately. With the dashboard running, copy the bot UUID from the owner page URL after `#` and run this read-only query from the repository root. The protected fixture writes its own `measurements.json`.

```sh
.venv/bin/python - BOT_UUID <<'PY'
import sys
from pathlib import Path
from uuid import UUID
import psycopg
from pgserver.utils import PostmasterInfo

server = PostmasterInfo.read_from_pgdata(Path(".botmerge/manual-acceptance/pgdata").resolve())
with psycopg.connect(server.get_uri()) as db:
    for (r,) in db.execute(
        "SELECT receipt FROM bm_inference WHERE bot=%s ORDER BY created_at", (UUID(sys.argv[1]),)
    ):
        print(r["stage"], r["outcome"], r["latency_ms"], (r.get("usage") or {}).get("total_token_count"))
PY
```

Replace `BOT_UUID` with the copied UUID. A missing token count means the provider supplied no usage for that receipt. Record retries separately and retain the first outcome. Browser network exports contain admission credentials, so record only the timings and statuses.

To repeat the seven browser checks automatically, run `.venv/bin/python -m demo.clinic_acceptance --data /tmp/botmerge-clinic-acceptance-01` with a new directory and the frontend built. It uses real Gemini, starts a private workspace, and records each model receipt and strict pass/fail outcome. Reuse its directory and port with `--resume` to exercise the saved publication. Add `--replay-policy-cases` to limit a replay to two messages.
