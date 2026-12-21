// README screenshots, from the built site and its sample data: npm run build && node shots.mjs
import { chromium } from "@playwright/test";
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
const server = spawn(process.execPath, ["serve.mjs"]);
await new Promise((r) => server.stdout.once("data", r));
const browser = await chromium.launch();
const taken = new Date(JSON.parse(readFileSync("tests/fixtures/current.json", "utf8")).generated_at);
for (const [name, path, ready] of [["now", "/", ".charts figure"], ["look-back", "/history/", "#weeks figure"], ["accuracy", "/accuracy/", "#by-lead svg"], ["explore", "/explore/", "#explore[data-ready]"]]) {
  const page = await browser.newPage({ viewport: { width: 1120, height: 1180 } });
  if (name !== "explore") await page.clock.setFixedTime(taken); // its libraries need a running clock
  await page.goto("http://localhost:4173" + path);
  await page.locator(ready).first().waitFor();
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: `../docs/img/${name}.png` });
}
await browser.close();
server.kill();
