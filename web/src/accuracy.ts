import { CITIES, Score, SOURCE_NAMES, loadAccuracy, scores } from "./data";
import { byId, choice, h, s, showAge } from "./dom";
import { moreCharts, peopleHeadline } from "./more";

const VARIABLES: [string, string][] = [["temp_max", "High"], ["temp_min", "Low"]];
const day = (iso: string) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric", year: "numeric" });
const days = (n: number) => `${n} day${n === 1 ? "" : "s"} ahead`;

function plot(data: Score[], label: string) {
  const narrow = window.matchMedia("(max-width: 40rem)").matches;
  const W = narrow ? 360 : 840, H = narrow ? 320 : 380, left = 34, right = narrow ? 14 : 170, top = 12, bottom = 46;
  const step = 2, max = Math.ceil(Math.max(...data.map((d) => d.mae)) / step) * step;
  const x = (lead: number) => left + ((lead - 1) / 6) * (W - left - right);
  const y = (v: number) => H - bottom - (v / max) * (H - top - bottom);
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, tabindex: 0, role: "img", "aria-label": `${label}. Use the left and right arrow keys to read each day, or open the table below.` });
  for (let v = 0; v <= max; v += step) svg.append(s("line", { class: "grid", x1: left, x2: W - right, y1: y(v), y2: y(v) }), s("text", { x: left - 8, y: y(v) + 5, "text-anchor": "end" }, `${v}°`));
  for (let d = 1; d <= 7; d++) svg.append(s("text", { x: x(d), y: H - bottom + 20, "text-anchor": "middle" }, String(d)));
  svg.append(s("text", { x: (left + W - right) / 2, y: H - 4, "text-anchor": "middle" }, "Days ahead"));
  const cross = s("line", { class: "cross", y1: top, y2: H - bottom, visibility: "hidden" });
  svg.append(cross);
  const sources = Object.keys(SOURCE_NAMES).filter((k) => data.some((d) => d.source === k));
  // Names sit beside the lines. Where two lines end close together, push the lower name down
  const last = (source: string) => data.filter((d) => d.source === source).at(-1)!.mae;
  const names = new Map<string, number>();
  let free = -Infinity;
  for (const source of [...sources].sort((a, b) => last(b) - last(a))) {
    free = Math.max(y(last(source)) + 5, free + 18);
    names.set(source, free);
  }
  for (const source of sources) {
    const line = data.filter((d) => d.source === source);
    svg.append(s("polyline", { class: `series ${source}`, points: line.map((d) => `${x(d.lead)},${y(d.mae)}`).join(" ") }));
    for (const d of line) svg.append(s("circle", { class: `dot ${source}`, cx: x(d.lead), cy: y(d.mae), r: 5 }));
    if (!narrow) svg.append(s("text", { class: "name", x: x(7) + 14, y: names.get(source)! }, SOURCE_NAMES[source]!));
  }
  const tip = h("div", { class: "tip" });
  tip.hidden = true;
  const box = h("div", { class: "plot" });
  if (narrow) box.append(h("div", { class: "legend" }, ...sources.map((k) => {
    const key = s("svg", { viewBox: "0 0 16 4", "aria-hidden": "true" });
    key.append(s("line", { class: `key ${k}`, x1: 0, x2: 16, y1: 2, y2: 2 }));
    return h("span", {}, key, SOURCE_NAMES[k]!);
  })));
  const frame = h("div", { class: "frame" });
  frame.append(svg, tip);
  box.append(frame);
  let at = 0;
  const point = (lead: number) => {
    at = Math.min(7, Math.max(1, lead));
    cross.setAttribute("x1", String(x(at))); cross.setAttribute("x2", String(x(at))); cross.setAttribute("visibility", "visible");
    tip.replaceChildren(h("div", {}, days(at)), ...data.filter((d) => d.lead === at).sort((a, b) => b.mae - a.mae).map((d) => {
      const key = s("svg", { viewBox: "0 0 16 4", "aria-hidden": "true" });
      key.append(s("line", { class: `key ${d.source}`, x1: 0, x2: 16, y1: 2, y2: 2 }));
      return h("div", {}, key, h("strong", {}, `${d.mae.toFixed(1)}°`), ` ${SOURCE_NAMES[d.source]}`);
    }));
    tip.hidden = false;
    const scale = svg.getBoundingClientRect().width / W, where = x(at) * scale;
    tip.style.left = `${at > 4 ? Math.max(0, where - tip.offsetWidth - 12) : where + 12}px`;
  };
  const hide = () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); };
  svg.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect();
    point(Math.round(1 + ((((e as PointerEvent).clientX - r.left) * W) / r.width - left) / ((W - left - right) / 6)));
  });
  svg.addEventListener("pointerleave", hide);
  svg.addEventListener("focus", () => point(at || 1));
  svg.addEventListener("blur", hide);
  svg.addEventListener("keydown", (e) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[(e as KeyboardEvent).key];
    if (move) { e.preventDefault(); point(at + move); }
  });
  return box;
}

function table(data: Score[]) {
  const sources = Object.keys(SOURCE_NAMES).filter((k) => data.some((d) => d.source === k));
  const value = (source: string, lead: number) => data.find((d) => d.source === source && d.lead === lead);
  return h("details", {}, h("summary", {}, "Show as a table"), h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "Typical miss by days ahead" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Days ahead"), ...sources.map((k) => h("th", { scope: "col" }, SOURCE_NAMES[k]!)), h("th", { scope: "col" }, "Forecasts compared"))),
    h("tbody", {}, ...[1, 2, 3, 4, 5, 6, 7].map((lead) => h("tr", {}, h("th", { scope: "row" }, String(lead)),
      ...sources.map((k) => h("td", {}, value(k, lead) ? `${value(k, lead)!.mae.toFixed(2)}°` : "–")), h("td", {}, (value(sources[0]!, lead)?.n ?? 0).toLocaleString("en-US"))))))));
}

export async function accuracyPage() {
  const { builtAt, cells, charts } = await loadAccuracy();
  const render = () => {
    const people = peopleHeadline(charts, variable(), city());
    byId("people").hidden = !people;
    if (people) byId("people").replaceChildren(
      h("figcaption", {}, h("strong", {}, people.title), h("span", { class: "small" }, "Average miss of the official forecast, which people edit, and of two computer forecasts. Lower is better.")),
      plot(people.data, people.title), table(people.data),
      h("p", { class: "small" }, `${people.cases} cases that all three forecast: the same city, date and days ahead, ${people.first} to ${people.last}. The official forecast is the copy in force at 7 AM Eastern standard time, from NOAA’s archive and, since December 2026, our own. NOAA’s copy at that hour reaches six days ahead. Forecasters had up to 12 hours newer information than MOS, while GFS had a head start of up to 12 hours on them.`));
    byId("more").replaceChildren(...moreCharts(charts, cells, variable(), city()));
    const data = scores(cells, variable(), city()).filter((d) => d.n >= 30);
    const used = cells.filter((c) => c.variable_key === variable() && (city() === "all" || c.city_key === city()));
    const place = city() === "all" ? "Across five Indiana cities" : `In ${CITIES.find(([k]) => k === city())![1]}`;
    const what = variable() === "temp_max" ? "high" : "low";
    const gfs = data.filter((d) => d.source === "openmeteo_gfs"), first = gfs[0], last = gfs.at(-1);
    if (!first || !last) { byId("takeaway").textContent = "Still collecting enough forecasts to compare"; byId("by-lead").replaceChildren(); return; }
    byId("takeaway").textContent = `${place}, the GFS model typically misses the ${what} by ${first.mae.toFixed(1)}° one day ahead and ${last.mae.toFixed(1)}° a week ahead`;
    const dates = used.map((c) => c.first_date).sort(), ends = used.map((c) => c.last_date).sort(), count = gfs.reduce((t, d) => t + d.n, 0);
    const title = `Average miss on the ${what === "high" ? "daytime high" : "overnight low"}, by days ahead (°F)`;
    byId("by-lead").replaceChildren(
      h("figcaption", {}, h("strong", {}, title), h("span", { class: "small" }, "Lower is better. The gray lines are simple guesses that any useful forecast should beat.")),
      plot(data, title), table(data),
      h("p", { class: "small" }, `${count.toLocaleString("en-US")} GFS forecasts from ${day(dates[0]!)} to ${day(ends.at(-1)!)}, each compared with every other line for the same city, date and days ahead. Highs cover 7 AM to 7 PM and lows 7 PM to 8 AM, standard time. The GFS model is raw computer output. MOS corrects that model with each airport’s own history. GFS has a head start here: its values were forecast exactly 24 hours before for each day ahead, while MOS was issued up to 19 hours earlier than that. Neither is the National Weather Service forecast${people ? ", which has its own chart below" : ""}. Sources: Open-Meteo archive of NOAA’s GFS model, and MOS and airport reports from the Iowa Environmental Mesonet.`));
  };
  const city = choice("city", "City", [["all", "All five cities"], ...CITIES], render);
  const variable = choice("variable", "Temperature", VARIABLES, render);
  render();
  window.matchMedia("(max-width: 40rem)").addEventListener("change", render);
  showAge(builtAt, 72, "This accuracy data");
}
