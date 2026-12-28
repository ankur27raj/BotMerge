# BotMerge | Judge guide

Open [the local presentation](index.html) from an extracted copy of this repository. The [captioned walkthrough](BotMerge.mp4), [two-page brief](../output/pdf/BotMerge.pdf) and [architecture diagram](architecture.svg) work offline. The video uses actual browser captures from 27 December 2026, edited into a silent 78-second sequence. The dashboard ran locally. No live service or key is embedded.

## What to look for

A business owner starts with URLs or documents. BotMerge extracts cited knowledge and generates tool definitions for supported read-only operations. The owner controls each operation and field before visitors can use it. The same engine handles website questions, current API results and requests that need both. It requires no provider-specific adapter in the product.

## Try the hosted app

If the host has shared a Render dashboard link, open it and choose **Sign up**. Pick a nickname and a unique password of at least 12 characters. Choose **Create account**, then **New bot**. Use one of the [public examples](#try-the-live-dashboard) below, skipping the local setup steps. You can review, publish and preview your bots without access to the host's account. Use synthetic data only. Each workspace can use up to 12 AI requests per day subject to shared availability.

## Fast verification without a model key

Run these commands at the repository root using Python 3.12 and uv. The first command needs the locked dependencies or a populated package cache. An ordinary local account is required for the PostgreSQL demos.

~~~sh
uv sync --frozen --python 3.12
uv run --frozen python -m demo.run --simulate-owner
uv run --frozen python -m demo.bridge_check
~~~

The historical release predates self-service accounts. The integrity checker rejects subsequent changes to the login and storage files by design. From a Git checkout with history, run it against the original submission snapshot in a temporary directory.

~~~sh
baseline=$(mktemp -d)
git archive 69f6330 | tar -x -C "$baseline"
python_bin="$PWD/.venv/bin/python"
(cd "$baseline" && "$python_bin" -m demo.verify_submission)
~~~

The verifier checks 57 frozen files, the locked development inputs, presentation links and recorded answers. It does not contact the providers or prove the authenticity of stored data. The scripted commerce demo changes a database value outside the chatbot and revokes access. The scripted two-user check should return upstream statuses 200, 403, 403 and 200.

For the browser checks, install Node 22.12 or later and Chrome. Set `BOTMERGE_CHROME_PATH` to the Chrome executable if needed.

~~~sh
npm --prefix web ci
npm --prefix web run build
BOTMERGE_TEST_BROWSER=1 uv run --frozen pytest -q
~~~

## Try the live dashboard

Use only synthetic questions and a billing-disabled Gemini project. Follow the [setup instructions](../README.md#run-the-owner-dashboard). Launch `uv run --frozen python -m demo.workspace`, open [New bot](http://127.0.0.1:8790/#new) and create a local owner password on first use. Set the provider key privately in **Gemini settings**. Do not share the local workspace, secrets or invitation links.

Use one row per new bot. Leave all other inputs empty. For a permitted local evaluation, review the origin, GET method, field selection and terms before approving. Reject other proposed operations, publish the local revision, then choose **Preview chat**. Leave search and chaining off.

| Service | API endpoint | API documentation URL | Owner selection |
| --- | --- | --- | --- |
| Open-Meteo | `https://api.open-meteo.com/v1/forecast` | `https://raw.githubusercontent.com/open-meteo/open-meteo/main/openapi/forecast.yml` | Forecast GET with `current.temperature_2m`, `current.relative_humidity_2m` and `elevation` |
| Frankfurter | Leave empty | `https://api.frankfurter.dev/v2/openapi.json` | Review the next batch if prompted. Select `rate` for the currency pair and `name` for the currency code. |
| Nager community | `https://nagerholidays.com` | `https://nagerholidays.com/openapi/community-v4.json` | Country by code GET with `commonName`, `officialName` and `region` |

1. Ask **What is the current temperature at latitude 28.61 and longitude 77.20?** Then ask **What is the relative humidity there?** Expect the same coordinates, different fields and source attribution. Compare against the current response, since values change.
2. Ask **What is the exchange rate from EUR to USD?** Reverse the pair, then ask **What is the currency name for USD?** Expect two live rates and a currency name. A request for a poem should be declined without a read. This checks data retrieval only.
3. Reproduce the known failure with **What is the region for country code JP?** The frozen version asked for the already supplied code. Treat this as an unresolved task.

For the independent synthetic scenarios, see [the manual guide](../docs/MANUAL_ACCEPTANCE.md) and [the transfer protocol](../eval/transfer-protocol.md). For limitations and complete denominators, see [the verification log](../evidence/07-ship.md).

## Walkthrough transcript

| Time | What the viewer sees |
| --- | --- |
| 00:00 | BotMerge connects a source to a chatbot with owner-selected fields. |
| 00:06 | The owner enters the public forecast endpoint and its OpenAPI URL. |
| 00:12 | The generated GET has required coordinates and a fixed selector. |
| 00:18 | The published local bot has three reviewed fields. The owner can withdraw access. |
| 00:24 | The visitor receives the observed 21.5°C with an API citation. |
| 00:30 | A humidity follow-up reuses the location and returns 71%. |
| 00:36 | Changed coordinates return different elevations on fresh reads. |
| 00:42 | The second bot starts from Frankfurter’s documentation URL alone. |
| 00:48 | The owner narrows the currency pair response to a single field. |
| 00:54 | Reversing the pair changes both the path and the result. |
| 01:00 | The bot reads a currency name and declines an unrelated writing request. |
| 01:06 | The country service prompts for a code already supplied by the visitor. |
| 01:12 | Seven matched reads, one correct refusal and four incomplete tasks. |

The examples use [Open-Meteo](https://open-meteo.com/) data under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), [Frankfurter](https://frankfurter.dev/) and [Nager community documentation](https://nagerholidays.com/scalar/). BotMerge formats selected values for conversation. No provider endorsement is implied.
