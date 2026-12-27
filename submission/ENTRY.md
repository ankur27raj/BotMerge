# BotMerge | Submission copy

## Project title

BotMerge — Give website visitors answers from approved APIs

## Short description

BotMerge turns website content and supported OpenAPI documents into a chatbot with cited knowledge and live, read-only tools. Owners review each operation and choose the fields visitors can see. New supported integrations use configuration and the same MCP gateway.

## Project story

A ferry passenger can ask how many bags are allowed and how late a sailing is running. One answer comes from a written policy, the other from a continuously changing service. Building a custom integration for every question makes it hard to keep a chatbot useful as a business changes.

BotMerge reads the available sources, links rules to exceptions and proposes tools for eligible operations. The owner picks fields before publishing a version. At chat time, Gemini chooses a route using scoped history and a small selection of passages. A private gateway validates the grant, constructs the request, filters the result and checks access again before delivery. Owners can update or revoke a source without redeploying the engine.

The frozen build handled all eight visitor tasks for Open-Meteo and Frankfurter using only public URLs. Four additional Nager country lookups asked for codes already supplied. The combined public score was eight out of twelve. A separate first-exposure ferry benchmark completed thirteen of fourteen tasks under exact scoring. The remaining request differed only in query parameter order.

## How Codex contributed

Codex helped turn the product specification into an implementation plan, build the dashboard and gateway, exercise the browser against real integrations, review access boundaries and preserve failed runs. One finding changed how the server checks viewer expiry while waiting for a publication lock. Another exposed an evaluator that compared decimal formatting instead of numeric values. The repository includes both initial results and corrections.

## Technology

Python, FastAPI, PostgreSQL, Google ADK, Gemini 3.5 Flash-Lite, MCP, TypeScript, React, Vite and Playwright.

## Draft public post

I built BotMerge with Codex to answer a practical question. Can a website owner add live answers to a chatbot without writing a connector for every API?

I tested one frozen engine with public URLs from three services. Weather and currency worked across all eight questions. The third integration published, but the bot missed the supplied country codes. I’ve included the failure alongside the working examples in a 78-second walkthrough.

The part I care about most is owner control. The model can suggest a lookup. The owner selects the fields, and the server checks access before releasing an answer.

## Before submitting

- Check the organizer invitation and submission form for the cutoff, required artifacts, eligibility, public-post instructions and access rules. The [public event page](https://www.geeksforgeeks.org/build-with-codex) alone does not settle those details.
- The configured repository target is [ankur27raj/BotMerge](https://github.com/ankur27raj/BotMerge). Verify the intended revision and access from an unauthenticated or judge account after an authorized push. Local commits are ahead of the remote tracking branch.
- Choose the accepted access route. The offline package and a reproducible local dashboard are ready. There is no hosted live product link. Hosting, public posting and final form submission require separate authorization.
- If a form requires links, use only tested, authorized public links. Never paste the localhost URL, viewer invitations, credentials or a private workspace. The test data is synthetic or public. Live inference uses a billing-disabled project.
