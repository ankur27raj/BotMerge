// Local UI acceptance. Only synthetic test credentials are passed through stdin.
import { readFileSync, existsSync } from "node:fs";
import { randomUUID } from "node:crypto";
import assert from "node:assert/strict";
import { chromium } from "playwright-core";
const { port, host, service, secret, live } = JSON.parse(
  readFileSync(0, "utf8"),
);
const base = "http://127.0.0.1:" + port;
const browser = await chromium.launch({
  executablePath:
    process.env.BOTMERGE_CHROME_PATH ||
    [
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
      "/usr/bin/chromium",
      "/usr/bin/google-chrome",
    ].find(existsSync),
});
const page = await browser.newPage();
page.setDefaultTimeout(25000);
const button = (label, p = page) =>
  p.getByRole("button", { name: label, exact: true });
const fill = (label, value, p = page) =>
  p.getByLabel(label, { exact: true }).fill(value);
const click = async (label, suffix, status = 200) => {
  stage = label;
  const [res] = await Promise.all([
    page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().endsWith(suffix),
    ),
    button(label).click(),
  ]);
  assert.equal(res.status(), status, label + " " + res.status());
  assert.ok(!(await res.text()).includes(secret));
};
let resumed = false;
const approve = async (path) => {
  const card = page.locator('article[data-path="' + path + '"]');
  const retry = button("Retry onboarding");
  if (live && !resumed) {
    await card.getByRole("checkbox").or(retry).first().waitFor();
    if (
      (await retry.isVisible()) &&
      !(await page.getByText(/Gemini denied access/).count())
    ) {
      resumed = true;
      await click("Retry onboarding", "/retry");
      console.log("Resumed failed onboarding once.");
    }
  }
  await card.getByRole("checkbox").check();
  await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/decisions")),
    button("Approve", card).click(),
  ]);
};
const visitor = await browser.newContext();
page.on("dialog", (d) => d.accept());
let stage = "setup";
try {
  const original = randomUUID(),
    password = randomUUID();
  await page.goto(base);
  await button("Create workspace").waitFor();
  await fill("Owner password", original);
  await fill("Confirm password", original);
  await click("Create workspace", "/setup");
  const stale = await page.context().storageState();
  await button("Change password").click();
  await fill("Current password", original);
  await fill("New password", password);
  await fill("Confirm password", password);
  await click("Save password", "/password");
  const old = await browser.newContext({ storageState: stale });
  assert.equal((await old.request.get(base + "/v1/me")).status(), 401);
  await click("Sign out", "/logout");
  await fill("Owner password", original);
  await click("Sign in", "/login", 401);
  await fill("Owner password", password);
  await click("Sign in", "/login");
  if (!live) {
    await button("Gemini settings").click();
    await fill("Gemini API key", randomUUID());
    await page.getByLabel(/dedicated billing-disabled/).check();
    await click("Save key", "/provider");
    await page.getByRole("dialog").waitFor({ state: "hidden" });
    await button("Gemini settings").click();
    await click("Remove workspace key", "/provider");
  }
  stage = "onboard";
  await page.getByRole("button", { name: "New bot" }).click();
  await fill("API endpoint", host);
  await page.getByLabel("Upload files").setInputFiles({
    name: "context.txt",
    mimeType: "text/plain",
    buffer: Buffer.from(
      "Visitors can check how many bicycles are available to rent. Visitors can also check workshop capacity.",
    ),
  });
  await click("Create bot", "/v1/bots", 201);
  await page.locator("[data-bot-id]").first().click();
  await approve("/available");
  await click("Publish chatbot", "/publish");
  stage = "source import";
  await page.getByText("Add API source", { exact: true }).click();
  await page.locator('input[name="source"]').fill("extra");
  const add = page
    .locator("form")
    .filter({ has: page.locator('input[name="source"]') });
  await fill("API endpoint or origin", service, add);
  await fill("OpenAPI URL", service + "/openapi.json", add);
  await add.getByLabel(/I have permission to connect this API/).check();
  await click("Import source", "/contracts");
  stage = "service credentials";
  await page.getByText("Connect OAuth service", { exact: true }).click();
  await fill("Client ID", "client");
  await fill("Client secret", secret);
  await page.getByLabel(/I authorize this issuer/).check();
  await click("Save credentials", "/service");
  await approve("/capacity");
  await click("Publish changes", "/publish");
  stage = "verify install";
  await button("Publish changes").waitFor({ state: "hidden" });
  await fill("Widget website", host);
  await click("Prepare installation", "/installation");
  await click("Verify installation", "/installation", 409);
  const html = await page.getByLabel("Embed snippet").inputValue();
  assert.ok(!html.includes("invite") && !html.includes(secret));
  stage = "site editor";
  const editor = await browser.newPage();
  await editor.goto(host + "/editor");
  await fill("HTML", html, editor);
  await Promise.all([
    editor.waitForResponse((r) => r.url().endsWith("/save")),
    button("Save page", editor).click(),
  ]);
  await click("Verify installation", "/installation");
  await click("Create visitor link", "/invite");
  const link = await page.getByLabel("Private visitor link").inputValue();
  stage = "external widget";
  const guest = await visitor.newPage();
  guest.setDefaultTimeout(18000);
  await guest.goto(link);
  await button("Open chat", guest).click();
  const chat = guest.frameLocator("iframe");
  const ask = async (q, status) => {
    await fill("Message", q, chat);
    const [reply] = await Promise.all([
      guest.waitForResponse((r) => r.url().endsWith("/messages")),
      button("Send", chat).click(),
    ]);
    assert.equal(reply.status(), status);
    assert.ok(!(await reply.text()).includes("hidden"));
  };
  await ask("How many bicycles are available?", 200);
  await chat.getByText(/31/).waitFor();
  await ask("What is the workshop capacity?", 200);
  await chat.getByText(/57/).waitFor();
  assert.equal((await visitor.request.get(base + "/v1/bots")).status(), 401);
  assert.equal((await visitor.cookies()).length, 0);
  const replay = await visitor.newPage();
  await replay.goto(link);
  const [spent] = await Promise.all([
    replay.waitForResponse((r) => r.url().endsWith("/sessions")),
    button("Open chat", replay).click(),
  ]);
  assert.equal(spent.status(), 403);
  stage = "disconnect";

  await click("Disconnect website", "/installation");
  await ask("What is the capacity?", 403);
  if (!live) {
    stage = "rotate service credentials";
    await page.getByText("Manage service credentials", { exact: true }).click();
    await fill("Client ID", "updated-client");
    await fill("Client secret", randomUUID());
    await page.getByLabel(/I authorize this issuer/).check();
    await click("Rotate credentials", "/service");
    await approve("/capacity");
    await click("Publish changes", "/publish");
    await button("Publish changes").waitFor({ state: "hidden" });
    stage = "replace source";
    await page.getByText("Update extra", { exact: true }).click();
    const update = page
      .locator("details")
      .filter({ has: page.getByText("Update extra", { exact: true }) })
      .locator("form")
      .last();
    const spec = await (
      await editor.request.get(service + "/openapi.json")
    ).json();
    spec.info.version = "2";
    await fill("OpenAPI URL", "", update);
    await update.getByLabel("OpenAPI file").setInputFiles({
      name: "service.json",
      mimeType: "application/json",
      buffer: Buffer.from(JSON.stringify(spec)),
    });
    await update.getByLabel(/I have permission to connect this API/).check();
    await click("Replace source", "/contracts");
    await page.getByText("extra · v2", { exact: true }).waitFor();
    await page.getByText("Connect OAuth service", { exact: true }).waitFor();
  }
  await click("Disconnect extra", "/contracts");
  await page
    .getByText(live ? "extra · v1" : "extra · v2", { exact: true })
    .waitFor({ state: "hidden" });
  console.log(
    "Owner, two sources, OAuth, independent website, visitor and revocation passed.",
  );
} catch (e) {
  console.error(
    "Stopped at",
    stage,
    e.name,
    e.message.split("waiting for ")[1]?.split("\n")[0].slice(0, 115),
  );
  for (const msg of await page.getByRole("alert").allTextContents())
    if (!msg.includes(secret)) console.error(msg.slice(0, 120));
  process.exitCode = 1;
} finally {
  await browser.close();
}
