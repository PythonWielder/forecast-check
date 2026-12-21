// The Accuracy page's other charts. Headlines come from the data, so they cannot go stale.
import { barChart, lineChart } from "./charts";
import { CITIES, Cell, Charts, SOURCE_NAMES, scores } from "./data";
import { h } from "./dom";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const FORECASTS = ["nws_official", "nws_mos", "openmeteo_gfs"];
const day = (iso: string) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric", year: "numeric" });
const signed = (v: number | null) => (v === null ? "–" : `${v > 0 ? "+" : ""}${v.toFixed(1)}°`);
const count = (n: number) => n.toLocaleString("en-US");
const add = <T>(rows: T[], of: (r: T) => number) => rows.reduce((t, r) => t + of(r), 0);

const table = (caption: string, head: string[], rows: string[][]) => h("details", {}, h("summary", {}, `${caption} as a table`), h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": caption }, h("table", {},
  h("thead", {}, h("tr", {}, ...head.map((c) => h("th", { scope: "col" }, c)))),
  h("tbody", {}, ...rows.map(([first, ...rest]) => h("tr", {}, h("th", { scope: "row" }, first!), ...rest.map((c) => h("td", {}, c))))))));

/** Which cities are hardest, three days ahead. Always all five, whatever city is chosen. */
function byCity(cells: Cell[], variable: string, what: string) {
  const groups = CITIES.map(([key, name]) => {
    const three = scores(cells, variable, key).filter((d) => d.lead === 3 && d.n >= 30);
    return { name, bars: FORECASTS.flatMap((k) => three.filter((d) => d.source === k).map((d) => ({ style: k, name: SOURCE_NAMES[k]!, value: d.mae }))) };
  }).filter((g) => g.bars.length);
  if (groups.length < 2) return [];
  const typical = (g: (typeof groups)[number]) => add(g.bars, (b) => b.value) / g.bars.length;
  groups.sort((a, b) => typical(b) - typical(a));
  const figure = barChart(`${groups[0]!.name} is the hardest city, ${groups.at(-1)!.name} the easiest`, `Average miss on the ${what}, three days ahead`, groups);
  const used = cells.filter((c) => c.variable_key === variable && c.lead_days === 3 && c.source_key === "openmeteo_gfs");
  if (used.length) figure.append(h("p", { class: "small" }, `${count(add(used, (c) => c.n))} days compared, ${day(used.map((c) => c.first_date).sort()[0]!)} to ${day(used.map((c) => c.last_date).sort().at(-1)!)}.`));
  return [figure];
}

/** Too warm or too cold, month by month. */
function byMonth(charts: Charts, variable: string, city: string, what: string) {
  const rows = charts.bias.filter((r) => r.variable_key === variable && (city === "all" || r.city_key === city));
  const lines = FORECASTS.filter((k) => rows.some((r) => r.source_key === k)).map((k) => ({
    name: SOURCE_NAMES[k]!, style: k,
    values: MONTHS.map((_, i) => { const mine = rows.filter((r) => r.source_key === k && r.month === i + 1); return mine.length ? add(mine, (r) => r.sum_error) / add(mine, (r) => r.n) : null; }),
  }));
  if (!lines.length) return [];
  const top = lines.flatMap((l) => l.values.map((v, i) => ({ who: l.style, i, v: v ?? 0 }))).reduce((a, b) => (Math.abs(b.v) > Math.abs(a.v) ? b : a));
  const month = new Date(Date.UTC(2024, top.i)).toLocaleDateString("en-US", { timeZone: "UTC", month: "long" });
  const figure = lineChart({
    title: `${top.who === "nws_mos" ? "MOS" : `The ${SOURCE_NAMES[top.who]}`} runs ${Math.abs(top.v).toFixed(1)}° too ${top.v < 0 ? "cold" : "warm"} on ${month} ${what}s`,
    note: `Average error on the ${what}, 1 to 7 days ahead together. Above zero is too warm, below is too cold`,
    ticks: MONTHS, lines, read: signed, step: 1, wide: true,
  });
  figure.append(table("Lean by month", ["Month", ...lines.map((l) => l.name)], MONTHS.map((m, i) => [m, ...lines.map((l) => signed(l.values[i]!))])),
    h("p", { class: "small" }, `${count(add(rows, (r) => r.n))} forecasts since March 2021. Each source is scored on all of its own forecasts.`));
  return [figure];
}

/** When they said 30%, how often did it rain? */
function byChance(charts: Charts, city: string) {
  const rows = charts.rain.filter((r) => city === "all" || r.city_key === city), steps = MONTHS.slice(0, 11).map((_, i) => i * 10);
  const at = (k: string, chance: number) => { const mine = rows.filter((r) => r.source_key === k && r.chance === chance); return { n: add(mine, (r) => r.n), wet: add(mine, (r) => r.sum_observed) }; };
  const lines = FORECASTS.map((k) => ({ name: SOURCE_NAMES[k]!, style: k, values: steps.map((c) => { const { n, wet } = at(k, c); return n >= 30 ? (100 * wet) / n : null; }) })).filter((l) => l.values.filter((v) => v !== null).length >= 8);
  const first = lines[0];
  if (!first) return [];
  const read = (v: number | null) => (v === null ? "–" : `${Math.round(v)}%`), thirty = first.values[3];
  const figure = lineChart({
    title: thirty == null ? "How often it rains, by forecast chance" : `When ${first.style === "nws_mos" ? "MOS" : `the ${first.name}`} says 30%, it rains ${read(thirty)} of the time`,
    note: "How often it rained (up), by the chance forecast (across)",
    ticks: steps.map((c) => (c % 20 ? "" : `${c}%`)), read, step: 20, unit: "%", lines: [...lines, { name: "Perfect", style: "normal", values: steps, plain: true }],
  });
  const used = rows.filter((r) => lines.some((l) => l.style === r.source_key));
  figure.append(table("Rain chances", ["Chance forecast", ...lines.flatMap((l) => [`Rained: ${l.name}`, "Forecasts"])], steps.map((c, i) => [`${c}%`, ...lines.flatMap((l) => [read(l.values[i]!), count(at(l.style, c).n)])])),
    h("p", { class: "small" }, `${count(add(used, (r) => r.n))} half-day forecasts, 1 to 7 days ahead, ${day(used.map((r) => r.first_date).sort()[0]!)} to ${day(used.map((r) => r.last_date).sort().at(-1)!)}. Rain means at least 0.01 inch.`));
  return [figure];
}

export const moreCharts = (charts: Charts | null, cells: Cell[], variable: string, city: string) => {
  const what = variable === "temp_max" ? "high" : "low";
  return [...(charts ? byMonth(charts, variable, city, what) : []), ...byCity(charts?.official.some((c) => c.variable_key === variable && c.lead_days === 3 && c.n >= 100) ? charts.official : cells, variable, what), ...(charts ? byChance(charts, city) : [])];
};

/** People against models, for each day ahead with 100 cases all three forecast. Nothing until days 1 to 5 have them. */
export function peopleHeadline(charts: Charts | null, variable: string, city: string) {
  const all = scores(charts?.official ?? [], variable, city), data = all.filter((d) => all.filter((x) => x.lead === d.lead && x.n >= 100).length === 3), of = (k: string, lead: number) => data.find((d) => d.source === k && d.lead === lead);
  if ([1, 2, 3, 4, 5].some((lead) => !of("nws_official", lead))) return null;
  const gap = of("openmeteo_gfs", 3)!.mae - of("nws_official", 3)!.mae, what = variable === "temp_max" ? "high" : "low", even = Math.abs(gap) < 0.05;
  const title = `Three days ahead, people ${even ? "match" : gap > 0 ? "beat" : "trail"} the GFS model on the ${what}${even ? "" : ` by ${Math.abs(gap).toFixed(1)}°`}`;
  const mine = charts!.official.filter((c) => c.variable_key === variable && c.source_key === "nws_official" && (city === "all" || c.city_key === city));
  return { data, title, cases: count(add(data.filter((d) => d.source === "nws_official"), (d) => d.n)), first: day(mine.map((c) => c.first_date).sort()[0]!), last: day(mine.map((c) => c.last_date).sort().at(-1)!) };
}
