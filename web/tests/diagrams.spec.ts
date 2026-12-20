import { expect, test } from "@playwright/test";
import { readFileSync, readdirSync } from "node:fs";

test("every Mermaid diagram in the docs draws", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "once is enough");
  const files = ["../README.md", ...readdirSync("../docs").filter((f) => f.endsWith(".md")).map((f) => `../docs/${f}`)];
  const diagrams = files.flatMap((f) => [...readFileSync(f, "utf8").matchAll(/```mermaid\r?\n([\s\S]*?)```/g)].map((m) => m[1]!));
  expect(diagrams.length).toBeGreaterThan(4);
  await page.setContent("<main></main>");
  await page.addScriptTag({ path: "node_modules/mermaid/dist/mermaid.min.js" });
  const errors = await page.evaluate(async (all) => {
    const m = (window as any).mermaid, bad: string[] = [];
    m.initialize({ startOnLoad: false });
    for (const [i, d] of all.entries()) {
      try { document.querySelector("main")!.insertAdjacentHTML("beforeend", (await m.render(`d${i}`, d)).svg); } catch (e) { bad.push(`${i}: ${e}`); }
    }
    return bad;
  }, diagrams);
  expect(errors).toEqual([]);
  await page.screenshot({ path: "test-results/diagrams.png", fullPage: true });
});
