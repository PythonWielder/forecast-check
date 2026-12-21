import type { CityNow, Hourly, Period } from "./data";
import { byId, h, s, when } from "./dom";

type Values = (number | null)[];
type Amount = "water_in" | "snow_in" | "ice_in";
interface Line { label: string; values: Values; unit: string }

const HOUR = 3.6e6;
const real = (values: Values) => values.filter((v): v is number => v !== null);
const range = (values: Values, unit: string) => {
  const v = real(values);
  if (!v.length) return "–";
  const low = Math.min(...v), high = Math.max(...v);
  return low === high ? `${low}${unit}` : `${low} to ${high}${unit}`;
};
const peak = (values: Values, unit: string) => (real(values).length ? `${Math.max(...real(values))}${unit}` : "–");
const COMPASS = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"];
const from = (degrees: number | null | undefined) => (degrees == null ? "" : ` from the ${COMPASS[Math.round(degrees / 45) % 8]}`);

const W = 440, H = 190, LEFT = 40, RIGHT = 10, TOP = 22, BOTTOM = 28;

export function showHourly(city: CityNow, pairs: [string, { day?: Period; night?: Period }][]) {
  const box = byId("hourly"), data = city.hourly;
  const local = (t: number, o: Intl.DateTimeFormatOptions) => when(t, { timeZone: city.time_zone, ...o });
  const dateOf = (t: number) => when(t, { timeZone: city.time_zone, year: "numeric", month: "2-digit", day: "2-digit" }, "en-CA");
  const start = data ? Date.parse(data.start) : 0;
  const skip = Math.max(0, Math.floor((Date.now() - start) / HOUR));
  const today = dateOf(Date.now());
  const all = (data?.temp_f ?? []).map((_, i) => start + i * HOUR);
  const tomorrow = dateOf(Date.parse(`${today}T12:00:00Z`) + 24 * HOUR);
  const end = all.findIndex((t) => dateOf(t) > tomorrow);
  const times = all.slice(skip, end < 0 ? undefined : end);
  box.hidden = times.length < 2;
  if (!data || box.hidden) return;

  const cut = (key: keyof Hourly) => (data[key] as Values).slice(skip, skip + times.length);
  const temp = cut("temp_f"), feels = cut("feels_f"), wind = cut("wind_mph"), gust = cut("gust_mph"), from_ = cut("wind_from_deg");
  const humidity = cut("humidity"), clouds = cut("clouds"), chance = cut("rain_chance");

  // The day and the night apart: a dry day can come before a wet night
  const chances = (pair: { day?: Period; night?: Period } | undefined, hourly: Values) => {
    const both = ([["by day", pair?.day], ["at night", pair?.night]] as const).filter(([, p]) => p?.rain_chance != null).map(([label, p]) => `${p!.rain_chance}% ${label}`);
    return both.join(", ") || peak(hourly, "%");
  };

  // Summaries
  const card = (name: string, date: string) => {
    const mine = (v: Values) => v.filter((_, i) => dateOf(times[i]!) === date);
    const pair = pairs.find(([d]) => d === date)?.[1];
    const fact = (label: string, value: string) => [h("dt", {}, label), h("dd", {}, value)];
    const big = (label: string, p?: Period) => h("div", { class: "temp" }, p ? `${p.temp_f}°` : "–", h("small", {}, label));
    return h("section", { class: "card" },
      h("h2", {}, name),
      h("div", { class: "pair" }, big("High", pair?.day), big("Low at night", pair?.night)),
      h("p", {}, pair?.day?.short ?? pair?.night?.short ?? ""),
      h("dl", {},
        ...fact("Feels like", range(mine(feels), "°")), ...fact("Rain or snow", chances(pair, mine(chance))),
        ...fact("Wind", `up to ${peak(mine(wind), " mph")}`), ...fact("Gusts", `up to ${peak(mine(gust), " mph")}`),
        ...fact("Humidity", range(mine(humidity), "%"))));
  };

  // Charts. One slider drives them all, so every chart always reads the same hour.
  const x = (i: number) => LEFT + (i / (times.length - 1)) * (W - LEFT - RIGHT);
  const midnight = times.findIndex((t, i) => i > 0 && dateOf(t) !== dateOf(times[i - 1]!));
  const moves: ((i: number) => void)[] = [];
  const slider = h("input", { type: "range", id: "hour", min: "0", max: String(times.length - 1), value: "0" });
  const at = h("output", { for: "hour" });
  const select = (i: number) => {
    const n = Math.min(times.length - 1, Math.max(0, i));
    slider.value = String(n);
    const name = local(times[n]!, { weekday: "long", hour: "numeric" });
    at.textContent = name;
    slider.setAttribute("aria-valuetext", name);
    moves.forEach((m) => m(n));
  };
  slider.addEventListener("input", () => select(Number(slider.value)));

  function frame(title: string, low: number, high: number, step: number, unit: string) {
    const y = (v: number) => H - BOTTOM - ((v - low) / (high - low)) * (H - TOP - BOTTOM);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${title}, hour by hour. The same values are in the table below.` });
    for (let v = low; v <= high + 1e-9; v += step) svg.append(s("line", { class: "grid", x1: LEFT, x2: W - RIGHT, y1: y(v), y2: y(v) }), s("text", { x: LEFT - 6, y: y(v) + 4, "text-anchor": "end" }, `${+v.toFixed(2)}${unit}`));
    times.forEach((t, i) => {
      const hour = Number(local(t, { hour: "numeric", hourCycle: "h23" }));
      if (hour % 6 === 0) svg.append(s("text", { x: x(i), y: H - 8, "text-anchor": i > times.length - 3 ? "end" : i < 1 ? "start" : "middle" }, local(t, { hour: "numeric" })));
    });
    if (midnight > 0) {
      svg.append(s("line", { class: "cross", x1: x(midnight), x2: x(midnight), y1: 4, y2: H - BOTTOM }), s("text", { class: "name", x: x(midnight) + 6, y: 14 }, "Tomorrow"));
      if (x(midnight) > LEFT + 50) svg.append(s("text", { class: "name", x: x(midnight) - 6, y: 14, "text-anchor": "end" }, "Today"));
    }
    svg.addEventListener("pointermove", (e) => {
      const r = svg.getBoundingClientRect();
      select(Math.round(((((e as PointerEvent).clientX - r.left) * W) / r.width - LEFT) / (W - LEFT - RIGHT) * (times.length - 1)));
    });
    return { svg, y };
  }

  function lines(title: string, series: Line[], scale: { low?: number; high?: number; step: number }, note?: (i: number) => string) {
    const every = series.flatMap((l) => real(l.values));
    if (!every.length) return h("figure", {}, h("figcaption", {}, h("strong", {}, title)), h("p", { class: "small" }, "Not available right now."));
    const low = scale.low ?? Math.floor(Math.min(...every) / scale.step) * scale.step;
    const high = scale.high ?? Math.max(low + scale.step, Math.ceil(Math.max(...every) / scale.step) * scale.step);
    const { svg, y } = frame(title, low, high, scale.step, series[0]!.unit === " mph" ? "" : series[0]!.unit);
    const cursor = s("line", { class: "cursor", y1: TOP, y2: H - BOTTOM });
    svg.append(cursor);
    const legend = h("div", { class: "legend" });
    series.forEach((line, n) => {
      // A missing hour breaks the line instead of being bridged
      let path = "", pen = false;
      line.values.forEach((v, i) => { if (v === null) pen = false; else { path += `${pen ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`; pen = true; } });
      svg.append(s("path", { class: `series s${n + 1}`, d: path }));
      const dot = s("circle", { class: `dot s${n + 1}`, r: 5 }), key = s("svg", { viewBox: "0 0 16 4", "aria-hidden": "true" }), value = h("strong");
      key.append(s("line", { class: `key s${n + 1}`, x1: 0, x2: 16, y1: 2, y2: 2 }));
      svg.append(dot);
      legend.append(h("span", {}, key, `${line.label} `, value));
      moves.push((i) => {
        const v = line.values[i] ?? null;
        value.textContent = v === null ? "–" : `${v}${line.unit}${n === 0 && note ? note(i) : ""}`;
        dot.setAttribute("visibility", v === null ? "hidden" : "visible");
        if (v !== null) { dot.setAttribute("cx", String(x(i))); dot.setAttribute("cy", String(y(v))); }
      });
    });
    moves.push((i) => { cursor.setAttribute("x1", String(x(i))); cursor.setAttribute("x2", String(x(i))); });
    return h("figure", {}, h("figcaption", {}, h("strong", {}, title), legend), svg as unknown as HTMLElement);
  }

  const first = times[0]!, last = times.at(-1)! + HOUR;
  const blocks = (key: Amount) => data[key].map((a) => ({ from: Date.parse(a.start), to: Date.parse(a.start) + a.hours * HOUR, amount: a.amount }));
  const inView = (key: Amount) => blocks(key).filter((a) => a.amount > 0 && a.to > first && a.from < last);

  function amounts(title: string, key: Amount, step: number) {
    const bars = inView(key);
    if (!bars.length) return null;
    const high = Math.ceil(Math.max(...bars.map((b) => b.amount)) / step) * step;
    const { svg, y } = frame(title, 0, high, high / 2, "″");
    const xt = (t: number) => x(Math.min(times.length - 1, Math.max(0, (t - first) / HOUR)));
    for (const b of bars) {
      const a = xt(b.from) + 1, z = xt(b.to) - 1;
      svg.append(s("rect", { class: "bar", x: a, y: y(b.amount), width: Math.max(2, z - a), height: y(0) - y(b.amount), rx: 2 }));
      if (z - a > 34) svg.append(s("text", { class: "name", x: (a + z) / 2, y: y(b.amount) - 4, "text-anchor": "middle" }, `${b.amount}″`));
    }
    const cursor = s("line", { class: "cursor", y1: TOP, y2: H - BOTTOM });
    svg.append(cursor);
    moves.push((i) => { cursor.setAttribute("x1", String(x(i))); cursor.setAttribute("x2", String(x(i))); });
    const total = bars.reduce((t, b) => t + b.amount, 0);
    return h("figure", {}, h("figcaption", {}, h("strong", {}, title), h("div", { class: "legend" }, `About ${+total.toFixed(2)} inches in all. Each bar is the total for the hours it covers.`)), svg as unknown as HTMLElement);
  }

  const falling = [
    amounts("Rain and melted snow", "water_in", 0.1), amounts("Snow", "snow_in", 1), amounts("Ice", "ice_in", 0.1),
  ].filter((f): f is HTMLElement => f !== null);
  // The charts stop at midnight, but tomorrow night runs on until morning. Anything said about that night has to cover all of it
  const night = pairs.find(([d]) => d === tomorrow)?.[1].night, until = Math.max(last, night ? Date.parse(night.end) : 0), through = night ? "tomorrow night" : "tomorrow";
  const dry: string[] = [], unknown: string[] = [], later: string[] = [];
  for (const [key, name] of [["water_in", "rain"], ["snow_in", "snow"], ["ice_in", "ice"]] as [Amount, string][]) {
    const all = blocks(key).sort((a, b) => a.from - b.from), wet = all.filter((a) => a.amount > 0 && a.to > first && a.from < until);
    const known = all.reduce((t, a) => (a.from <= t ? Math.max(t, a.to) : t), first) >= until; // no gap from now to the end
    if (!wet.length) (known ? dry : unknown).push(name);
    else if (!inView(key).length) {
      const total = +wet.reduce((t, a) => t + a.amount, 0).toFixed(2), to = wet.at(-1)!.to, end = `${local(to, { hour: "numeric" })} ${local(to, { weekday: "long" })}`;
      later.push(`After midnight tomorrow night: about ${total}″ of ${key === "water_in" ? "rain or melted snow" : name} by ${end}.`);
    }
  }
  const list = (names: string[]) => (names.length > 1 ? `${names.slice(0, -1).join(", ")}${names.length > 2 ? "," : ""} or ${names.at(-1)}` : names[0]);
  const notes = [...later, ...(dry.length ? [`No measurable ${list(dry)} in the forecast through ${through}.`] : []), ...(unknown.length ? [`The forecast does not give amounts of ${list(unknown)} all the way through ${through} yet.`] : [])];

  const rows = times.map((t, i) => h("tr", {}, h("th", { scope: "row" }, local(t, { weekday: "short", hour: "numeric" })),
    ...([[temp, "°"], [feels, "°"], [chance, "%"], [wind, ""], [gust, ""], [humidity, "%"], [clouds, "%"]] as [Values, string][]).map(([v, u]) => h("td", {}, v[i] == null ? "–" : `${v[i]}${u}`))));
  byId("hourly").replaceChildren(
    h("div", { class: "cards" }, card("Today", today), card("Tomorrow", tomorrow)),
    h("h2", {}, "Hour by hour"),
    h("div", { class: "when-row" }, h("label", { for: "hour" }, "Showing "), at, slider),
    h("div", { class: "charts" },
      lines("Temperature", [{ label: "Temperature", values: temp, unit: "°" }, { label: "Feels like", values: feels, unit: "°" }], { step: 10 }),
      lines("Chance of rain or snow", [{ label: "Chance", values: chance, unit: "%" }], { low: 0, high: 100, step: 25 }),
      ...falling,
      lines("Wind", [{ label: "Wind", values: wind, unit: " mph" }, { label: "Gusts", values: gust, unit: " mph" }], { low: 0, step: 10 }, (i) => ((wind[i] ?? 0) > 0 ? from(from_[i]) : "")),
      lines("Humidity and clouds", [{ label: "Humidity", values: humidity, unit: "%" }, { label: "Cloud cover", values: clouds, unit: "%" }], { low: 0, high: 100, step: 25 })),
    ...(notes.length ? [h("p", { class: "dry" }, notes.join(" "))] : []),
    h("details", {}, h("summary", {}, "Show as a table"), h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "Hourly forecast" }, h("table", {},
      h("thead", {}, h("tr", {}, ...["Hour", "Temp", "Feels like", "Rain or snow", "Wind (mph)", "Gusts (mph)", "Humidity", "Clouds"].map((c) => h("th", { scope: "col" }, c)))), h("tbody", {}, ...rows)))));
  select(0);
}
