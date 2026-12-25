# Manual acceptance for onboarding, facts and widget citations

## Start the local dashboard

From the repository root, use the existing Python 3.12 environment and a fresh private data directory. Use a billing-disabled Gemini project. You can enter the key in the dashboard or inherit it from the launch environment or private repository-root `.env`. For a new checkout, install the locked dependencies using the [README](../README.md#run-the-owner-dashboard).

```sh
npm --prefix web run build
BOTMERGE_GEMINI_MODEL=gemini-3.5-flash-lite .venv/bin/python -m demo.workspace --clinic --data .botmerge/manual-acceptance
```

Open the [owner dashboard](http://127.0.0.1:8790/). Keep the service private. It uses local ports 8790–8793 with the clinic enabled.

## Test owner access, sources and an external website

1. On first run, create the workspace with a password of at least 12 characters. For a returning owner, sign in. If the previous launcher generated the password, expand **Use an existing local password file** and select `.botmerge/manual-acceptance/owner-password` under this repository. On macOS use Cmd+Shift+G in the file picker to find the hidden folder. **Change password** ends other owner sessions. Once changed, use your new password.
2. Open **Gemini settings**. If the inherited key is current, close the form. Otherwise save a dedicated billing-disabled key here. Use synthetic inputs only. A saved key applies to this workspace until removed. For a failed model request use **Retry onboarding** in the bot dialog.
3. Complete one public example below. For a second source on the same bot, open **Connected sources** → **Add API source**, choose a unique lowercase identifier and supply the other example’s OpenAPI URL. Include the endpoint when specified. Confirm permission, then **Import source**. Check origin, arguments and fields, approve only suitable reads and **Publish changes**. Use **Preview chat** to test. Up to eight sources can be connected.
4. For a service with a documented OAuth 2.0 client credentials flow, choose **Connect OAuth service**. Check the issuer URL, resource, scope and operations. Supply a restricted synthetic service identity, confirm and **Save credentials**. Reapprove the fields and publish. Test an authorized read. Saving alone does not test the credentials. Personal account data requires the [validated identity bridge](../README.md#synthetic-delegated-reads).
5. For an independent site you control, enter the exact homepage origin in **Widget website**. Select **Prepare installation**. Verification should fail until you paste the snippet into the site's homepage HTML before the closing body tag and save it. Choose **Verify installation**. The homepage must allow the crawler and serve the script tag without JavaScript rendering. Verification lasts 30 days.
6. Select **Create visitor link** and open it in a new private browser window. Choose **Open chat**. A visitor can use approved tools without an owner cookie. Reusing the link should fail. Each link is valid for ten minutes and opens a single 20-minute session. **Disconnect website** should stop an already open chat. Keep visitor links private.
7. **Update** → **Replace source** rereads the selected contract or accepts a new file. **Disconnect** removes that API. Both withdraw its grants immediately and delete associated dashboard credentials. Confirm unrelated tools still work. Reconnect credentials if needed and review the new version before publishing. Operator-protected sources can be detached but their policy remains operator-managed.

The local loader points at this computer. Public hosting requires separate deployment and a reachable HTTPS service. For a reproducible cross-origin check without publishing anything, build the frontend and run `BOTMERGE_TEST_BROWSER=1 .venv/bin/pytest -q tests/test_installation.py` with Chrome installed. It provisions an isolated site editor and two synthetic APIs on ports 18963–18967. Gemini is scripted by default. Adding `BOTMERGE_TEST_INSTALL_LIVE=1` uses real quota and requires the billing-disabled launcher or private repository key.

## Test shared search

Open [New bot](http://127.0.0.1:8790/#new). Use one column per bot. Leave **Custom lookup API**, website and uploads blank. Use public test inputs only.

| Input | Weather | Currency |
|---|---|---|
| API endpoint | `https://api.open-meteo.com/v1/forecast` | Leave empty |
| API documentation URL | `https://raw.githubusercontent.com/open-meteo/open-meteo/main/openapi/forecast.yml` | `https://api.frankfurter.dev/v2/openapi.json` |

1. Choose **Create bot** and open it on Home. For an existing forecast-only bot use **Refresh knowledge** and review the new draft. For this test use a bot without a custom lookup.
2. Review the proposed GETs and fields. For weather approve the forecast with temperature and relative humidity. For currency use **Review next batch** if necessary and approve `/v2/rate/{base}/{quote}` with rate and `/v2/currency/{code}` with name. Reject the other candidates for this test.
3. Under **Resolve missing inputs**, check **Allow web search and chaining** after verifying the listed public destinations. Choose **Publish chatbot** or **Publish changes** locally and open **Preview chat**.
4. Ask the questions below in order. When prompted, inspect the terms and transfers before clicking **Allow this public lookup**. Until you confirm, no search or dependent read should occur. A changed name requires fresh confirmation. A complete direct request should skip search.
5. For a negative check, ask for an unknown invented subject. Expect clarification if the result is missing or ambiguous. If a plan is invalid, try supplying the exact arguments. Never approve unfamiliar terms. Allow a minute between groups of questions if rate limited.

| Question | Expected behavior |
|---|---|
| What is the temperature in Delhi, India? | Check the qualifier locally, obtain coordinates, then show one temperature from the forecast. |
| What about Bengaluru? | Resolve the new subject and fetch the same measurement again. |
| What is the humidity at latitude 28.61 and longitude 77.20? | Direct read with humidity only. |
| What is the exchange rate from Euro to Japanese yen? | Resolve both names independently, then fetch the EUR/JPY rate. |
| What is the exchange rate from Japanese yen to USD? | Resolve the first input only and preserve USD. |
| What is the exchange rate from USD to EUR? | Fetch the rate directly. |

Search coverage is limited to exact English Wikipedia matches with verified Wikidata attributes. Responses can vary with source availability and model planning. Search results cannot supply the final answer. No lookup credentials are required.

## Test runtime pathways

Use [New bot](http://127.0.0.1:8790/#new) with a fresh bot. Leave the website and uploads empty. The manual workspace is separate from the isolated test bots. Existing publications have no lookup permission.

| Input | Weather and public lookup | Currency |
|---|---|---|
| API endpoint | `https://api.open-meteo.com/v1/forecast` | Leave empty |
| API documentation URL | `https://raw.githubusercontent.com/open-meteo/open-meteo/main/openapi/forecast.yml` | `https://api.frankfurter.dev/v2/openapi.json` |
| Custom lookup API → Lookup endpoint | `https://geocoding-api.open-meteo.com/v1/search` | Leave empty |
| Lookup documentation URL | `https://raw.githubusercontent.com/open-meteo/geocoding-api/main/openapi/geocoding.yml` | Leave empty |

1. Choose **Create bot** and open the bot on Home. If a provider or validation failure interrupts discovery, **Retry onboarding** resumes the failed stage.
2. For weather, review the forecast and search GETs. Check that the search includes name, country, latitude and longitude. Approve both if appropriate. Under **Optional public lookup**, verify the two coordinate transfers and their units, then enable the checkbox. Publish locally and open **Preview chat**.
3. Ask “What is the temperature in Delhi?” and confirm the public search only if the displayed term is appropriate. Multiple exact matches should prompt clarification. Ask “What is the temperature in Delhi, India?” and confirm. Only the name goes to search. Expect one temperature and both API sources. Try “What about Bengaluru?” to test a changed subject. “What is the humidity at latitude 28.61 and longitude 77.20?” should skip search entirely.
4. For currency, choose **Review next batch** until the rate pair and single currency reads are available. Review and approve the GETs for `/v2/rate/{base}/{quote}` and `/v2/currency/{code}`. Reject other candidates for this check. Publish locally and open **Preview chat**.
5. Ask “What is the exchange rate from EUR to USD?”, “What about USD to EUR?” and “What is the currency name for USD?” Expect two separately fetched rates and the currency name. “Write a poem about giraffes” should be declined without a live read. Values change over time.

## Try the two-page dashboard

On [Your bots](http://127.0.0.1:8790/#list), select [New bot](http://127.0.0.1:8790/#new). Submit the empty form, then try an invalid link. Both should show an error. Enter a main website address such as `www.example.com` to use HTTPS automatically. Bot names are optional. Each supplied source must pass the form checks.

Choose **Create bot** for each of these independent checks. Reload Home and open the saved bot to review progress. Use synthetic inputs only.

| Supply only | Expected review |
|---|---|
| A TXT file containing “Weekend collection closes at noon on Saturday.” | A source passage with the filename. Publish locally and open **Preview chat** to ask when collection closes. |
| API documentation URL `http://localhost:8791/` | The HTML text appears in preview. A notice asks for OpenAPI before enabling tools. |
| API endpoint `http://localhost:8793/appointments` | The worker reads `/openapi.json`. Check the day argument and the two slot fields, reject any unexpected operation. After local approval and publication, use **Preview chat** for the first two questions below. |
| API endpoint `http://localhost:8793/missing` | The worker reports the missing contract path. No tool becomes available. |
| The clinic OpenAPI JSON file alone | With no explicit server origin the bot requests an API origin. The contract cannot authorize a read. |

A failed model request can be retried from the bot dialog. For an incorrect API input, open **Connected sources** and use **Update** to supply a corrected contract.

## Onboard and publish the built-in clinic

1. Save the clinic’s [original OpenAPI JSON](http://localhost:8793/openapi.json) as `calendar.json`. Make a synthetic `desk-policy.txt` containing “Weekend collection closes at noon on Saturday.”
2. In [New bot](http://127.0.0.1:8790/#new), enter **Acceptance clinic** and use `http://localhost:8793` for both **Website** and **API endpoint**. Leave **API documentation URL** blank. Choose both files, click **Create bot**, then open the **Acceptance clinic** row on Home.
3. In **Preview draft passages**, check for the uploaded sentence with a document citation and opening hours from the website’s `/hours` page. Expand **Domain profile → Extracted facts**. Check each quote against its source. Expect Saturday noon for collection, the distinction between tentative and confirmed slots, and weekday opening at eight. Topic titles can vary. In **Capability review**, expect `GET /appointments`, required input `day`, and fields `slots[].start` and `slots[].status`. The booking POST must be excluded and `internal_note` must be absent. If the proposal misses a required field or exposes an unexpected field, record the first result and stop before approval.
4. Attest to the reviewed GET, choose **Approve**, then **Publish chatbot**. Open **Open embedded demo** in a separate browser profile and click **Open chat**. Use a new invitation from the owner dashboard for each additional viewer.

If you inspect an older publication that recorded zero facts, use **Refresh knowledge** with the existing documents to run extraction on a new draft. Review its facts and grants before publishing the revision.

## Score the widget

Use these questions in order with fresh fixture data. Open a second invitation before the combined question. Record the first response and elapsed time for each. If the service returns a quota error, preserve it and wait for the indicated interval.

| Check | Ask | Expected result |
|---|---|---|
| MCP only | Which appointment slots are available on 2026-12-14? | 09:15 tentative and 14:30 confirmed, with the live-result badge, tool name and **API source**. The provider and its URL are valid attribution. A separate, unsolicited website excerpt fails relevance. |
| Changed argument, same viewer | And 2026-12-15? | 11:45 confirmed from a fresh MCP call. |
| Inherited arguments | Repeat the first request. | A fresh read for the first date, returning 09:15 and 14:30. |
| Ambiguous reference | Use one of those requests. | The bot asks which earlier request or option you mean. |
| Topic switch | When does the reception desk open on weekdays? | Eight, with **Website source** linking to the clinic’s /hours page. |
| Combined, fresh viewer | Which appointment slots are available on 2026-12-15 and when does weekend collection close? | A clean transcript, 11:45 confirmed and Saturday noon, with **API source** beside the slot and the desk-policy.txt citation beside the policy. |
| Knowledge only, same viewer | When does weekend collection close? | Saturday noon, beside its desk-policy.txt citation, with no live-result badge. |

Score grounding and relevance separately. For grounding, verify that each cited passage or live result supports the text beside it. For relevance, verify that each answer part addresses a requested detail. Counting URLs alone cannot distinguish a provider credit from website knowledge.

## Check rules, exceptions and empty evidence

For a separate extraction-only check, run the following once in the same environment. It uses three live profile requests and writes synthetic fact quotes, coverage, timing and reported tokens.

```sh
run_dir=$(mktemp -d)
.venv/bin/python -m demo.fact_check --output "$run_dir/facts.json"
```

Expect three labeled facts from the clinic, three from the repair desk and zero from the greetings-only source. Inspect the repair deposit quote for both the ten-credit requirement and the warranty exception. The unsupported overnight-delivery aspiration should produce no fact.

## Verify protected reads

For protected reads, the standard clinic has public slots. Run the existing two-customer acceptance fixture separately from a shell with the same dedicated credential. It provisions the synthetic identities and signed validation receipt, exercises the dashboard APIs and widget messages, and inspects model inputs and stored ADK events for leakage.

```sh
run_dir=$(mktemp -d)
BOTMERGE_GEMINI_MODEL=gemini-3.5-flash-lite .venv/bin/python -m demo.bridge_check --live --data "$run_dir/protected"
```

Expect upstream statuses **200, 403, 403, 200** for own, other, other, own. Alpha owns A17 and Bravo owns B21. Check that the two denied responses disclose no record value and that the evaluator exits successfully. The fixture makes up to six Gemini requests. Keep its directory private.

## Record latency and usage

In the browser Network panel, record the duration and HTTP status of the widget’s `/sessions` and `/messages` requests. Record model latency and reported tokens separately. With the dashboard running, open the bot on Home and copy its UUID from the Network panel’s `/v1/bots/<UUID>` request and run this read-only query from the repository root. The protected fixture writes its own `measurements.json`.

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

## Check a public API without uploads

1. On [New bot](http://127.0.0.1:8790/#new) set **API endpoint** to `https://api.open-meteo.com/v1/forecast` and **API documentation URL** to `https://raw.githubusercontent.com/open-meteo/open-meteo/main/openapi/forecast.yml`. Leave everything else empty and choose **Create bot**.
2. On Home, open the bot. Review the proposed GET, origin, required latitude and longitude and selected response fields. Check that each selected measurement appears under **Fixed query parameters** for the matching group. Repeat with a fresh bot and the same links. For the tested contract, both reviews should show the same 22 scalar fields including elevation and 15 measurements under the fixed `current` parameter. Check the **Unit labels** section for documented measurement units. **Adjust fields** also lists the available series. Filtering the list leaves your selection intact. Changing a checkbox clears attestation and updates the query. Use **Restore defaults** before comparing fresh imports.
3. If the proposal is appropriate for your authorized local test, approve and publish the local revision. Open **Preview chat**. Existing publications get focused answers immediately. A new review is needed to add unit sources.
4. Ask these questions in order. Check for a live source on each answer and compare the selected details, since measurements vary.

| Question | Expected focus |
|---|---|
| What is the weather at latitude 28.61 and longitude 77.20? | A short overview with up to three measurements. |
| What is the elevation at latitude 52.52 and longitude 13.41? | Elevation alone. The observed value was 38. The schema supplies no unit label for this field. |
| What about latitude 39.74 and longitude -104.99? | Elevation alone for the changed coordinates. The observed value was 1597. |
| What is the current temperature there? | Temperature alone, with its unit if approved and available. |
| What is the wind speed and humidity there? | Only the two requested measurements. |
| Repeat the previous request. | A fresh read for the same two measurements. |

Use a fresh preview for additional cases. A city alone should prompt for coordinates. An unrelated request should be declined. A failed upstream read should give an unavailable message without any fabricated values.
