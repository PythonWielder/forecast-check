import { Values, lineChart } from "./charts";
import { CITIES, Days, SOURCE_NAMES, loadDays, loadMisses, loadSources } from "./data";
import { byId, h } from "./dom";

const DAY = 8.64e7, LEADS = [7, 6, 5, 4, 3, 2, 1];
const MODELS = ["nws_official", "nws_mos", "openmeteo_gfs"];
const SHORT: Record<string, string> = { nws_official: "NWS", nws_mos: "MOS", openmeteo_gfs: "GFS" };
type Part = "high" | "low" | "rain";
type Value = number | null | undefined;
const long = (t: number) => new Date(t).toLocaleDateString("en-US", { timeZone: "UTC", month: "long", day: "numeric", year: "numeric" });
const degrees = (v: Value) => (v == null ? "–" : `${Math.round(v)}°`);
const said = (data: Days, source: string, part: Part, at: number): Values => LEADS.map((lead) => data.sources[source]?.[part]?.[at * 7 + lead - 1] ?? null);

function converge(title: string, part: "high" | "low", data: Days, at: number, note: string) {
  const actual = data.actual[part]?.[at] ?? null, normal = data.normal[part]?.[at] ?? null;
  return lineChart({
    title, note, ticks: LEADS.map(String), read: degrees,
    lines: [
      ...MODELS.filter((k) => data.sources[k]).map((k) => ({ name: SOURCE_NAMES[k]!, style: k, values: said(data, k, part, at) })),
      { name: "What happened", style: "actual", values: LEADS.map(() => actual), plain: true },
      { name: "Long-term normal", style: "normal", values: LEADS.map(() => normal), plain: true },
    ],
  });
}

function table(data: Days, at: number) {
  const wet = (v: Value) => (v == null ? "–" : v ? "wet" : "dry");
  const chance = (v: Value) => (v == null ? "–" : `${Math.round(v * 100)}%`);
  const parts: [string, Part][] = [["High", "high"], ["Low", "low"], ["Daytime rain", "rain"]];
  const rows = parts.flatMap(([label, part]) => MODELS.filter((k) => data.sources[k]).map((k) => {
    const show = part !== "rain" ? degrees : k === "openmeteo_gfs" ? wet : chance;
    const happened = (part === "rain" ? wet : degrees)(data.actual[part]?.[at]);
    return h("tr", {}, h("th", { scope: "row" }, `${label}: ${SHORT[k]}`), ...said(data, k, part, at).map((v) => h("td", {}, show(v))), h("td", {}, h("strong", {}, happened)));
  }));
  return h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "Every forecast for this day" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Days ahead"), ...LEADS.map((n) => h("th", { scope: "col" }, String(n))), h("th", { scope: "col" }, "Happened"))),
    h("tbody", {}, ...rows)));
}

async function misses(city: string) {
  const all = (await loadMisses()).filter((m) => m.city_key === city);
  return MODELS.map((k) => ({ k, worst: all.filter((m) => m.source_key === k) })).filter((g) => g.worst.length).map(({ k, worst }) =>
    h("section", { class: "card" }, h("h3", {}, SOURCE_NAMES[k]!), h("ul", { class: "misses" }, ...worst.map((m) => h("li", {},
      h("a", { href: `/history/?view=day&city=${city}&date=${m.date}` }, long(Date.parse(m.date))),
      h("span", {}, `${m.variable_key === "temp_max" ? "High" : "Low"} was ${degrees(m.observed_value)}. ${m.lead_days} day${m.lead_days === 1 ? "" : "s"} ahead, it said ${degrees(m.forecast_value)}.`))))));
}

/** The newest day this city has a high for, before today. */
export async function latestDay(city: string, today: number) {
  const year = new Date(today - DAY).getUTCFullYear();
  for (const y of [year, year - 1]) {
    const data = await loadDays(city, y), highs = data?.actual.high ?? [];
    let at = highs.length - 1;
    while (at >= 0 && highs[at] === null) at--;
    if (at >= 0) return Math.min(today - DAY, Date.parse(data!.start) + at * DAY);
  }
  return today - DAY;
}

/** Everything forecast for one day, one to seven days before it, and what happened. */
export async function renderDay(city: string, date: number, current: () => boolean) {
  const name = CITIES.find(([k]) => k === city)![1];
  const [data, sources, worst] = await Promise.all([loadDays(city, new Date(date).getUTCFullYear()), loadSources(), misses(city)]);
  if (!current()) return;
  const known = MODELS.filter((k) => sources[k]), starts = Math.min(...known.map((k) => Date.parse(sources[k]!.first_date)));
  const at = data ? Math.round((date - Date.parse(data.start)) / DAY) : -1;
  const parts: HTMLElement[] = [];
  byId("takeaway").textContent = `${name}, ${long(date)}`;
  if (!data || at < 0 || at >= (data.actual.high?.length ?? 0)) {
    parts.push(h("p", {}, date < starts ? `Past forecasts start on ${long(starts)}.` : "No results for this day yet. They usually arrive the next afternoon."));
  } else {
    const high = data.actual.high?.[at], low = data.actual.low?.[at];
    const three = MODELS.map((k) => [k === "nws_mos" ? "MOS" : `the ${SOURCE_NAMES[k]}`, data.sources[k]?.high?.[at * 7 + 2]] as const).filter(([, v]) => v != null).map(([who, v]) => `${who} said ${degrees(v)}`);
    const list = three.length > 2 ? `${three.slice(0, -1).join(", ")} and ${three.at(-1)}` : three.join(" and ");
    if (high != null) byId("takeaway").textContent = `${name} reached ${degrees(high)} on ${long(date)}${list ? `. Three days ahead, ${list}` : ""}`;
    if (high == null || low == null) parts.push(h("p", {}, high == null && low == null ? "The airport’s high and low for this day are missing or not in yet." : `The airport’s ${high == null ? "high" : "low"} for this day is missing or not in yet.`));
    parts.push(
      h("div", { class: "charts" },
        converge("Forecasts of the high", "high", data, at, "From 7 days ahead, on the left, to 1 day ahead"),
        converge("Forecasts of the low", "low", data, at, "For the night that ended that morning")),
      table(data, at));
  }
  const covers = known.map((k) => `${SOURCE_NAMES[k]}, ${long(Date.parse(sources[k]!.first_date))} to ${long(Date.parse(sources[k]!.last_date))}`);
  parts.push(h("h2", {}, `${name}’s biggest misses`), h("div", { class: "cards" }, ...worst),
    h("p", { class: "small" }, `Forecasts available: ${covers.join("; ")}. A dash means there is no forecast or record. Highs cover 7 AM to 7 PM and lows 7 PM to 8 AM, standard time, from airport reports. Wet means at least 0.01 inch. For rain, GFS says only wet or dry here, from January 2024.`));
  byId("weeks").replaceChildren(...parts);
}
