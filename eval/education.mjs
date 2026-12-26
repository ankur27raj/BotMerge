// A simulated owner drives the real UI. Answer keys stay in the offline scorer.
import { createInterface } from "node:readline";
import { createRequire } from "node:module";
import { existsSync } from "node:fs";
const { chromium } = createRequire(
  new URL("../web/package.json", import.meta.url),
)("playwright-core");
const input = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
const receive = async () => JSON.parse((await input.next()).value);
const { base, site, portal, permissions, questions, password, resume } =
  await receive();
const send = async (data) => {
  console.log(JSON.stringify(data));
  if (!(await receive()).ok) throw Error("stop");
};
const browser = await chromium.launch({
  executablePath:
    process.env.BOTMERGE_CHROME_PATH ||
    [
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
      "/usr/bin/chromium",
      "/usr/bin/google-chrome",
    ].find(existsSync),
});
const owner = await browser.newPage();
owner.setDefaultTimeout(30000);
const button = (name, p = owner) =>
  p.getByRole("button", { name, exact: true });
const elapsed = (t) => Math.round(performance.now() - t);
let stage = "login",
  attempt = resume ? -1 : 0,
  bot,
  sourceStart;
async function click(label, route, area = owner) {
  const [res] = await Promise.all([
    owner.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().endsWith(route),
    ),
    button(label, area).click(),
  ]);
  if (!res.ok()) {
    await send({ event: "http-error", stage, route, status: res.status() });
    throw Error("http");
  }
  return res;
}
const detail = async () =>
  (await owner.request.get(base + "/v1/bots/" + bot)).json();
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
async function review(name, start) {
  stage = name;
  for (let i = 0; i < 180; i++) {
    const item = await detail();
    if (item.stage === "failed") {
      await send({ event: "failure", stage, ms: elapsed(start) });
      if (++attempt > 1) throw Error("stop");
      await button("Retry onboarding").waitFor();
      await wait(5000);
      await click("Retry onboarding", "/retry");
      start = performance.now();
      continue;
    }
    if (item.stage === "review") {
      await send({
        event: "review",
        stage,
        ms: elapsed(start),
        proposals: item.proposals.map(
          ({ path, method, status, fields, inputs }) => ({
            path,
            method,
            status,
            fields,
            inputs,
          }),
        ),
      });
      return item;
    }
    await wait(500);
  }
  throw Error("timeout");
}
const embedded = owner.getByRole("link", {
  name: "Open embedded demo",
  exact: true,
});
async function group(prefix) {
  stage = "visitor " + prefix;
  if (prefix === "w") {
    await owner.reload();
    await owner.locator("[data-bot-id]").first().click();
  }
  let link;
  if (portal) {
    await click("Create visitor link", "/invite");
    link = await owner.getByLabel("Private visitor link").inputValue();
  } else link = await embedded.getAttribute("href");
  const ctx = await browser.newContext();
  const guest = await ctx.newPage();
  guest.setDefaultTimeout(35000);
  const started = performance.now();
  await guest.goto(link);
  const [response] = await Promise.all([
    guest.waitForResponse((r) => r.url().endsWith("/sessions")),
    button("Open chat", guest).click(),
  ]);
  await response.finished();
  const frame = guest.frameLocator("iframe");
  if (response.ok())
    await frame.getByLabel("Message", { exact: true }).waitFor();
  await send({
    event: "admission",
    group: prefix,
    status: response.status(),
    session_ms: Math.round(response.request().timing().responseEnd),
    open_ms: elapsed(started),
    owner_status: (await ctx.request.get(base + "/v1/bots")).status(),
  });
  if (!response.ok()) throw Error("admission");
  for (const [id, q] of questions.filter(([id]) => id.startsWith(prefix))) {
    stage = id;
    await send({ event: "before", id });
    const replies = frame.getByRole("article", { name: "Assistant" });
    const count = await replies.count();
    await frame.getByLabel("Message", { exact: true }).fill(q);
    const t = performance.now();
    const [res] = await Promise.all([
      guest.waitForResponse((r) => r.url().endsWith("/messages")),
      button("Send", frame).click(),
    ]);
    const body = await res.json();
    const ms = elapsed(t);
    let visible = false;
    if (res.ok()) {
      const bubble = replies.nth(count);
      await bubble.waitFor({ timeout: 5000 }).catch(() => {});
      if (await bubble.isVisible()) {
        const content = await bubble.innerText();
        const links = await bubble
          .getByRole("link")
          .evaluateAll((els) => els.map((e) => e.href));
        visible =
          (body.parts?.length
            ? body.parts.map((p) => p.text)
            : [body.answer]
          ).every((t) => content.includes(t)) &&
          body.citations.every((c) =>
            /^https?:/.test(c)
              ? links.includes(new URL(c).href)
              : content.includes(c),
          );
      }
    }
    await send({
      event: "turn",
      id,
      ms,
      render_ms: elapsed(t),
      status: res.status(),
      visible,
      kind: body.kind,
      answer: body.answer,
      citations: body.citations,
      parts: body.parts,
      source_elapsed_ms: sourceStart ? elapsed(sourceStart) : null,
    });
  }
  await ctx.close();
}
try {
  await owner.goto(base);
  await owner.getByLabel("Owner password", { exact: true }).fill(password);
  await click("Sign in", "/login");
  await button("New bot").waitFor();
  let started = performance.now();
  if (!resume || resume === "api") {
    stage = "website";
    await button("New bot").click();
    await owner
      .getByLabel(portal ? "API endpoint" : "Website", { exact: true })
      .fill(site);
    started = performance.now();
    if (portal) sourceStart = started;
    bot = (await (await click("Create bot", "/v1/bots")).json()).id;
  } else
    bot = (await (await owner.request.get(base + "/v1/bots")).json())[0].id;
  await owner.locator("[data-bot-id]").first().click();
  if (!portal && (!resume || resume === "basic")) {
    if ((await detail()).stage !== "published") {
      await review("basic", started);
      await click("Publish chatbot", "/publish");
    }
    await embedded.waitFor();
    await send({ event: "published", stage: "basic", ms: elapsed(started) });
    await group("b");
  }
  if (!portal && (!resume || ["basic", "import"].includes(resume))) {
    stage = "import";
    await owner.getByText("Add API source", { exact: true }).click();
    const form = owner
      .locator("form")
      .filter({ has: owner.locator('input[name="source"]') });
    await form.getByLabel("Source identifier").fill("directory");
    await form.getByLabel("API endpoint or origin").fill(site);
    await form.getByLabel("OpenAPI URL").fill(site + "/openapi.json");
    await form.getByLabel(/I have permission/).check();
    sourceStart = performance.now();
    await click("Import source", "/contracts");
  }
  if (!resume || !["connected", "warm"].includes(resume)) {
    sourceStart ??= performance.now();
    const item = await review("mapping", sourceStart);
    for (const p of item.proposals) {
      if (p.status !== "candidate" || p.decision) continue;
      const key = p.method + " " + p.path;
      const allowed = permissions[key] ?? [];
      const permit =
        p.fields.length > 0 && p.fields.every((f) => allowed.includes(f));
      const article = owner
        .locator("article[data-path]")
        .filter({ has: owner.getByText(key, { exact: true }) });
      const action = permit ? "Approve" : "Reject";
      stage = action + " " + key;
      if (permit) await article.getByLabel(/I have business authority/).check();
      await click(action, "/decisions", article);
      await article
        .getByText(permit ? "approved" : "rejected", { exact: true })
        .waitFor();
      await send({ event: "decision", key, action });
    }
    stage = "publish";
    const publishLabel = portal ? "Publish chatbot" : "Publish changes";
    await click(publishLabel, "/publish");
    await button(publishLabel).waitFor({ state: "hidden" });
    await send({
      event: "published",
      stage: "mapping",
      ms: elapsed(sourceStart),
    });
  }
  if (portal) {
    stage = "install";
    const info = await detail();
    if (!info.installation) {
      await owner.getByLabel("Widget website").fill(portal);
      await click("Prepare installation", "/installation");
    }
    if (!info.installation?.verified) {
      await send({
        event: "install",
        snippet: await owner.getByLabel("Embed snippet").inputValue(),
      });
      await click("Verify installation", "/installation");
    }
  }
  if (resume !== "warm") await group("c");
  await group("w");
  await send({ event: "done" });
} catch (e) {
  console.log(JSON.stringify({ event: "stopped", stage, error: e.name }));
  process.exitCode = 1;
} finally {
  await browser.close();
  process.stdin.destroy();
}
