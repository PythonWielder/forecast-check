import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

// What the pipeline's own charts say about the same rows. FIXTURES can point at the full history instead of one year
const expected = JSON.parse(readFileSync(`${process.env.FIXTURES ?? "tests/fixtures"}/explore.json`, "utf8"));
const KEYS: Record<string, string> = {
  GFS: "openmeteo_gfs", MOS: "nws_mos", NWS: "nws_official",
  "Fort Wayne": "fort-wayne", "South Bend": "south-bend", Indianapolis: "indianapolis", Lafayette: "lafayette", Evansville: "evansville",
};
type Viewer = HTMLElement & { getView(): Promise<{ to_csv(): Promise<string> }>; save(): Promise<Record<string, unknown>>; restore(v: unknown): Promise<void>; flush(): Promise<void> };

async function open(page: Page, url = "/explore/") {
  await page.goto(url);
  await expect(page.locator("#explore[data-ready]")).toBeVisible({ timeout: 45_000 });
}
const parse = (csv: string) => csv.trim().split(/\r?\n/).map((l) => [...l.matchAll(/(?:^|,)(?:"([^"]*)"|([^,]*))/g)].map((m) => m[1] ?? m[2] ?? ""));
const table = async (page: Page) => parse(await page.locator("#viewer").evaluate(async (v) => (await (v as Viewer).getView()).to_csv()));
/** Averages by "row|source", as the pipeline files have them. The first row is the grand total. */
async function averages(page: Page) {
  const [head, ...rows] = await table(page), out: Record<string, number> = {};
  for (const row of rows.filter((r) => r[0] && r[0] !== "null"))
    row.slice(1).forEach((v, i) => {
      if (v && v !== "null") out[`${KEYS[row[0]!] ?? Number(row[0])}|${KEYS[head![i + 1]!.split("|")[0]!]}`] = Number(v);
    });
  return out;
}

test.describe.configure({ timeout: 90_000 });

test("every ready-made view matches the pipeline", async ({ page, baseURL }) => {
  const outside: string[] = [], problems: string[] = [];
  page.on("request", (r) => { if (!r.url().startsWith(baseURL!) && !/^(blob|data):/.test(r.url())) outside.push(r.url()); });
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  // Browsers send this notice when a layout takes one more frame to settle. Nothing is lost
  page.on("pageerror", (e) => { if (!e.message.includes("ResizeObserver loop")) problems.push(String(e)); });
  await open(page);
  for (const view of ["lead", "city", "month", "rain"]) {
    if (view !== "lead") await page.locator(`#presets input[value=${view}]`).check();
    const want = expected[view] as Record<string, number>;
    await expect(async () => {
      const got = await averages(page);
      expect(Object.keys(got).sort()).toEqual(Object.keys(want).sort());
      for (const [k, v] of Object.entries(want)) expect(Math.abs(got[k]! - v), `${view} ${k}: ${got[k]} and ${v}`).toBeLessThan(0.002);
    }).toPass({ timeout: 15_000 });
  }
  await page.locator("#presets input[value=worst]").check();
  await expect(async () => {
    const [head, ...rows] = await table(page), miss = head!.indexOf("miss");
    expect(miss).toBeGreaterThan(-1);
    expect(Number(rows[0]![miss])).toBeCloseTo(expected.worst, 1);
    expect(rows.every((r, i) => Number(r[miss]) >= 25 && (!i || Number(r[miss]) <= Number(rows[i - 1]![miss])))).toBe(true);
  }).toPass({ timeout: 15_000 });
  expect(outside).toEqual([]);
  expect(problems).toEqual([]);
});

test("the chart is really drawn, in the colors of the other pages, or shown as a table", async ({ page, browserName }) => {
  await open(page);
  const viewer = page.locator("#viewer");
  if ((await page.locator("#about").textContent())!.includes("Shown as a table")) {
    // Playwright's WebKit draws nothing. Firefox may only do this on a machine without WebGL, such as GitHub's
    const webgl = await page.evaluate(() => { try { return !!new OffscreenCanvas(1, 1).getContext("webgl2"); } catch { return false; } });
    expect(browserName === "webkit" || (browserName === "firefox" && !webgl)).toBe(true);
    expect(await viewer.evaluate(async (v) => (await (v as Viewer).save()).plugin)).toBe("Datagrid");
    return;
  }
  await expect(async () => {
    const picture = `data:image/png;base64,${(await viewer.screenshot()).toString("base64")}`;
    const found = await page.evaluate(async (src) => {
      const img = new Image();
      img.src = src;
      await img.decode();
      const c = document.createElement("canvas");
      [c.width, c.height] = [img.width, img.height];
      const g = c.getContext("2d")!;
      g.drawImage(img, 0, 0);
      const d = g.getImageData(0, 0, c.width, c.height).data;
      return [[37, 125, 224], [244, 114, 48], [107, 63, 160]].map((want) => {
        let n = 0;
        for (let i = 0; i < d.length; i += 4) if (want.every((v, k) => Math.abs(d[i + k]! - v) < 12)) n++;
        return n;
      });
    }, picture);
    for (const n of found) expect(n).toBeGreaterThan(300); // a legend swatch alone is about 100
  }).toPass({ timeout: 15_000 });
});

test("a view lives in the address", async ({ page }) => {
  await open(page, "/explore/?view=city");
  await expect(page.locator("#presets input[value=city]")).toBeChecked();
  await page.locator("#viewer").evaluate(async (v) => {
    await (v as Viewer).restore({ group_by: ["year"], split_by: [] });
    await (v as Viewer).flush();
  });
  await expect(page).toHaveURL(/#v=/);
  await expect(page.locator("#presets input:checked")).toHaveCount(0);
  const before = await table(page), link = page.url();
  await page.goto("about:blank");
  await open(page, link);
  expect(await table(page)).toEqual(before);
  await page.goto("about:blank");
  await open(page, "/explore/#v=broken");
  await expect(page.locator("#said")).toContainText("could not be opened");
  await expect(page.locator("#presets input[value=lead]")).toBeChecked();
});

test("SQL answers, explains errors and downloads", async ({ page }) => {
  await open(page);
  const status = page.locator("#sql-status"), run = page.locator("#run");
  const ask = async (sql: string) => { await page.locator("#sql").fill(sql); await run.click(); await expect(run).toBeEnabled(); };
  for (const [i, option] of (await page.locator("#examples option").allTextContents()).entries()) {
    await page.locator("#examples").selectOption(String(i));
    await run.click();
    await expect(status, option).toContainText(/^[\d,]+ rows? in/);
  }
  await page.locator("#examples").selectOption("0");
  await run.click();
  await expect(page.locator("#result tbody tr")).toHaveCount(42); // five cities and six leads, with every subtotal
  await ask("SELECT count(*) AS n, DATE '2026-01-02' AS d, 'a,b' AS t FROM forecasts");
  await expect(page.locator("#result tbody tr")).toHaveText(`${expected.rows}2026-01-02a,b`);
  const [file] = await Promise.all([page.waitForEvent("download"), page.locator("#sql-csv").click()]);
  expect(readFileSync(await file.path(), "utf8")).toBe(`n,d,t\r\n${expected.rows},2026-01-02,"a,b"\r\n`);
  await ask("SELECT * FROM forecasts");
  await expect(status).toContainText("Stopped at 50,000 rows");
  await expect(page.locator("#result tbody tr")).toHaveCount(200);
  await ask("SELECT nothing FROM forecasts");
  await expect(status).toContainText("nothing");
  await ask("SELECT * FROM 'https://example.com/x.parquet'");
  await expect(status).toContainText(/disabled|denied|permission/i);
  await ask("SELECT 1 AS one");
  await expect(status).toContainText("1 row in");
});

test("the view downloads as CSV", async ({ page }) => {
  await open(page, "/explore/?view=city");
  const [file] = await Promise.all([page.waitForEvent("download"), page.locator("#csv").click()]);
  expect(parse(readFileSync(await file.path(), "utf8"))).toHaveLength(7); // heading, total, five cities
});

test("fits the screen and passes accessibility checks", async ({ page, browserName }) => {
  test.skip(browserName !== "chromium");
  await open(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.locator("#run").click();
  await expect(page.locator("#result table")).toBeVisible();
  const { violations } = await new AxeBuilder({ page }).exclude("#viewer").analyze(); // the pivot table is another project's
  expect(violations).toEqual([]);
});

test("says so when it cannot load", async ({ page }) => {
  await page.route("**/explore.parquet", (r) => r.fulfill({ status: 500 }));
  await page.goto("/explore/");
  await expect(page.locator("#stale")).toContainText("could not load");
});

test("other pages never load the explorer", async ({ page }) => {
  const seen: string[] = [];
  page.on("request", (r) => seen.push(r.url()));
  for (const path of ["/", "/history/", "/accuracy/"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
  }
  expect(seen.filter((u) => /explore|packed|\.wasm|parquet/.test(u))).toEqual([]);
});
