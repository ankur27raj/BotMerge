// Read a one-use synthetic invitation and host assertion over a private parent pipe.
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { createInterface } from "node:readline";
import { chromium } from "playwright-core";

const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
const read = async () => JSON.parse((await lines.next()).value);
const { url } = await read();
assert.equal(new URL(url).hostname, "127.0.0.1");
const executablePath =
  process.env.BOTMERGE_CHROME_PATH ||
  [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/chromium",
    "/usr/bin/google-chrome",
  ].find(existsSync);
const browser = await chromium.launch({
  executablePath,
  headless: true,
  env: Object.fromEntries(
    Object.entries(process.env).filter(([key]) => !key.startsWith("BOTMERGE_")),
  ),
});
try {
  const page = await browser.newPage({ viewport: { width: 375, height: 600 } });
  page.setDefaultTimeout(10000);
  await page.goto(url);
  await page.getByText("Connected accounts", { exact: true }).click();
  await page
    .getByRole("button", { name: "Connect orders", exact: true })
    .click();
  const nonce = await page
    .getByLabel("Challenge for the signed-in synthetic host")
    .inputValue();
  process.stdout.write(JSON.stringify({ nonce }) + "\n");
  const { assertion, access_token } = await read();
  const proof = page.getByLabel("Signed host assertion");
  const token = page.getByLabel("Synthetic access token");
  assert.equal(await proof.getAttribute("type"), "password");
  assert.equal(await token.getAttribute("type"), "password");
  await proof.fill(assertion);
  await token.fill(access_token);
  await page.getByRole("button", { name: "Connect this session" }).click();
  await page.getByRole("button", { name: "Disconnect orders" }).click();
  await page
    .getByRole("button", { name: "Connect orders", exact: true })
    .waitFor();
  assert.equal(await page.getByLabel("Synthetic access token").count(), 0);
  const stored = await page.evaluate(() =>
    [
      JSON.stringify(localStorage),
      JSON.stringify(sessionStorage),
      location.href,
      document.body.textContent,
    ].join(" "),
  );
  assert.ok(!stored.includes(assertion) && !stored.includes(access_token));
  process.stdout.write(
    JSON.stringify({ connected: true, disconnected: true }) + "\n",
  );
} catch {
  process.exitCode = 1;
} finally {
  await browser.close();
  process.stdin.destroy();
}
