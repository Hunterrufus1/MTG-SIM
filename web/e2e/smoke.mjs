// Browser smoke test at desktop width and at 375 px (phone), against a running app (`mtgsim app --window none`).
//   node e2e/smoke.mjs --base http://127.0.0.1:8765 [--report RUN_ID] [--shots DIR]
// Adds two decks, starts and cancels a run, opens Settings and (with --report) a finished run's report,
// and fails if any page scrolls sideways.
import { chromium } from "playwright";
import { readFileSync, mkdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, a, i, all) => (a.startsWith("--") ? [...acc, [a.slice(2), all[i + 1]]] : acc), []),
);
const BASE = args.base ?? "http://127.0.0.1:8765";
const SHOTS = args.shots;
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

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
  const stamp = Date.now();

  await page.goto(BASE);
  await page.getByRole("heading", { name: "Simulate your Commander pod" }).waitFor();
  await noSideScroll(page, `${label} home`);
  await shot(page, `${label}-home`);

  await page.goto(`${BASE}/decks/`);
  await page.getByRole("heading", { name: "Your decks" }).waitFor();

  for (const deck of ["elves", "dragons"]) {
    const name = `${deck}-${label}-${stamp}`;
    await page.getByLabel("Name (optional)").fill(name);
    await page.getByLabel("Decklist").fill(readFileSync(join(ROOT, "data", "decks", `${deck}.txt`), "utf8"));
    await page.getByRole("button", { name: "Save deck" }).click();
    await page.getByRole("link", { name }).waitFor();
  }
  await noSideScroll(page, `${label} decks`);
  await shot(page, `${label}-decks`);

  await page.goto(`${BASE}/runs/new/`);
  await shot(page, `${label}-new-run-loaded`);
  await page.getByRole("radio", { name: "1v1" }).click();
  await page.getByLabel("Deck 1 (first seat in game 1)").selectOption({ label: `elves-${label}-${stamp}` });
  await page.getByLabel("Deck 2").selectOption({ label: `dragons-${label}-${stamp}` });
  // any number of games, and a time limit
  await page.getByRole("radio", { name: /^Your own number/ }).click();
  await page.getByLabel("Number of games").fill("0");
  await page.getByText(/^Type a whole number from 1 to/).waitFor();
  if (await page.getByRole("button", { name: "Start", exact: true }).isEnabled())
    throw new Error(`${label}: a run of 0 games can be started`);
  await page.getByLabel("Number of games").fill("2,500");
  await page.getByRole("button", { name: "Start 2,500 games" }).waitFor();
  await noSideScroll(page, `${label} new run, own number`);
  await shot(page, `${label}-new-run-custom`);
  await page.getByRole("radio", { name: /^Time limit/ }).click();
  await page.getByLabel("Play for").fill("1.5");
  await page.getByLabel("Unit").selectOption("hours");
  await page.getByRole("button", { name: "Play for 1 h 30 min" }).waitFor();
  await noSideScroll(page, `${label} new run, time limit`);
  await shot(page, `${label}-new-run-time`);
  await page.getByRole("radio", { name: /^10 games/ }).click();
  await noSideScroll(page, `${label} new run`);
  await shot(page, `${label}-new-run`);
  await page.getByRole("button", { name: "Start 10 games" }).click();
  await page.waitForURL(/\/runs\/view\/?\?id=\d+$/);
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

  await page.goto(`${BASE}/runs/`);
  await page.getByText(`elves-${label}-${stamp} vs dragons-${label}-${stamp}`).first().waitFor();
  await noSideScroll(page, `${label} my runs`);

  await page.goto(`${BASE}/settings/`);
  await page.getByRole("heading", { name: "Games at once" }).waitFor();
  await noSideScroll(page, `${label} settings`);
  await shot(page, `${label}-settings`);

  if (args.report) {
    await page.goto(`${BASE}/runs/view/?id=${args.report}`);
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
