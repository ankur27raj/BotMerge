import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { chromium } from "playwright-core";

const { port, text, owner } = JSON.parse(readFileSync(0, "utf8"));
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
const click = (page, name) =>
  page.getByRole("button", { name, exact: true }).click();
const fill = (page, name, value) =>
  page.getByLabel(name, { exact: true }).fill(value);
const password = randomUUID();
async function signup(name, width) {
  const page = await browser.newPage({ viewport: { width, height: 850 } });
  page.setDefaultTimeout(15000);
  await page.goto(base);
  await click(page, "Sign up");
  await fill(page, "Username", name);
  await fill(page, "Password", password);
  await fill(page, "Confirm password", password);
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await click(page, "Create account");
  await page.getByText("No bots yet").waitFor();
  return page;
}

try {
  const a = await signup("first-tester", 1250);
  const b = await signup("Second_Tester", 375);
  await click(a, "New bot");
  await a.getByLabel("Bot name").fill("Private counter");
  await a.getByLabel("Upload files").setInputFiles({
    name: "hours.txt",
    mimeType: "text/plain",
    buffer: Buffer.from(text),
  });
  const [response] = await Promise.all([
    a.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().endsWith("/v1/bots"),
    ),
    click(a, "Create bot"),
  ]);
  assert.equal(response.status(), 201);
  const { id } = await response.json();
  const row = a.locator('[data-bot-id="' + id + '"]');
  await row.click();
  a.on("dialog", (d) => d.accept());
  await click(a, "Publish chatbot");
  const link = a.getByRole("link", { name: "Preview chat" });
  const [chat] = await Promise.all([
    a.context().waitForEvent("page"),
    link.click(),
  ]);
  await chat.getByLabel("Message").fill("When does the counter open?");
  await click(chat, "Send");
  await chat
    .getByLabel("Assistant")
    .getByText(text, { exact: false })
    .first()
    .waitFor({ timeout: 12000 });
  await b.reload();
  await b.getByText("No bots yet").waitFor();
  const call = (path, data) =>
    b.request.post(base + path, { headers: { Origin: base }, data });
  assert.equal((await b.request.get(base + "/v1/bots/" + id)).status(), 404);
  assert.equal(
    (await call("/v1/bots/" + id + "/unpublish", { revision: 1 })).status(),
    403,
  );
  assert.equal(
    (await call("/v1/widget/" + id + "/sessions", {})).status(),
    403,
  );
  await click(a, "Close");
  await click(a, "Sign out");
  await fill(a, "Username", "FIRST-TESTER");
  await fill(a, "Password", password);
  await click(a, "Sign in");
  await row.waitFor();
  await click(b, "Sign out");
  await click(b, "Original owner sign-in");
  await fill(b, "Owner password", owner);
  await click(b, "Sign in");
  await b.getByText("No bots yet").waitFor();
  console.log(
    "Two tester accounts, private bot, publication, chat, returning login and original owner passed.",
  );
} finally {
  await browser.close();
}
