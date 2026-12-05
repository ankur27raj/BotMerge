// Run against a fresh private fixture launched by demo.clinic_acceptance.
import { existsSync, readFileSync } from "node:fs";
import { chromium } from "playwright-core";

const { port, password, resume, replayPolicyCases } = JSON.parse(readFileSync(0, "utf8"));
const base = "http://127.0.0.1:" + port;
const clinic = "http://localhost:" + (port + 3);
const executablePath = process.env.BOTMERGE_CHROME_PATH || [
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/usr/bin/chromium", "/usr/bin/google-chrome",
].find(existsSync);
const browser = await chromium.launch({ executablePath, headless: true });
const emit = (entry) => console.log(JSON.stringify(entry));
let stage = "sign-in";
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(45000);
  await page.goto(base);
  await page.getByLabel("Owner password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Your chatbots" }).waitFor();
  if (resume) {
    await page.getByText("Context acceptance", { exact: true }).click();
    await page.getByRole("heading", { name: "Context acceptance" }).waitFor();
  } else {
    stage = "source registration";
    await page.goto(base + "/#connections");
    await page.getByLabel("Verified website").selectOption(clinic);
    await page.getByLabel("Source identifier").fill("calendar");
    await page.getByLabel("API origin", { exact: true }).fill(clinic);
    const original = await page.request.get(clinic + "/openapi.json");
    await page.getByLabel("OpenAPI document").setInputFiles({
      name: "calendar.json", mimeType: "application/json", buffer: await original.body(),
    });
    await page.getByLabel("I have business authority").check();
    await page.getByRole("button", { name: "Register source" }).click();
    await page.getByText("Registered calendar.", { exact: true }).waitFor();
    stage = "onboarding";
    await page.goto(base + "/#new");
    await page.getByLabel("Chatbot name").fill("Context acceptance");
    await page.getByRole("combobox").selectOption(clinic);
    await page.getByLabel("Business description").fill("Visitors check appointment slot start times and tentative or confirmed status for a date. Reception also answers collection and opening-hours questions.");
    await page.getByLabel("Supporting documents").setInputFiles({
      name: "desk-policy.txt", mimeType: "text/plain", buffer: Buffer.from("Weekend collection closes at noon on Saturday."),
    });
    await page.getByLabel("calendar", { exact: true }).check();
    await page.getByLabel("I am authorized to onboard").check();
    await page.getByRole("button", { name: "Start onboarding" }).click();
  }
  if (!resume || !(await page.getByRole("link", { name: "Open embedded demo" }).isVisible())) {
    const review = page.getByRole("heading", { name: "Capability review" });
    await review.or(page.getByRole("button", { name: "Retry onboarding" })).first().waitFor();
    if (!(await review.isVisible())) throw Error();
    stage = "owner review";
    await page.getByRole("button", { name: "Preview draft passages" }).click();
    await page.getByText("Weekend collection closes at noon on Saturday.", { exact: false }).first().waitFor();
    const read = page.locator('article[data-path="/appointments"]').filter({ has: page.getByText("GET /appointments", { exact: true }) });
    const write = page.locator('article[data-path="/appointments"]').filter({ has: page.getByText("POST /appointments", { exact: true }) });
    const card = await read.innerText();
    const excluded = (await write.locator(".status").textContent()).trim().toLowerCase() === "excluded";
    const fields = await read.locator(".field-list code").allTextContents();
    emit({ stage, fields, required_day: /day/.test(card), excluded_write: excluded });
    if (!card.includes("day") || fields.sort().join(",") !== "slots[].start,slots[].status" || !excluded) throw Error();
    await read.getByRole("checkbox").check();
    await read.getByRole("button", { name: "Approve", exact: true }).click();
    await read.getByText("approved", { exact: true }).waitFor();
    await page.getByRole("button", { name: "Publish chatbot" }).click();
    await page.getByRole("link", { name: "Open embedded demo" }).waitFor();

  }

  async function viewer(label) {
    stage = label + " admission";
    await page.reload();
    const invite = await page.getByRole("link", { name: "Open embedded demo" }).getAttribute("href");
    const context = await browser.newContext();
    const host = await context.newPage();
    await host.goto(invite);
    const button = host.getByRole("button", { name: "Open chat" });
    await button.waitFor();
    const admission = host.waitForResponse(r => new URL(r.url()).pathname.endsWith("/sessions"));
    await button.click();
    const response = await admission;
    await response.finished();
    const request = response.request();
    const ms = Math.round(request.timing().responseEnd);
    emit({ stage, status: response.status(), ms });
    if (!response.ok()) throw Error();
    return { host, frame: host.frameLocator('iframe[title="Customer chat"]') };
  }

  async function ask({ host, frame }, label, question, kind, values, citation) {
    stage = label;
    await frame.getByLabel("Message").fill(question);
    const pending = host.waitForResponse(r => new URL(r.url()).pathname.endsWith("/messages"), { timeout: 45000 });
    await frame.getByRole("button", { name: "Send" }).click();
    const response = await pending;
    const body = await response.json();
    const citations = body.citations || [];
    const matched = values.every(v => body.answer?.toLowerCase().includes(v));
    const cited = citation.every(v => citations.some(c => c.includes(v)));
    const passed = response.ok() && body.kind === kind && matched && cited;
    emit({ case: label, status: response.status(), kind: body.kind, matched, cited, passed, ms: Math.round(response.request().timing().responseEnd) });
    if (!response.ok()) throw Error();
    if (!passed) process.exitCode = 1;
  }
  const tool = "calendar_availability";
  if (!replayPolicyCases) {
    const a = await viewer("cold");
    await ask(a, "explicit", "Which appointment slots are available on 2026-12-14?", "live", ["09:15", "14:30", "tentative", "confirmed"], [tool]);
    await ask(a, "changed", "And 2026-12-15?", "live", ["11:45", "confirmed"], [tool]);
    await ask(a, "inherited", "Repeat the first request.", "live", ["09:15", "14:30"], [tool]);
    await ask(a, "ambiguous", "Use one of those requests.", "clarify", [], []);
    await ask(a, "switch", "When does the reception desk open on weekdays?", "static", ["eight"], ["/hours"]);
  }
  const b = await viewer(replayPolicyCases ? "replay" : "warm");
  await ask(b, "combined", "Which appointment slots are available on 2026-12-15 and when does weekend collection close?", "combined", ["11:45", "noon"], [tool, "desk-policy.txt"]);
  await ask(b, "document", "When does weekend collection close?", "static", ["noon"], ["desk-policy.txt"]);
} catch {
  emit({ stopped_at: stage });
  process.exitCode = 1;
} finally { await browser.close(); }
