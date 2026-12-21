import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

const live = JSON.parse(readFileSync("tests/fixtures/current.json", "utf8"));
const after = (hours: number) => new Date(Date.parse(live.generated_at) + hours * 3.6e6);

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (e) => { throw e; });
  await page.clock.setFixedTime(after(1));
});

for (const path of ["/", "/history/", "/history/?view=day&date=2022-12-23", "/accuracy/", "/pipeline/"]) {
  test(`${path} is accessible and fits the screen`, async ({ page }, info) => {
    const blocked: string[] = [];
    page.on("console", (m) => { if (m.type() === "error") blocked.push(m.text()); });
    await page.goto(path);
    await expect(page.locator(path === "/" ? "#headline a" : path === "/history/" ? "#weeks figure >> nth=2" : path.startsWith("/history/") ? ".misses >> nth=1" : path === "/pipeline/" ? ".calendar" : "#by-lead svg[role=img]")).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    expect(blocked).toEqual([]);
    expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: `test-results/${info.project.name}${path.replaceAll(/[^a-z]+/g, "-")}.png`, fullPage: true });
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
  await expect(page.locator("#by-lead tbody tr")).toHaveCount(7);
  const cell = await page.locator("#by-lead tbody tr").first().locator("td").first().innerText();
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

test("a dry day before a wet night is never called dry", async ({ page }) => {
  const wet = structuredClone(live), city = wet.cities["fort-wayne"], hourly = city.hourly;
  const night = city.forecast.periods.find((p: { name: string }) => p.name === "Monday Night");
  night.rain_chance = 98;
  // Rain only after midnight, once the charts have ended: 1 to 7 AM Eastern
  hourly.water_in = hourly.water_in.map((a: { start: string }) => ({ ...a, amount: a.start.startsWith("2026-12-22T06") ? 0.2 : 0 }));
  await page.route("**/live/current.json", (r) => r.fulfill({ json: wet }));
  await page.goto("/");
  await expect(page.locator(".dry")).toHaveText("After midnight tomorrow night: about 0.2″ of rain or melted snow by 7 AM Tuesday. No measurable snow or ice in the forecast through tomorrow night.");
  await expect(page.locator(".card", { hasText: "Tomorrow" })).toContainText("1% by day, 98% at night");

  // The same night with its amounts missing: unknown is not zero
  hourly.water_in = hourly.water_in.filter((a: { start: string }) => a.start < "2026-12-22T06");
  await page.reload();
  await expect(page.locator(".dry")).toHaveText("No measurable snow or ice in the forecast through tomorrow night. The forecast does not give amounts of rain all the way through tomorrow night yet.");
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

test("the pipeline page follows the hourly job and the newest results", async ({ page }) => {
  // Status written this morning; the forecast has been refreshed every hour since
  const fresh = structuredClone(live);
  for (const c of Object.values<any>(fresh.cities)) c.forecast.updated_at = after(19).toISOString();
  await page.route("**/live/current.json", (r) => r.fulfill({ json: fresh }));
  await page.clock.setFixedTime(after(19.5));
  await page.goto("/pipeline/");
  const hourly = page.locator("tr", { hasText: "The hourly official forecast" });
  await expect(hourly).toContainText("under an hour ago");
  await expect(page.locator("h1")).toHaveText("Every part of the pipeline is working");
  await expect(page.locator("tr", { hasText: "National Weather Service" })).toContainText("248,659");
  await expect(page.locator("#status")).not.toContainText("joins once");

  // One city stuck since this morning is enough to say so
  fresh.cities.evansville.forecast.updated_at = after(1).toISOString();
  await page.reload();
  await expect(hourly).toContainText("18 hours ago");
  await expect(page.locator("h1")).toHaveText("The hourly official forecast is behind");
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

const days = JSON.parse(readFileSync("tests/fixtures/days_2022.json", "utf8"));
const forecast = (source: string, part: string, date: string, lead: number) => days.sources[source][part][((Date.parse(date) - Date.parse(days.start)) / 8.64e7) * 7 + lead - 1];
test("a past day shows what was forecast 7 to 1 days ahead, and what happened", async ({ page }) => {
  await page.goto("/history/?view=day&date=2022-12-23");
  await expect(page.locator("h1")).toContainText("Fort Wayne reached -2° on December 23, 2022");
  const cells = await page.locator("#weeks tbody tr", { hasText: "High: GFS" }).locator("td").allInnerTexts();
  expect(cells).toEqual([...[7, 6, 5, 4, 3, 2, 1].map((n) => `${Math.round(forecast("openmeteo_gfs", "high", "2022-12-23", n))}°`), "-2°"]);
  await page.getByRole("button", { name: "Day before" }).click();
  await expect(page).toHaveURL(/date=2022-12-22/);
  await expect(page.locator("h1")).toContainText("December 22, 2022");
});

test("past forecasts open on the latest day with results, and gaps are explained", async ({ page }) => {
  await page.goto("/history/?view=day");
  await expect(page.locator("h1")).toContainText(/reached .* on December (18|19), 2026/);
  await page.locator("#date").fill("2015-05-01");
  await expect(page.locator("#weeks")).toContainText("Past forecasts start on March 24, 2021");
});

test("each of the biggest misses opens its own day", async ({ page }) => {
  await page.goto("/history/?view=day&date=2022-12-22");
  const link = page.locator('.misses a[href*="date=2022"]').first(), text = await link.innerText();
  await link.click();
  await expect(page.locator("h1")).toContainText(text);
});

test("the other accuracy charts follow the choices, and headlines match the data", async ({ page }) => {
  const charts = JSON.parse(readFileSync("tests/fixtures/charts.json", "utf8"));
  await page.goto("/accuracy/?city=evansville&variable=temp_max");
  await expect(page.locator("#more figure")).toHaveCount(3);
  const rows = charts.rain.filter((r: { city_key: string; chance: number }) => r.city_key === "evansville" && r.chance === 30);
  const wet = (100 * rows.reduce((t: number, r: { sum_observed: number }) => t + r.sum_observed, 0)) / rows.reduce((t: number, r: { n: number }) => t + r.n, 0);
  await expect(page.locator("#more")).toContainText(`When MOS says 30%, it rains ${Math.round(wet)}% of the time`);
  await page.getByText("Lean by month as a table").click();
  await expect(page.locator("#more table").first().locator("tbody tr")).toHaveCount(12);
});

test("people against models stays hidden until days 1 to 5 have 100 matched cases", async ({ page }) => {
  const charts = JSON.parse(readFileSync("tests/fixtures/charts.json", "utf8"));
  const official = (n: number) => ["nws_official", "nws_mos", "openmeteo_gfs"].flatMap((source_key, i) => [1, 2, 3, 4, 5, 6, 7].map((lead_days) => {
    const count = lead_days === 5 ? n : lead_days === 7 ? 20 : 200;
    return { city_key: "fort-wayne", variable_key: "temp_max", source_key, lead_days, n: count, sum_error: 0, sum_abs_error: count * (2 + i * 0.5), sum_sq_error: 0, first_date: "2026-12-20", last_date: "2027-07-01" };
  }));
  for (const [n, shown] of [[0, false], [99, false], [100, true]] as const) {
    await page.unroute("**/charts.json");
    await page.route("**/charts.json", (r) => r.fulfill({ json: { ...charts, official: n ? official(n) : [] } }));
    await page.goto("/accuracy/");
    await expect(page.locator("#more figure").first()).toBeVisible();
    await expect(page.locator("#people")).toBeVisible({ visible: shown });
  }
  await expect(page.locator("#people")).toContainText("people beat the GFS model on the high by 1.0°");
  await page.locator("#people summary").click();
  await expect(page.locator("#people tbody tr").last().locator("td").first()).toHaveText("–"); // day 7 has only 20 cases
});

test("accuracy still works when the newer charts are missing", async ({ page }) => {
  await page.route("**/marts/v1/charts.json", (r) => r.abort());
  await page.goto("/accuracy/");
  await expect(page.locator("#by-lead svg[role=img]")).toBeVisible();
  await expect(page.locator("#more figure")).toHaveCount(1);
});

for (const path of ["/", "/history/", "/history/?view=day&date=2022-12-23", "/accuracy/"]) {
  test(`${path} does not jump while it loads`, async ({ page }) => {
    await page.addInitScript(() => {
      (window as any).moved = 0;
      new PerformanceObserver((list) => { for (const e of list.getEntries() as any[]) if (!e.hadRecentInput) (window as any).moved += e.value; }).observe({ type: "layout-shift", buffered: true });
    });
    await page.route("**/marts/**", async (r) => { await new Promise((done) => setTimeout(done, 150)); await r.continue(); });
    await page.goto(path);
    await expect(page.locator(".loading")).toHaveCount(0);
    await page.waitForTimeout(700);
    expect(await page.evaluate(() => (window as any).moved)).toBeLessThan(0.1);
  });
}
