import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

const live = JSON.parse(readFileSync("tests/fixtures/current.json", "utf8"));
const after = (hours: number) => new Date(Date.parse(live.generated_at) + hours * 3.6e6);

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (e) => { throw e; });
  await page.clock.setFixedTime(after(1));
});

for (const path of ["/", "/history/", "/accuracy/", "/pipeline/"]) {
  test(`${path} is accessible and fits the screen`, async ({ page }, info) => {
    const blocked: string[] = [];
    page.on("console", (m) => { if (m.type() === "error") blocked.push(m.text()); });
    await page.goto(path);
    await expect(page.locator(path === "/" ? "#headline a" : path === "/history/" ? "#weeks figure >> nth=2" : path === "/pipeline/" ? ".calendar" : "#by-lead svg[role=img]")).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    expect(blocked).toEqual([]);
    expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: `test-results/${info.project.name}${path.replaceAll("/", "-")}.png`, fullPage: true });
  });
}

test("seven days are shown, and a city choice can be shared", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("#days li")).toHaveCount(7);
  await expect(page.locator("h1")).toHaveText("Fort Wayne weather");
  await page.getByRole("radio", { name: "Evansville" }).check({ force: true });
  await expect(page).toHaveURL(/city=evansville/);
  await page.reload();
  await expect(page.locator("h1")).toHaveText("Evansville weather");
  await expect(page.locator("#latest")).toContainText("CST");
});

test("old data says so instead of pretending to be current", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("#days li")).toHaveCount(7);
  await expect(page.locator("#stale")).toBeHidden();
  await page.clock.setFixedTime(after(5));
  await page.reload();
  await expect(page.locator("#stale")).toContainText("5 hours old");
});

test("an outage shows a message", async ({ page }) => {
  await page.route("**/live/current.json", (r) => r.abort());
  await page.goto("/");
  await expect(page.locator("#stale")).toContainText("could not be loaded");
});

test("the forecast still shows when accuracy data is missing", async ({ page }) => {
  await page.route("**/marts/**", (r) => r.abort());
  await page.goto("/");
  await expect(page.locator("#days li")).toHaveCount(7);
  await expect(page.locator("#stale")).toBeHidden();
});

test("chart, table and headline agree, by keyboard too", async ({ page }) => {
  await page.goto("/accuracy/?city=fort-wayne&variable=temp_min");
  await expect(page.locator("#takeaway")).toContainText("Fort Wayne, the GFS model typically misses the low");
  await page.locator("#by-lead svg[role=img]").focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.locator(".tip")).toContainText("2 days ahead");
  await page.getByText("Show as a table").click();
  await expect(page.locator("tbody tr")).toHaveCount(7);
  const cell = await page.locator("tbody tr").first().locator("td").first().innerText();
  await expect(page.locator("#takeaway")).toContainText(`${parseFloat(cell).toFixed(1)}° one day ahead`);
});

test("one slider reads every hourly chart, and matches the table", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".charts figure")).toHaveCount(4);
  await page.locator("#hour").focus();
  for (let i = 0; i < 3; i++) await page.keyboard.press("ArrowRight");
  const row = page.locator("#hourly tbody tr").nth(3);
  const shown = await page.locator(".charts .legend strong").allInnerTexts();
  await page.locator("#hourly summary").click();
  const cells = await row.locator("td").allInnerTexts();
  expect([shown[0], shown[1], shown[2]]).toEqual([cells[0], cells[1], cells[2]]);
  expect(shown[4]).toBe(`${cells[4]} mph`);
  expect([shown[5], shown[6]]).toEqual([cells[5], cells[6]]);
});

test("a snowstorm gets its own chart, and missing hours stay missing", async ({ page }, info) => {
  const storm = structuredClone(live), hourly = storm.cities["fort-wayne"].hourly;
  hourly.snow_in = hourly.snow_in.map((a: object, i: number) => ({ ...a, amount: [0, 0.4, 2.1, 3.5, 1][i] ?? 0 }));
  hourly.water_in = hourly.water_in.map((a: object, i: number) => ({ ...a, amount: [0, 0.04, 0.2, 0.31, 0.1][i] ?? 0 }));
  hourly.temp_f[6] = null;
  await page.route("**/live/current.json", (r) => r.fulfill({ json: storm }));
  await page.goto("/");
  await expect(page.locator(".charts figure")).toHaveCount(6);
  await expect(page.locator(".dry")).toHaveText("No measurable ice in the forecast through tomorrow night.");
  await page.locator("#hour").fill("5");
  await expect(page.locator(".charts .legend strong").first()).toHaveText("–");
  await page.screenshot({ path: `test-results/${info.project.name}-storm.png`, fullPage: true });
});

test("the daily forecast still shows when hourly data is missing", async ({ page }) => {
  const bare = structuredClone(live);
  delete bare.cities["fort-wayne"].hourly;
  await page.route("**/live/current.json", (r) => r.fulfill({ json: bare }));
  await page.goto("/");
  await expect(page.locator("#days li")).toHaveCount(7);
  await expect(page.locator("#hourly")).toBeHidden();
});

test("look back compares the same week across years, and can be shared", async ({ page }) => {
  await page.goto("/history/?date=2025-07-04");
  await expect(page.locator(".card h2")).toHaveText(["2025", "2024", "2023"]);
  const observed = JSON.parse(readFileSync("tests/fixtures/observed.json", "utf8"));
  const index = (iso: string) => (Date.parse(iso) - Date.parse(observed.start)) / 8.64e7;
  const week = observed.high.slice(index("2024-07-01"), index("2024-07-01") + 7);
  const mean = Math.round(week.reduce((a: number, b: number) => a + b) / 7);
  await expect(page.locator(".card").nth(1).locator(".temp").first()).toContainText(`${mean}°`);
  await page.getByRole("button", { name: "Week before" }).click();
  await expect(page).toHaveURL(/date=2025-06-27/);
  await page.locator("#date").fill("2024-02-29");
  await expect(page.locator(".card h2")).toHaveText(["2024", "2023", "2022"]);
});

test("look back opens on this week and says when records are not in yet", async ({ page }) => {
  await page.goto("/history/");
  await expect(page.locator(".card h2")).toHaveText(["2026", "2025", "2024"]);
  await expect(page.locator(".card").first()).toContainText("No official records yet");
});

test("a track record needs 30 checked forecasts, and never borrows another city's", async ({ page }) => {
  await page.goto("/");
  const records = page.locator("#days .record");
  await expect(records.nth(1)).toHaveText("Typical miss this far ahead: high 2.0°");
  await expect(records.first()).toHaveText("Track record: still collecting (12 of 30)"); // today: only tonight's low is a day ahead
  await page.getByRole("radio", { name: "South Bend" }).check({ force: true });
  await expect(records.nth(1)).toHaveText("Track record: still collecting (0 of 30)");
});

test("the accuracy chart names every line without overlap", async ({ page }) => {
  await page.goto("/accuracy/");
  await expect(page.locator("#by-lead svg[role=img]")).toBeVisible();
  const names = page.locator(".plot text.name"), legend = page.locator(".plot .legend span");
  const shown = (await names.count()) ? names : legend;
  await expect(shown).toHaveCount(4);
  if (shown === names) {
    const ys = (await names.evaluateAll((all) => all.map((e) => Number(e.getAttribute("y"))))).sort((a, b) => a - b);
    for (let i = 1; i < ys.length; i++) expect(ys[i]! - ys[i - 1]!).toBeGreaterThanOrEqual(17.9);
  }
});

const pipeline = JSON.parse(readFileSync("tests/fixtures/pipeline.json", "utf8"));
test("the pipeline page explains each day", async ({ page }) => {
  await page.goto("/pipeline/");
  await expect(page.locator("h1")).toHaveText("Every part of the pipeline is working");
  await expect(page.locator(".calendar li")).toHaveCount(45);
  const cut = await page.locator("table").evaluateAll((all) => all.filter((t) => t.scrollWidth > t.parentElement!.clientWidth).length);
  expect(cut, "tables wider than the page").toBe(0);
  await page.locator(".day.missed").focus();
  await expect(page.locator("#day-note")).toContainText("missed. No run.");
  await expect(page.getByText("41 good, 3 partial and 1 missed")).toBeVisible();
});

test("the pipeline page cannot look healthy when it is not", async ({ page }) => {
  const broken = structuredClone(pipeline);
  broken.parts[2].last_good = new Date(Date.parse(broken.generated_at) - 4 * 8.64e7).toISOString();
  await page.route("**/live/pipeline.json", (r) => r.fulfill({ json: broken }));
  await page.goto("/pipeline/");
  await expect(page.locator("h1")).toHaveText("GFS model is behind");
  await page.clock.setFixedTime(after(72)); // and if the health job itself stops
  await page.reload();
  await expect(page.locator("#stale")).toContainText("This status is 3 days old");
});
