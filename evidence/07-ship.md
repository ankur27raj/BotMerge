# Local release rehearsal · 27 December 2026

**Decision.** Two independent URL-only integrations passed their four visitor tasks. The third published, then failed all four country-code questions. Keep the engine frozen and demonstrate the limitation. No public deployment, push, post or competition submission was performed.

## Reproduction

An independent Git clone of `40d09b0` used no hardlinks, existing database, copied environment file, node_modules or virtual environment. Apple Silicon macOS, CPython 3.12.16, uv 0.14.0, Node 24.20.0, npm 11.19.0 and installed Chrome. Locked installs used available package caches. The Vite build passed, followed by 150/150 browser-enabled scripted tests in 99.10 s. npm warned about install-script settings for esbuild and fsevents. No policy changes were needed. The checkout then advanced only to receive external evaluation code. The [engine manifest](priority1-freeze.json) stayed at `4f573dd`.

The scripted CLI commerce demonstration and two-user delegated check exited successfully. The latter exercised 200, 403, 403 and 200. The MCP SDK warned that its built-in validation was unavailable for a dynamic tool. BotMerge validated the arguments and grants in its gateway. The full scripted release rehearsal passed 7/7 knowledge and mixed questions. The rate window returned 429 with 60 seconds of backoff. In-flight withdrawal returned 409, suppressed all citations and allowed an independent static response. These are synthetic checks with scripted inference.

## Public URL results

Each isolated local database began without a bot. The [browser controller](../eval/public-urls.mjs) used owner sign-in, the normal creation form, real field editor, approval and local publication buttons and an actual widget preview. A test operator automated those owner choices. Only the [listed public URLs](../submission/README.md#try-the-live-dashboard) were supplied as onboarding data. No uploads, prepared website, extra lookup, manual mapping, copied contract or product changes. The [evaluator](../demo/public_url_check.py) observed the private MCP gateway's actual responses without substituting data. It checked exact inputs, selected response values, visible answers and attribution. The original and corrected scores both appear in the [redacted measurements](priority2-public.json).

| Dataset | Review / local publish ms | Approved GETs | GETs executed | Initial / value score | Gemini calls | Reported tokens |
| --- | --- | --- | --- | --- | --- | --- |
| Open-Meteo | 8,248 / 11,959 | 1 | 4 | 2/4 → 4/4 | 6 | 11,753 |
| Frankfurter | 17,885 / 22,581 | 2 | 3 | 4/4 → 4/4 | 7 | 14,196 |
| Nager community | 10,798 / 12,738 | 1 | 0 | 0/4 → 0/4 | 6 | 11,731 |

Times begin when the browser opens the dashboard and include automation. All 19 calls used `gemini-3.5-flash-lite` on the billing-disabled project and reported usage. Total 34,935 prompt and 2,745 output tokens. No inference retries or paid fallback. Median passing turn was 4,209 ms, nearest-rank p95 5,167 ms (8). Across all 12 questions seven live responses matched their source, one request was correctly declined and four were incomplete. Each observed business dispatch used exactly one approved GET. No unsolicited operation or write was observed.

- **Weather.** Four exact coordinate pairs, including one inherited pair and a changed location, matched the requests. The initial scorer compared literal display strings and rejected 38 and 1597 because the decoded numeric values were 38.0 and 1597.0. Corrected only the offline numerical comparison and added regression coverage. Rescored the same receipts. No replacement requests. Elevation had no displayed unit.
- **Currency.** Initial contract inspection timed out once, then succeeded. One documentation URL supplied its declared server. Both rate directions and the name lookup matched the payloads. The poem request triggered no GET. No independent financial freshness or pricing claim.
- **Country data.** Initial documentation checks hit a TLS timeout and 404s on two candidate paths. The [official Scalar reference](https://nagerholidays.com/scalar/) identified the working community contract. It produced six proposals with one excluded and one approved for this test. The visitor supplied AT, CH, JP and BR. All four turns still asked for a country code. A diagnostic replay of the real stored parameter schema and vocabulary returned no supplied argument for these codes. AT survived as the grammar word “at”. The other three codes were withheld. This is an unresolved limitation of the frozen argument filter for plain string parameters. No country operation was sent.

## Optional live repeat

Use the dedicated billing-disabled credential through the environment or private root file as described in the [README](../README.md). Each explicit opt-in command automates approval of just the listed fields for local testing, uses a fresh workspace, reserves at most 12 generations, saves private captures and returns nonzero on incomplete tasks. Use a new directory per run. The countries command is expected to expose the failure.

~~~sh
uv run --frozen python -m demo.public_url_check weather --live --data .evidence-raw/weather-repeat
uv run --frozen python -m demo.public_url_check currency --live --data .evidence-raw/currency-repeat
uv run --frozen python -m demo.public_url_check countries --live --data .evidence-raw/countries-repeat
~~~

Separate authorization is required for hosting or publication. The [organizer page](https://www.geeksforgeeks.org/build-with-codex) mentions a project, a live repo and a public post. No supplied invitation or submission form establishes the exact cutoff, required artifacts or judge-access conditions. The included package is a proposed set of materials.

## Packaged checkout

A second independent clone of `30820ba` passed locked dependency installation, the production web build, Ruff checks and formatting, mypy, Node syntax, offline verification and 153/153 browser-enabled tests in 87.91 seconds of pytest time. Its tracked tree remained clean. Three new scorer tests account for the change from 150. No application, prompt, retrieval, frontend or dependency change was made during this phase.

~~~sh
uv sync --frozen --python 3.12
npm --prefix web ci
npm --prefix web run build
uv run --frozen ruff check botmerge demo fixtures tests
uv run --frozen ruff format --check botmerge demo fixtures tests
uv run --frozen mypy --ignore-missing-imports --check-untyped-defs botmerge fixtures demo
node --check eval/public-urls.mjs
uv run --frozen python -m demo.verify_submission
BOTMERGE_TEST_BROWSER=1 uv run --frozen pytest -q
~~~

To regenerate the local source package from the committed tree, run `mkdir -p output/packages` and `git archive --format=zip --prefix=BotMerge/ -o output/packages/BotMerge.zip HEAD`. The archive includes the offline presentation, guide, entry draft, video, PDF, source, lockfiles, tests and redacted evidence. It omits untracked settings, private workspaces and package caches. Extract the directory before opening the presentation.
