// The Explore page. DuckDB holds the fact rows in the visitor's browser and answers both the pivot table and the SQL box.
import { AsyncDuckDB, VoidLogger, type AsyncDuckDBConnection } from "@duckdb/duckdb-wasm";
import perspective from "@perspective-dev/client";
import { DuckDBHandler } from "@perspective-dev/client/virtual_servers/duckdb";
import viewers from "@perspective-dev/viewer";
import "@perspective-dev/viewer-charts";
import "@perspective-dev/viewer-datagrid";
import { CITIES, fileUrl } from "./data";
import { byId, h } from "./dom";
import { EXAMPLES, KEPT, PRESETS, type View } from "./presets";

declare const FILES: { client: string; viewer: string; duckdb: string; worker: string; extensions: string; duckdbSize: number };

const names = (column: string, pairs: [string, string][]) => `CASE ${column} ${pairs.map(([k, v]) => `WHEN '${k}' THEN '${v}'`).join(" ")} END`;
// Short, so they fit a table heading and are quick to type
const SOURCES: [string, string][] = [["openmeteo_gfs", "GFS"], ["nws_mos", "MOS"], ["nws_official", "NWS"], ["climatology", "Normal"], ["persistence", "Repeat"]];
// Rain is in percent, so its misses are in percentage points and it "happened" at 0 or 100
const FORECASTS = `
  CREATE TABLE stored AS SELECT
    ${names("source_key", SOURCES)} AS source, ${names("city_key", CITIES)} AS city,
    CASE variable_key WHEN 'temp_max' THEN 'High' WHEN 'temp_min' THEN 'Low' ELSE 'Rain chance, ' || period END AS measure,
    target_date AS date, lead_days::INTEGER AS days_ahead,
    (CASE variable_key WHEN 'precip_prob' THEN round(forecast * 100) ELSE round(forecast::DOUBLE, 2) END)::DOUBLE AS forecast,
    (CASE variable_key WHEN 'precip_prob' THEN actual * 100 ELSE round(actual::DOUBLE, 2) END)::DOUBLE AS actual, common AS all_sources
  FROM 'explore.parquet';
  CREATE VIEW forecasts AS SELECT source, city, measure, date, year(date)::INTEGER AS year, month(date)::INTEGER AS month, days_ahead, forecast, actual,
    forecast - actual AS error, abs(forecast - actual) AS miss, (forecast - actual) ** 2 AS squared_error, all_sources FROM stored;`;

const progress = byId("progress") as HTMLProgressElement, status = byId("load-status");
function step(done: number, text: string) {
  progress.value = done;
  if (status.textContent !== text) status.textContent = text;
}

async function database() {
  const data = fileUrl("explore.parquet").then(async (url) => {
    if (!url) throw new Error("explore.parquet is not published");
    const r = await fetch(url);
    if (!r.ok) throw new Error(`explore.parquet: ${r.status}`);
    return new Uint8Array(await r.arrayBuffer());
  });
  data.catch(() => {}); // reported where it is awaited
  const db = new AsyncDuckDB(new VoidLogger(), new Worker(FILES.worker));
  await db.instantiate(new URL(FILES.duckdb, location.href).href, null, (p) => step(5 + 65 * Math.min(1, p.bytesLoaded / FILES.duckdbSize), "Loading the database (about 10 MB, kept for next time)…"));
  await db.open({ query: { castBigIntToDouble: true, castDecimalToDouble: true } });
  step(75, "Loading the forecasts…");
  await db.registerFileBuffer("explore.parquet", await data);
  const main = await db.connect();
  await main.query(`SET custom_extension_repository = '${new URL(FILES.extensions, location.href).href}'`);
  await main.query(FORECASTS);
  await db.dropFile("explore.parquet");
  // From here on no query, typed or shared, can reach another site
  await main.query("SET enable_external_access = false; SET lock_configuration = true");
  return { main, sql: await db.connect() };
}

type Viewer = HTMLElement & {
  load(client: unknown): Promise<void>; restore(view: View & Record<string, unknown>): Promise<void>; save(): Promise<View>; flush(): Promise<void>;
  getView(): Promise<{ to_csv(): Promise<string> }>;
};

const kept = (view: View) => Object.fromEntries(KEPT.map((k) => [k, view[k]]));

function download(name: string, text: string) {
  const link = h("a", { href: URL.createObjectURL(new Blob([text], { type: "text/csv" })), download: name });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}
const say = (text: string) => { byId("said").textContent = text; };

/** Some browsers accept the chart, report no error and draw nothing. So look for colored lines in the picture itself. */
async function drew(viewer: HTMLElement) {
  for (let i = 0; i < 40; i++) {
    const chart = [...viewer.querySelectorAll("*")].find((e) => e.tagName.startsWith("PERSPECTIVE-VIEWER-CHARTS"));
    const canvas = (chart?.shadowRoot ?? chart)?.querySelector<HTMLCanvasElement>(".webgl-canvas");
    const pixels = canvas?.width && canvas.height ? canvas.getContext("2d")?.getImageData(0, 0, canvas.width, canvas.height).data : null;
    for (let p = 0; pixels && p < pixels.length; p += 4) if (pixels[p + 3]! > 200 && Math.max(pixels[p]!, pixels[p + 1]!, pixels[p + 2]!) - Math.min(pixels[p]!, pixels[p + 1]!, pixels[p + 2]!) > 60) return true;
    await new Promise((r) => setTimeout(r, 75));
  }
  return false;
}

async function explorer(main: AsyncDuckDBConnection) {
  const port = await perspective.createMessageHandler(new DuckDBHandler(main as never));
  const client = await perspective.worker(port as never);
  const viewer = byId("viewer") as unknown as Viewer, buttons = [...document.querySelectorAll<HTMLInputElement>("#presets input")];
  const roomy = matchMedia("(min-width: 64rem)").matches;
  let usual = "", busy = false, draws = true, checked = false;
  // This way of drawing leaves a picture the page can read back
  (customElements.get("perspective-viewer-charts-y-line") as unknown as { setBlitMode(mode: "blit"): void }).setBlitMode("blit");

  const show = async (view: View) => {
    busy = true;
    try {
      await viewer.restore({ group_rollup_mode: "flat", split_rollup_mode: "flat", filter_op: "and", expressions: {}, split_by: [], sort: [], filter: [], plugin_config: {}, columns_config: {}, ...view, ...(draws ? {} : { plugin: "Datagrid" }), table: "memory.forecasts", settings: roomy });
      await viewer.flush();
    } finally {
      busy = false;
    }
  };
  const preset = async (key: string): Promise<void> => {
    const p = PRESETS[key]!;
    buttons.forEach((b) => (b.checked = b.value === key));
    byId("about").textContent = p.about + (draws || p.view.plugin === "Datagrid" ? "" : " Shown as a table, because this browser cannot draw the chart.");
    await show({ ...p.view, title: p.name });
    if (!checked && p.view.plugin !== "Datagrid") {
      checked = true;
      if (!(draws = await drew(viewer))) return preset(key);
    }
    usual = JSON.stringify(kept(await viewer.save()));
  };
  const address = (view: string, custom = "") => {
    const url = new URL(location.href);
    if (view) url.searchParams.set("view", view); else url.searchParams.delete("view");
    url.hash = custom;
    history.replaceState(null, "", url);
  };
  const custom = () => {
    buttons.forEach((b) => (b.checked = false));
    byId("about").textContent = "Your own view. The link in the address bar opens it again." + (draws ? "" : " This browser cannot draw the charts, so use the Datagrid.");
  };

  await viewer.load(client);
  const asked = new URLSearchParams(location.search).get("view"), shared = /^#v=(.+)/.exec(location.hash);
  const first = asked && Object.hasOwn(PRESETS, asked) ? asked : Object.keys(PRESETS)[0]!;
  await preset(first);
  if (shared) {
    try {
      await show({ ...(kept(JSON.parse(decodeURIComponent(shared[1]!))) as View), title: "Shared view" });
      custom();
    } catch (error) {
      console.error(error);
      say("That shared view could not be opened, so here is a ready-made one.");
      address(first);
      await preset(first);
    }
  }
  viewer.addEventListener("perspective-config-update", async () => {
    if (busy) return;
    const now = JSON.stringify(kept(await viewer.save()));
    if (busy || now === usual) return;
    custom();
    address("", "v=" + encodeURIComponent(now));
  });
  buttons.forEach((b) => b.addEventListener("change", async () => {
    address(b.value);
    say("");
    await preset(b.value).catch(failed);
  }));
  byId("copy").addEventListener("click", () => navigator.clipboard.writeText(location.href).then(() => say("Link copied."), () => say("Copy the link from the address bar.")));
  byId("csv").addEventListener("click", async () => {
    say("Preparing the file…");
    try {
      download("forecast-check.csv", await (await viewer.getView()).to_csv());
      say("Downloaded.");
    } catch (error) {
      console.error(error);
      say("The file could not be made. Try a view with fewer rows.");
    }
  });
}

const MOST = 50_000, SHOWN = 200;
type Cell = string | number | boolean | null;
/** Dates and times arrive as milliseconds, and lists as objects. */
function plain(value: unknown, type: string): Cell {
  if (value === null || value === undefined) return null;
  if (typeof value === "number" && type.startsWith("Date")) return new Date(value).toISOString().slice(0, 10);
  if (typeof value === "number" && type.startsWith("Timestamp")) return new Date(value).toISOString().replace("T", " ").slice(0, 19);
  if (typeof value === "number" || typeof value === "boolean") return value;
  return String(value);
}
const quoted = (v: Cell) => (v === null ? "" : /[",\r\n]/.test(String(v)) ? `"${String(v).replaceAll('"', '""')}"` : String(v));

function sqlBox(db: AsyncDuckDBConnection) {
  const box = byId("sql") as HTMLTextAreaElement, run = byId("run") as HTMLButtonElement, save = byId("sql-csv") as HTMLButtonElement;
  const result = byId("result"), message = byId("sql-status"), examples = byId("examples") as HTMLSelectElement;
  let columns: string[] = [], rows: Cell[][] = [];
  EXAMPLES.forEach(([name], i) => examples.append(h("option", { value: String(i) }, name)));
  const pick = () => { box.value = EXAMPLES[Number(examples.value)]![1]; };
  examples.addEventListener("change", pick);
  // A shared query waits in the box until the visitor runs it
  const asked = new URLSearchParams(location.search).get("sql");
  if (asked) box.value = asked; else pick();

  async function go() {
    run.disabled = save.disabled = true;
    message.textContent = "Running…";
    const began = performance.now();
    try {
      rows = [];
      let more = false;
      const reader = await db.send(box.value);
      await reader.open();
      const types = reader.schema.fields.map((f) => String(f.type));
      columns = reader.schema.fields.map((f) => String(f.name));
      for await (const batch of reader) {
        const vectors = columns.map((_, i) => batch.getChildAt(i));
        for (let r = 0; r < batch.numRows; r++) {
          if ((more = rows.length >= MOST)) break;
          rows.push(vectors.map((v, i) => plain(v?.get(r), types[i]!)));
        }
        if (more) break;
      }
      if (more) await db.cancelSent();
      const count = rows.length.toLocaleString("en-US"), took = ((performance.now() - began) / 1000).toFixed(1);
      message.textContent = `${more ? `Stopped at ${count} rows` : `${count} ${rows.length === 1 ? "row" : "rows"}`} in ${took} seconds.${rows.length > SHOWN ? ` The first ${SHOWN} are below; the download has ${more ? `those ${count}` : "them all"}.` : ""}`;
      const number = columns.map((_, i) => rows.some((r) => typeof r[i] === "number"));
      const cell = (v: Cell) => (v === null ? "–" : typeof v === "number" && !Number.isInteger(v) ? String(Number(v.toFixed(3))) : String(v));
      const align = (i: number): Record<string, string> => (number[i] ? { class: "number" } : {});
      result.replaceChildren(h("table", {},
        h("thead", {}, h("tr", {}, ...columns.map((c, i) => h("th", { scope: "col", ...align(i) }, c)))),
        h("tbody", {}, ...rows.slice(0, SHOWN).map((r) => h("tr", {}, ...r.map((v, i) => h("td", align(i), cell(v))))))));
      result.hidden = false;
      save.disabled = !rows.length;
      const url = new URL(location.href);
      url.searchParams.set("sql", box.value);
      history.replaceState(null, "", url);
    } catch (error) {
      result.hidden = true;
      message.textContent = error instanceof Error ? error.message : String(error);
    }
    run.disabled = false;
  }
  run.addEventListener("click", go);
  box.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !run.disabled) {
      e.preventDefault();
      void go();
    }
  });
  save.addEventListener("click", () => download("query.csv", [columns, ...rows].map((r) => r.map(quoted).join(",")).join("\r\n") + "\r\n"));
  run.disabled = false;
}

function failed(error: unknown) {
  console.error(error);
  byId("loader").hidden = true;
  const notice = byId("stale");
  notice.textContent = "The explorer could not load in this browser. The Accuracy page has the main results.";
  notice.hidden = false;
}

(async () => {
  step(2, "Loading the pivot table…");
  perspective.init_client(fetch(FILES.client));
  viewers.init_client(fetch(FILES.viewer));
  // DuckDB does the work, so Perspective's own engine is never used. It still asks for one: this is an empty module
  perspective.init_server(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0]).buffer);
  const { main, sql } = await database();
  step(90, "Drawing the first view…");
  await customElements.whenDefined("perspective-viewer");
  byId("tools").hidden = false;
  await explorer(main);
  sqlBox(sql);
  byId("loader").hidden = true;
  byId("explore").dataset.ready = "true";
})().catch(failed);
