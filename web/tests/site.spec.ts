import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

const live = JSON.parse(readFileSync("tests/fixtures/current.json", "utf8"));
const after = (hours: number) => new Date(Date.parse(live.generated_at) + hours * 3.6e6);

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (e) => { throw e; });
  await page.clock.setFixedTime(after(1));
});

for (const path of ["/", "/accuracy/"]) {
  test(`${path} is accessible and fits the screen`, async ({ page }, info) => {
    const blocked: string[] = [];
    page.on("console", (m) => { if (m.type() === "error") blocked.push(m.text()); });
    await page.goto(path);
    await expect(page.locator(path === "/" ? "#headline a" : "#by-lead svg[role=img]")).toBeVisible();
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
  await expect(page.locator("#latest")).toContainText("Fort Wayne");
  await page.getByRole("radio", { name: "Evansville" }).check({ force: true });
  await expect(page).toHaveURL(/city=evansville/);
  await page.reload();
  await expect(page.locator("#latest")).toContainText("Evansville");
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
