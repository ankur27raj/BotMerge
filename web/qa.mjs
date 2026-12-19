// Exercise the actual owner interface and iframe against a running loopback demo.
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright-core";

const base = new URL(process.env.BOTMERGE_WEB_URL || "http://127.0.0.1:8790");
assert.equal(
  base.hostname,
  "127.0.0.1",
  "Browser acceptance supports a local demo only",
);
const password = process.env.BOTMERGE_OWNER_PASSWORD;
const chrome =
  process.env.BOTMERGE_CHROME_PATH ||
  [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/chromium",
    "/usr/bin/google-chrome",
  ].find(existsSync);
assert.ok(
  chrome,
  "Set BOTMERGE_CHROME_PATH to an installed Chrome or Chromium executable",
);

const browser = await chromium.launch({
  executablePath: chrome,
  headless: true,
  env: Object.fromEntries(
    Object.entries(process.env).filter(
      ([name]) => !name.startsWith("BOTMERGE_"),
    ),
  ),
});
const context = await browser.newContext({
  viewport: { width: 1280, height: 950 },
});
const page = await context.newPage();
page.setDefaultTimeout(90000);
const errors = [];
page.on("pageerror", (err) => errors.push(err.name));
const started = Date.now();
const evidence = { events: [], answers: [] };
function observed(event) {
  evidence.events.push(event);
  console.log(event);
}
async function clickAndConfirm(label, route) {
  const [response] = await Promise.all([
    page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith(route),
    ),
    page.getByRole("button", { name: label, exact: true }).click(),
  ]);
  assert.ok(response.ok(), label + " returned " + response.status());
  return response;
}
let selectedBot;
async function openBot(id) {
  assert.match(id, /^[\da-f-]{36}$/i);
  selectedBot = id;
  await page.locator('[data-bot-id="' + id + '"]').click();
  await page.getByRole("dialog").waitFor();
}
async function reopenBot() {
  await page.reload();
  await openBot(selectedBot);
}
async function waitForOnboarding(ready) {
  const retry = page.getByRole("button", { name: "Retry onboarding" });
  await ready.or(retry).first().waitFor();
  if (await ready.isVisible()) return;
  await clickAndConfirm("Retry onboarding", "/retry");
  observed("Retried failed onboarding from the owner dashboard");
  await reopenBot();
  await ready.or(retry).first().waitFor();
  assert.ok(
    await ready.isVisible(),
    "Onboarding failed after one explicit owner retry",
  );
}
async function widget() {
  await reopenBot();
  const url = await page
    .getByRole("link", { name: "Open embedded demo" })
    .getAttribute("href");
  assert.ok(url);
  assert.ok(
    new URLSearchParams(new URL(url).hash.slice(1)).has("bm-invite"),
    "Missing viewer invitation",
  );
  const viewer = await browser.newContext();
  assert.deepEqual(await viewer.cookies(), []);
  const host = await viewer.newPage();
  host.on("pageerror", (err) => errors.push(err.name));
  host.setDefaultTimeout(90000);
  try {
    await host.goto(url);
  } catch {
    throw new Error("Could not load the approved embed host");
  }
  await host.waitForFunction(
    () => !new URLSearchParams(location.hash.slice(1)).has("bm-invite"),
  );
  const [admission] = await Promise.all([
    host.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith("/sessions"),
    ),
    host.getByRole("button", { name: "Open chat" }).click(),
  ]);
  assert.ok(admission.ok(), "Viewer admission returned " + admission.status());
  const frame = host
    .frames()
    .find((f) => new URL(f.url()).pathname.startsWith("/widget/"));
  assert.ok(
    frame && !new URL(frame.url()).hash,
    "Frame should remove its spent invitation",
  );
  assert.deepEqual(await viewer.cookies(), []);

  return { host, chat: host.frameLocator('iframe[title="Customer chat"]') };
}
async function ask(host, chat, question, kind, match) {
  await chat.getByRole("textbox", { name: "Message" }).fill(question);
  const [response] = await Promise.all([
    host.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith("/messages"),
    ),
    chat.getByRole("button", { name: "Send" }).click(),
  ]);
  assert.ok(response.ok(), "Widget message returned " + response.status());
  const data = await response.json();
  assert.ok(
    (await response.request().headerValue("Authorization"))?.startsWith(
      "Bearer ",
    ),
    "Missing widget session",
  );
  assert.equal(data.kind, kind);
  assert.match(data.answer, match);
  await chat.getByText(data.answer, { exact: true }).last().waitFor();
  if (kind === "static") {
    await chat.getByRole("link", { name: "Website source" }).last().waitFor();
    assert.match(data.citations[0], /^https?:\/\//);
  }
  evidence.answers.push({
    kind,
    answer: data.answer,
    citations: data.citations,
  });
}
async function publishBasic() {
  await page.getByRole("button", { name: "New bot" }).click();
  const name = "Acceptance " + randomUUID().slice(0, 8);
  await page.getByLabel("Bot name").fill(name);
  await page
    .getByLabel("Website")
    .fill("http://localhost:" + (Number(base.port) + 1));
  const response = await clickAndConfirm("Create bot", "/v1/bots");
  const bot = (await response.json()).id;
  await openBot(bot);
  await waitForOnboarding(
    page.getByRole("button", { name: "Publish chatbot" }),
  );
  await reopenBot();
  await page.getByRole("heading", { name }).waitFor();
  assert.equal(
    (await context.request.get(new URL("/widget/" + bot, base).href)).status(),
    404,
  );
  await clickAndConfirm("Publish chatbot", "/publish");
  return bot;
}
try {
  await page.goto(base.href);
  const account = await context.request.get(new URL("/v1/me", base).href);
  if (account.status() === 401) {
    assert.ok(password, "Password required for this protected dashboard");
    await page.getByLabel("Owner password").fill(password);
    await clickAndConfirm("Sign in", "/v1/login");
  } else {
    assert.equal((await account.json()).open_dashboard, true);
  }
  await page.getByRole("heading", { name: "Your bots" }).waitFor();
  observed("Opened the owner dashboard");

  if (process.env.BOTMERGE_TEST_BROWSER === "1") {
    await page.getByRole("button", { name: "New bot" }).click();
    await page.getByRole("button", { name: "Create bot" }).click();
    await page
      .getByRole("alert")
      .filter({ hasText: /Add a website/ })
      .waitFor();
    await page.getByLabel("Website").fill("invalid text");
    await page.getByRole("button", { name: "Create bot" }).click();
    await page.getByRole("alert").filter({ hasText: /valid/ }).waitFor();
    await page.getByLabel("Website").fill("");
    const fixture = "http://localhost:" + (Number(base.port) + 1);
    for (const [field, url] of [
      ["API endpoint", fixture + "/missing"],
      ["API documentation URL", fixture + "/"],
    ]) {
      await page.getByLabel(field).fill(url);
      const response = await clickAndConfirm("Create bot", "/v1/bots");
      const saved = await response.json();
      await page.getByRole("heading", { name: "Your bots" }).waitFor();
      await page.reload();
      await openBot(saved.id);
      if (field === "API endpoint") {
        await page
          .getByRole("alert")
          .filter({ hasText: /endpoint path/ })
          .waitFor();
      } else {
        await waitForOnboarding(
          page.getByRole("button", { name: "Publish chatbot" }),
        );
      }
      await page.getByRole("button", { name: "Close", exact: true }).click();
      await page.getByRole("button", { name: "New bot" }).click();
    }
    const upload = page.getByLabel("Upload files");
    await upload.setInputFiles({
      name: "empty.txt",
      mimeType: "text/plain",
      buffer: Buffer.alloc(0),
    });
    await page.getByRole("button", { name: "Create bot" }).click();
    await page.getByRole("alert").filter({ hasText: /empty/ }).waitFor();
    await page.getByRole("button", { name: "Remove empty.txt" }).click();
    await upload.setInputFiles({
      name: "desk.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("Synthetic office hours"),
    });
    const fileBot = await (
      await clickAndConfirm("Create bot", "/v1/bots")
    ).json();
    await page.getByRole("heading", { name: "Your bots" }).waitFor();
    await page.reload();
    await openBot(fileBot.id);
    await waitForOnboarding(
      page.getByRole("button", { name: "Publish chatbot" }),
    );
    await clickAndConfirm("Publish chatbot", "/publish");
    await page.getByRole("link", { name: "Preview chat" }).waitFor();
    await page.getByRole("button", { name: "Close", exact: true }).click();
    observed(
      "Validated empty, invalid, endpoint-only, documentation-only and file-only input",
    );
  }

  let bot = process.env.BOTMERGE_RESUME_BOT;
  if (bot) {
    assert.match(bot, /^[\da-f-]{36}$/i);
    await openBot(bot);
    await page.getByRole("link", { name: "Open embedded demo" }).waitFor();
    observed("Restored published bot after service restart");
  } else {
    const savedDraft = process.env.BOTMERGE_RETRY_BOT;
    const card = page.locator('article[data-path="/catalog/count"]');
    if (savedDraft) {
      bot = savedDraft;
      assert.match(bot, /^[\da-f-]{36}$/i);
      await openBot(bot);
      await page.getByRole("button", { name: "Retry onboarding" }).waitFor();
      observed("Opened the persisted, failed catalog draft");
      await waitForOnboarding(card);
    } else {
      bot = await publishBasic();
    }
    const { host, chat } = await widget();
    if (!savedDraft) {
      await ask(
        host,
        chat,
        "What are standard returns?",
        "static",
        /fourteen/i,
      );
      observed(
        "Published Basic mode and exchanged a one-use invitation from a separate browser context for a cited response",
      );
      await page.getByLabel("Additional source").selectOption("catalog");
      await page.getByLabel("I am authorized to connect this source").check();
      await clickAndConfirm("Discover capabilities", "/sources");
      await waitForOnboarding(card);
    }
    assert.equal(
      await card
        .getByRole("button", { name: "Approve", exact: true })
        .isDisabled(),
      true,
    );
    assert.equal(
      await page.getByRole("button", { name: "Publish changes" }).isDisabled(),
      true,
    );
    await ask(
      host,
      chat,
      "international warranty",
      "abstain",
      /do not establish|does not establish/i,
    );
    observed("Previous publication remained available during draft review");
    await card.getByRole("checkbox").check();
    const [decision] = await Promise.all([
      page.waitForResponse(
        (r) =>
          r.request().method() === "POST" &&
          new URL(r.url()).pathname.endsWith("/decisions"),
      ),
      card.getByRole("button", { name: "Approve", exact: true }).click(),
    ]);
    assert.ok(decision.ok());
    await card.getByText("approved", { exact: true }).waitFor();
    const gap = page.locator('article[data-path="/indicator"]');
    const answer =
      "This indicator is internal and should stay out of customer chat.";
    await gap.getByLabel("Clarification answer (optional)").fill(answer);
    await gap.getByRole("button", { name: "Reject", exact: true }).click();
    await gap.getByText("rejected", { exact: true }).waitFor();
    await reopenBot();
    await gap.getByText(answer, { exact: true }).waitFor();
    observed("Owner clarification remained visible after reload");
    await clickAndConfirm("Publish changes", "/publish");
    observed(
      "Approved one public GET with explicit attestation; rejected the ambiguous capability",
    );
    await host.context().close();
  }
  const { host, chat } = await widget();
  if (process.env.BOTMERGE_TEST_BROWSER === "1") {
    const question = "How many catalog products?";
    await host.route("**/messages", (route) => route.fulfill({
      status: 503,
      json: { detail: "Test live source unavailable" },
    }), { times: 1 });
    const draft = chat.getByRole("textbox", { name: "Message" });
    await draft.fill(question);
    await chat.getByRole("button", { name: "Send" }).click();
    await chat.getByText("Test live source unavailable").waitFor();
    assert.equal(await draft.inputValue(), question);
    assert.equal(await chat.getByText(question, { exact: true }).count(), 0);
  }
  await ask(host, chat, "How many catalog products?", "live", /\b12\b/);
  assert.equal(await chat.getByText("How many catalog products?", { exact: true }).count(), 1);
  observed("Embedded widget delivered approved live catalog count");
  if (!process.env.BOTMERGE_KEEP_PUBLISHED) {
    page.once("dialog", (d) => d.accept());
    await clickAndConfirm("Revoke access", "/revoke");
    await page
      .locator('article[data-path="/catalog/count"]')
      .getByText("rejected", { exact: true })
      .waitFor();
    observed(
      "Owner revoked the active catalog grant while the widget remained published",
    );
    page.once("dialog", (d) => d.accept());
    await clickAndConfirm("Unpublish", "/unpublish");
    assert.equal(
      (
        await context.request.get(new URL("/widget/" + bot, base).href)
      ).status(),
      404,
    );
    await chat.getByLabel("Message").fill("How many catalog products?");
    const [blocked] = await Promise.all([
      host.waitForResponse(
        (r) =>
          r.request().method() === "POST" &&
          new URL(r.url()).pathname.endsWith("/messages"),
      ),
      chat.getByRole("button", { name: "Send" }).click(),
    ]);
    assert.ok(
      [401, 403, 404].includes(blocked.status()),
      "Open widget retained access after unpublish",
    );
    observed(
      "Unpublishing blocked new widget loads and the already-open widget",
    );
  }
  assert.deepEqual(errors, []);
  console.log(
    JSON.stringify(
      { ...evidence, bot, elapsed_ms: Date.now() - started },
      null,
      2,
    ),
  );
} finally {
  await browser.close();
}
