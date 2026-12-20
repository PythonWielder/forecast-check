import { CITIES, Observed, loadObserved } from "./data";
import { byId, choice, h, s } from "./dom";

type Values = (number | null)[];
const DAY = 8.64e7;
const iso = (t: number) => new Date(t).toISOString().slice(0, 10);
const show = (t: number, o: Intl.DateTimeFormatOptions) => new Date(t).toLocaleDateString("en-US", { timeZone: "UTC", ...o });
const real = (v: Values) => v.filter((x): x is number => x != null);
const mean = (v: Values) => { const r = real(v); return r.length ? r.reduce((a, b) => a + b, 0) / r.length : null; };
const total = (v: Values) => real(v).reduce((a, b) => a + b, 0);
const degrees = (v: number | null) => (v === null ? "–" : `${Math.round(v)}°`);

interface Week { year: number; days: number[]; high: Values; low: Values; rain: Values; snow: Values }

/** The seven days centered on the same date in another year. */
export function weekOf(data: Observed, date: number, year: number): Week {
  const d = new Date(date), middle = Date.UTC(year, d.getUTCMonth(), d.getUTCDate());
  const days = [-3, -2, -1, 0, 1, 2, 3].map((n) => middle + n * DAY);
  const pick = (v: Values) => days.map((t) => v[Math.round((t - Date.parse(data.start)) / DAY)] ?? null);
  return { year, days, high: pick(data.high), low: pick(data.low), rain: pick(data.rain), snow: pick(data.snow) };
}

const W = 440, H = 200, LEFT = 40, RIGHT = 10, TOP = 12, BOTTOM = 28;

function frame(label: string, values: number[], count: number, ticks: [number, string][], width = W) {
  const low = Math.floor(Math.min(...values) / 10) * 10, high = Math.max(low + 10, Math.ceil(Math.max(...values) / 10) * 10);
  const x = (i: number) => LEFT + 8 + (i / (count - 1)) * (width - LEFT - RIGHT - 16);
  const y = (v: number) => H - BOTTOM - ((v - low) / (high - low)) * (H - TOP - BOTTOM);
  const svg = s("svg", { viewBox: `0 0 ${width} ${H}`, role: "img", "aria-label": label });
  for (let v = low; v <= high; v += high - low > 50 ? 20 : 10) svg.append(s("line", { class: "grid", x1: LEFT, x2: width - RIGHT, y1: y(v), y2: y(v) }), s("text", { x: LEFT - 6, y: y(v) + 4, "text-anchor": "end" }, `${v}°`));
  for (const [i, text] of ticks) svg.append(s("text", { x: x(i), y: H - 8, "text-anchor": "middle" }, text));
  return { svg, x, y };
}

function draw(svg: Element, values: Values, style: string, x: (i: number) => number, y: (v: number) => number, dots = true) {
  let path = "", pen = false;
  values.forEach((v, i) => { if (v === null) pen = false; else { path += `${pen ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`; pen = true; } });
  svg.append(s("path", { class: `series ${style}`, d: path }));
  if (dots) values.forEach((v, i) => { if (v !== null) svg.append(s("circle", { class: `dot ${style}`, cx: x(i), cy: y(v), r: 4.5 })); });
}

function compare(title: string, key: "high" | "low", weeks: Week[], normal: Values) {
  const first = weeks[0]!;
  const values = [...weeks.flatMap((w) => real(w[key])), ...real(normal)];
  if (!values.length) return h("figure", {}, h("figcaption", {}, h("strong", {}, title)), h("p", {}, "No records for these dates."));
  const { svg, x, y } = frame(`${title}. The same values are in the table below.`, values, 7, first.days.map((t, i) => [i, show(t, { month: "short", day: "numeric" })]));
  const cursor = s("line", { class: "cursor", y1: TOP, y2: H - BOTTOM, visibility: "hidden" });
  svg.append(cursor);
  draw(svg, normal, "normal", x, y, false);
  [...weeks].reverse().forEach((w, i) => draw(svg, w[key], `s${weeks.length - i}`, x, y));
  const legend = h("div", { class: "legend" });
  const readers = [...weeks.map((w, i) => ({ name: String(w.year), style: `s${i + 1}`, values: w[key] })).filter((l) => real(l.values).length), { name: "Average since 1991", style: "normal", values: normal }].map((line) => {
    const mark = s("svg", { viewBox: "0 0 16 4", "aria-hidden": "true" }), value = h("strong");
    mark.append(s("line", { class: `key ${line.style}`, x1: 0, x2: 16, y1: 2, y2: 2 }));
    legend.append(h("span", {}, mark, `${line.name} `, value));
    return (i: number | null) => { value.textContent = i === null ? "" : degrees(line.values[i] ?? null); };
  });
  svg.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect(), at = (((e as PointerEvent).clientX - r.left) * W) / r.width;
    const i = Math.min(6, Math.max(0, Math.round(((at - LEFT - 8) / (W - LEFT - RIGHT - 16)) * 6)));
    cursor.setAttribute("x1", String(x(i))); cursor.setAttribute("x2", String(x(i))); cursor.setAttribute("visibility", "visible");
    readers.forEach((f) => f(i));
  });
  svg.addEventListener("pointerleave", () => { cursor.setAttribute("visibility", "hidden"); readers.forEach((f) => f(null)); });
  return h("figure", {}, h("figcaption", {}, h("strong", {}, title), legend), svg as unknown as HTMLElement);
}

function card(w: Week, i: number) {
  const key = s("svg", { class: "key-line", viewBox: "0 0 40 4", "aria-hidden": "true" });
  key.append(s("line", { class: `key s${i + 1}`, x1: 0, x2: 40, y1: 2, y2: 2 }));
  const box = h("section", { class: "card" }, h("h2", {}, String(w.year)), key);
  const known = real(w.high).length;
  if (!known) {
    box.append(h("p", {}, w.days[6]! > Date.now() - 45 * DAY ? "No official records yet. They usually arrive about two weeks later." : "No records for this week."));
    return box;
  }
  const big = (label: string, v: number | null) => h("div", { class: "temp" }, degrees(v), h("small", {}, label));
  const inches = (v: Values) => (real(v).length ? `${+total(v).toFixed(2)} in` : "not recorded");
  const wet = real(w.rain).filter((r) => r >= 0.01).length;
  const warm = Math.max(...real(w.high)), cold = real(w.low).length ? Math.min(...real(w.low)) : null;
  const fact = (a: string, b: string) => [h("dt", {}, a), h("dd", {}, b)];
  box.append(h("div", { class: "pair" }, big("Average high", mean(w.high)), big("Average low", mean(w.low))), h("dl", {},
    ...fact("Warmest", degrees(warm)), ...fact("Coldest", degrees(cold)),
    ...fact("Rain and melted snow", inches(w.rain)), ...fact("Wet days", `${wet} of ${real(w.rain).length}`), ...fact("Snowfall", inches(w.snow))));
  if (known < 7) box.append(h("p", { class: "small" }, `Based on the ${known} days with records so far.`));
  return box;
}

function everyYear(weeks: Week[], chosen: number[]) {
  const values = weeks.map((w) => (real(w.high).length === 7 ? mean(w.high) : null));
  const title = "Average high for this week, every year";
  if (real(values).length < 2) return h("div");
  const { svg, x, y } = frame(`${title} since ${weeks[0]!.year}`, real(values), weeks.length, weeks.map((w, i): [number, string] => [i, String(w.year)]).filter(([i]) => weeks[i]!.year % 5 === 0), 900);
  svg.append(s("path", { class: "series normal", d: `M${LEFT} ${y(mean(values)!)}H${900 - RIGHT}` }));
  values.forEach((v, i) => {
    if (v === null) return;
    const at = chosen.indexOf(weeks[i]!.year), dot = s("circle", { class: `dot ${at < 0 ? "climatology" : `s${at + 1}`}`, cx: x(i), cy: y(v), r: at < 0 ? 4 : 6 });
    dot.append(s("title", {}, `${weeks[i]!.year}: ${degrees(v)}`));
    svg.append(dot);
  });
  const best = values.indexOf(Math.max(...real(values))), worst = values.indexOf(Math.min(...real(values)));
  return h("figure", { class: "wide" }, h("figcaption", {}, h("strong", {}, title), h("div", { class: "legend" }, `Warmest: ${weeks[best]!.year}, ${degrees(values[best]!)}. Coldest: ${weeks[worst]!.year}, ${degrees(values[worst]!)}. Average: ${degrees(mean(values))}.`)), svg as unknown as HTMLElement);
}

export async function historyPage() {
  const asked = new URLSearchParams(location.search).get("date") ?? "";
  const now = new Date(), today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  let date = /^\d{4}-\d\d-\d\d$/.test(asked) && !Number.isNaN(Date.parse(asked)) ? Date.parse(asked) : today;
  const input = h("input", { type: "date", id: "date", min: "1992-01-01", max: iso(today) });
  const go = (t: number) => {
    date = Math.min(today, Math.max(Date.parse("1992-01-01"), t));
    input.value = iso(date);
    const url = new URL(location.href);
    url.searchParams.set("date", iso(date));
    history.replaceState(null, "", url);
    void render();
  };
  const button = (label: string, act: () => void) => { const b = h("button", { type: "button" }, label); b.addEventListener("click", act); return b; };
  input.addEventListener("change", () => { if (input.value) go(Date.parse(input.value)); });
  const city = choice("city", "City", CITIES, () => void render());
  byId("pick").append(h("label", { for: "date" }, "Week around"), input, button("Week before", () => go(date - 7 * DAY)), button("Week after", () => go(date + 7 * DAY)), button("This week", () => go(today)));
  input.value = iso(date);

  async function render() {
    const key = city(), when = date, data = await loadObserved(key);
    if (key !== city() || when !== date) return; // a newer choice is already loading
    const name = CITIES.find(([k]) => k === key)![1], year = new Date(date).getUTCFullYear();
    const weeks = [0, 1, 2].map((n) => weekOf(data, date, year - n));
    const firstYear = Number(data.start.slice(0, 4));
    const all = Array.from({ length: year - firstYear + 1 }, (_, n) => weekOf(data, date, firstYear + n));
    const normal = (k: "high" | "low") => [0, 1, 2, 3, 4, 5, 6].map((i) => mean(all.map((w) => w[k][i] ?? null)));
    const full = weeks.filter((w) => real(w.high).length === 7), [a, b] = full;
    const span = `${show(weeks[0]!.days[0]!, { month: "long", day: "numeric" })} to ${show(weeks[0]!.days[6]!, { month: "long", day: "numeric" })}`;
    if (a && b) {
      const gap = Math.round(mean(a.high)!) - Math.round(mean(b.high)!);
      byId("takeaway").textContent = gap === 0 ? `${name}’s week of ${span} was about as warm in ${a.year} as in ${b.year}` : `${name}’s week of ${span} was ${Math.abs(gap)}° ${gap > 0 ? "warmer" : "colder"} in ${a.year} than in ${b.year}`;
    } else byId("takeaway").textContent = `${name}, ${span} in past years`;
    const cell = (v: number | null | undefined, unit: string) => h("td", {}, v == null ? "–" : `${v}${unit}`);
    byId("weeks").replaceChildren(
      h("div", { class: "cards three" }, ...weeks.map(card)),
      h("div", { class: "charts" }, compare("Daily highs", "high", weeks, normal("high")), compare("Daily lows", "low", weeks, normal("low")), everyYear(all, weeks.map((w) => w.year))),
      h("details", {}, h("summary", {}, "Show every day as a table"), h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "Daily records" }, h("table", {},
        h("thead", {}, h("tr", {}, ...["Date", "High", "Low", "Rain (in)", "Snow (in)"].map((c) => h("th", { scope: "col" }, c)))),
        h("tbody", {}, ...weeks.flatMap((w) => w.days.map((t, i) => h("tr", {}, h("th", { scope: "row" }, show(t, { year: "numeric", month: "short", day: "numeric" })), cell(w.high[i], "°"), cell(w.low[i], "°"), cell(w.rain[i], ""), cell(w.snow[i], ""))))))),
      ),
      h("p", { class: "small" }, `Official NOAA daily records from ${name}’s airport, ${show(Date.parse(data.start), { month: "long", year: "numeric" })} to ${show(Date.parse(data.start) + (data.high.length - 1) * DAY, { month: "long", day: "numeric", year: "numeric" })}. This is what happened, not what was forecast.`));
  }
  await render();
}
