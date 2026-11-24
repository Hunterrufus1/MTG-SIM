// Browser smoke test at desktop width and at 375 px (phone), against a running web + API + worker.
//   node e2e/smoke.mjs --base http://127.0.0.1:3000 --outbox ../storage/outbox [--share TOKEN] [--shots DIR]
// Signs in by magic link (read from the API's email outbox), adds two decks, starts and cancels a run,
// opens a shared report, and fails if any page scrolls sideways.
import { chromium } from "playwright";
import { readFileSync, readdirSync, mkdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, a, i, all) => (a.startsWith("--") ? [...acc, [a.slice(2), all[i + 1]]] : acc), []),
);
const BASE = args.base ?? "http://127.0.0.1:3000";
const OUTBOX = args.outbox ?? "storage/outbox";
const SHOTS = args.shots;
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

function linkFor(email, after) {
  for (let i = 0; i < 60; i++) {
    const files = readdirSync(OUTBOX).filter((f) => f.endsWith(".json")).sort().reverse();
    for (const f of files) {
      if (Number(f.slice(0, -5)) / 1e6 < after) break;
      const m = JSON.parse(readFileSync(join(OUTBOX, f), "utf8"));
      if (m.to === email) return m.text.match(/https?:\/\/\S+/)[0];
    }
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 500);
  }
  throw new Error(`no sign-in email for ${email}`);
}

async function noSideScroll(page, label) {
  const [sw, iw] = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  if (sw > iw + 1) throw new Error(`${label}: page scrolls sideways (${sw} > ${iw})`);
}

async function shot(page, name) {
  if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage: true });
}

async function run(label, viewport) {
  const browser = await chromium.launch();
  const page = await (await browser.newContext({ viewport, deviceScaleFactor: 1 })).newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const email = `e2e-${label}-${Date.now()}@example.com`;

  await page.goto(BASE);
  await page.getByRole("heading", { name: "Simulate your Commander pod" }).waitFor();
  await noSideScroll(page, `${label} home`);
  await shot(page, `${label}-home`);

  await page.goto(`${BASE}/signin`);
  const t0 = Date.now();
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Email me a link" }).click();
  await page.getByText("Check").waitFor();
  const link = linkFor(email, t0 - 1000).replace(/^https?:\/\/[^/]+/, BASE);
  await page.goto(link);
  await page.waitForURL("**/decks");
  await page.getByRole("heading", { name: "Your decks" }).waitFor();

  for (const name of ["elves", "dragons"]) {
    await page.getByLabel("Name (optional)").fill(name);
    await page.getByLabel("Decklist").fill(readFileSync(join(ROOT, "data", "decks", `${name}.txt`), "utf8"));
    await page.getByRole("button", { name: "Save deck" }).click();
    await page.getByRole("link", { name }).waitFor();
  }
  await noSideScroll(page, `${label} decks`);
  await shot(page, `${label}-decks`);

  await page.goto(`${BASE}/runs/new`);
  await shot(page, `${label}-new-run-loaded`);
  await page.getByRole("radio", { name: "1v1" }).click();
  await page.getByLabel("Deck 1 (first seat in game 1)").selectOption({ label: "elves" });
  await page.getByLabel("Deck 2").selectOption({ label: "dragons" });
  await page.getByRole("radio", { name: /^10 games/ }).click();
  await noSideScroll(page, `${label} new run`);
  await shot(page, `${label}-new-run`);
  await page.getByRole("button", { name: "Start 10 games" }).click();
  await page.waitForURL(/\/runs\/\d+$/);
  await page.getByRole("button", { name: "Cancel run" }).waitFor();
  await noSideScroll(page, `${label} run progress`);
  await shot(page, `${label}-run`);
  await page.getByRole("button", { name: "Cancel run" }).click();
  // the page waits 5 s, then asks to confirm if the games are still acting
  const confirm = page.getByRole("button", { name: "Yes, cancel the run" });
  const stopping = page.getByText(/Stopping the games in progress|cancelled/i).first();
  await confirm.or(stopping).first().waitFor({ timeout: 30000 });
  if (await confirm.isVisible()) {
    await noSideScroll(page, `${label} cancel confirm`);
    await confirm.click();
  }
  await stopping.waitFor();

  await page.goto(`${BASE}/runs`);
  await page.getByText("elves vs dragons").first().waitFor();
  await noSideScroll(page, `${label} my runs`);

  if (args.share) {
    await page.goto(`${BASE}/share/${args.share}`);
    await page.getByRole("heading", { name: "Win rate", exact: true }).waitFor();
    await noSideScroll(page, `${label} report`);
    await shot(page, `${label}-report`);
  }
  await browser.close();
  if (errors.length) throw new Error(`${label}: page errors: ${errors.join("; ")}`);
  console.log(`ok ${label}`);
}

await run("desktop", { width: 1280, height: 900 });
await run("phone", { width: 375, height: 812 });
