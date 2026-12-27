// URL-only browser acceptance. No stored bot, uploads, custom lookups or provider secrets.
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import assert from "node:assert/strict";
const { chromium } = createRequire(
  new URL("../web/package.json", import.meta.url),
)("playwright-core");
const {
  base,
  password,
  folder,
  endpoint,
  docs,
  origin,
  permissions,
  questions,
} = JSON.parse(readFileSync(0, "utf8"));
const emit = (data) => console.log(JSON.stringify(data));
const browser = await chromium.launch({
  executablePath:
    process.env.BOTMERGE_CHROME_PATH ||
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
});
let stage = "login";
const started = Date.now();
try {
  const context = await browser.newContext({
    viewport: { width: 1280, height: 840 },
  });
  const page = await context.newPage();
  page.setDefaultTimeout(18000);
  const snap = async (label, tab = page) => {
    await tab.waitForTimeout(250);
    await tab.screenshot({
      path: join(folder, label + ".png"),
      animations: "disabled",
    });
  };
  const button = (name, tab = page) =>
    tab.getByRole("button", { name, exact: true });
  const click = async (label, route, area = page, tab = page) => {
    const [r] = await Promise.all([
      tab.waitForResponse(
        (r) => r.request().method() === "POST" && r.url().endsWith(route),
      ),
      button(label, area).click(),
    ]);
    if (!r.ok()) emit({ event: "error", status: r.status(), stage });
    return r;
  };
  await page.goto(base);
  await page.getByLabel("Owner password", { exact: true }).fill(password);
  assert((await click("Sign in", "/login")).ok());
  stage = "inputs";
  await button("New bot").click();
  if (endpoint)
    await page.getByLabel("API endpoint", { exact: true }).fill(endpoint);
  await page.getByLabel("API documentation URL", { exact: true }).fill(docs);
  await snap("inputs");
  const creation = await click("Create bot", "/v1/bots");
  assert(creation.ok());
  const { id } = await creation.json();
  const path = "/v1/bots/" + id;
  const detail = async () => (await page.request.get(base + path)).json();
  await page.locator('[data-bot-id="' + id + '"]').click();
  await page.getByRole("dialog").waitFor();
  stage = "onboarding";
  let bot,
    retries = 0;
  for (let i = 0; i < 180; i++) {
    bot = await detail();
    if (bot.stage === "failed") {
      emit({ event: "failed", stage, elapsed: Date.now() - started });
      if (retries++ || /denied|quota reached|allowance/i.test(bot.error || ""))
        throw Error();
      await page.waitForTimeout(5000);
      assert((await click("Retry onboarding", "/retry")).ok());
    } else if (bot.stage === "review") {
      if (!bot.proposals.some((p) => p.status === "pending")) break;
      assert((await click("Review next batch", "/continue")).ok());
    }
    await page.waitForTimeout(500);
  }
  assert(bot.stage === "review" && bot.proposals.length);
  emit({
    event: "review",
    elapsed: Date.now() - started,
    status: bot.proposals.map((p) => [p.method, p.path, p.status]),
  });
  let approvals = 0;
  for (const p of bot.proposals) {
    if (p.status === "excluded" || p.decision) continue;
    stage = "review";
    const card = page.locator('article[data-path="' + p.path + '"]');
    const approved = permissions[p.path];
    const allow =
      approved &&
      p.status === "candidate" &&
      p.method === "GET" &&
      p.origin === origin &&
      !p.auth.length &&
      !p.delegated &&
      p.fields.length &&
      approved.every((f) => p.fields.includes(f));
    if (allow && p.fields.some((f) => !approved.includes(f))) {
      await card.locator(".field-review summary").click();
      const fields = card.locator(".field-options");
      for (const f of p.fields.filter((f) => !approved.includes(f))) {
        await fields.getByRole("checkbox", { name: f, exact: true }).uncheck();
      }
      assert.equal(
        await fields.locator("input:checked").count(),
        approved.length,
      );
      await card.locator(".field-review summary").click();
    }
    if (allow) {
      await card
        .getByRole("checkbox", { name: /I have business authority/ })
        .check();
      await card
        .locator("h3")
        .evaluate((el) => el.scrollIntoView({ block: "start" }));
      await snap("review" + approvals);
    }
    const label = allow ? "Approve" : "Reject";
    assert((await click(label, "/decisions", card)).ok());
    if (allow) approvals++;
    emit({
      event: "decision",
      path: p.path,
      label,
      fields: allow ? approved : p.fields,
    });
  }
  assert(approvals > 0);
  stage = "publish";
  assert((await click("Publish chatbot", "/publish")).ok());
  const preview = page.getByRole("link", { name: "Preview chat" });
  await preview.waitFor();
  await preview.scrollIntoViewIfNeeded();
  await snap("published");
  emit({ event: "published", elapsed: Date.now() - started, approvals });
  const chat = await context.newPage();
  await chat.goto(await preview.getAttribute("href"));
  const input = chat.getByLabel("Message", { exact: true });
  await input.waitFor();
  for (const [i, q] of questions.entries()) {
    stage = "turn" + (i + 1);
    if (i) await chat.waitForTimeout(8200);
    await input.fill(q);
    if (i === 0) await snap("ask", chat);
    const start = Date.now();
    const res = await click("Send", "/messages", chat, chat);
    const body = await res.json();
    const ms = Date.now() - start;
    let visible = false;
    if (res.ok()) {
      const bubble = chat.getByRole("article", { name: "Assistant" }).last();
      await bubble
        .getByText(body.answer, { exact: true })
        .waitFor({ timeout: 4000 })
        .catch(() => {});
      visible =
        (await bubble.innerText()).includes(body.answer) &&
        (body.kind !== "live" ||
          !!(await bubble.locator('a[href^="' + origin + '"]').count()));
    }
    emit({
      event: "turn",
      stage,
      status: res.status(),
      ms,
      kind: body.kind,
      answer: body.answer,
      source: body.citations?.includes(origin),
      visible,
    });
    await snap(stage, chat);
  }
  emit({ event: "done" });
} catch (error) {
  emit({ event: "stopped", stage, error: error.name });
  process.exitCode = 1;
} finally {
  await browser.close();
}
