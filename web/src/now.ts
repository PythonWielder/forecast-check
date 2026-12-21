import { CITIES, CityNow, Period, Track, loadAccuracy, loadLive, loadTracks, scores } from "./data";
import { byId, choice, h, ready, showAge } from "./dom";
import { showHourly } from "./hourly";

const degrees = (t: number) => `${Math.round(t)}°`;

/** Pair each day with its night. A period that starts after midnight still belongs to the evening before. */
export function pairDays(periods: Period[]) {
  const days = new Map<string, { day?: Period; night?: Period }>();
  for (const p of periods) {
    let date = p.start.slice(0, 10);
    if (!p.is_day && Number(p.start.slice(11, 13)) < 6) {
      const d = new Date(`${date}T12:00:00Z`);
      d.setUTCDate(d.getUTCDate() - 1);
      date = d.toISOString().slice(0, 10);
    }
    const pair = days.get(date) ?? {};
    pair[p.is_day ? "day" : "night"] = p;
    days.set(date, pair);
  }
  return [...days].slice(0, 7);
}

function temp(label: string, p?: Period) {
  return h("div", { class: "temp" }, p ? degrees(p.temp_f) : "–", h("small", {}, label));
}

const ENOUGH = 30;
/** How far off the official forecast has been this far ahead. A night is scored on the morning it ends, so it counts one day more. */
export function trackRecord(tracks: Track[], city: string, date: string, today: string) {
  const ahead = Math.round((Date.parse(date) - Date.parse(today)) / 8.64e7);
  const found = ([["high", "temp_max", ahead], ["low", "temp_min", ahead + 1]] as const)
    .map(([name, variable, lead]) => ({ name, ...tracks.find((t) => t.city_key === city && t.variable_key === variable && t.lead_days === lead) }));
  const ready = found.filter((t) => (t.n ?? 0) >= ENOUGH).map((t) => `${t.name} ${(t.sum_abs_error! / t.n!).toFixed(1)}°`);
  if (ready.length) return `Typical miss this far ahead: ${ready.join(", ")}`;
  return `Track record: still collecting (${Math.max(...found.map((t) => t.n ?? 0))} of ${ENOUGH})`;
}

function show(key: string, city: CityNow, tracks: Track[]) {
  const today = new Date().toLocaleDateString("en-CA", { timeZone: city.time_zone });
  const clock = (iso: string) => new Date(iso).toLocaleString("en-US", { timeZone: city.time_zone, weekday: "short", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
  const o = city.observation;
  byId("latest").textContent = o && o.temp_f !== null ? `${degrees(o.temp_f)} at the airport${o.text ? `, ${o.text.toLowerCase()}` : ""} (${clock(o.time)})` : "No recent airport reading.";
  const f = city.forecast;
  const pairs = f ? pairDays(f.periods) : [];
  showHourly(city, pairs);
  byId("title").textContent = `${city.city_name} weather`;
  byId("days").replaceChildren(...pairs.map(([date, { day, night }]) => {
    const when = new Date(`${date}T12:00:00Z`).toLocaleDateString("en-US", { timeZone: "UTC", weekday: "long", month: "short", day: "numeric" });
    const byDay = day?.rain_chance ?? null, byNight = night?.rain_chance ?? null;
    const chance = byDay === null ? byNight : Math.max(byDay, byNight ?? 0);
    const rainLabel = byNight !== null && byNight > (byDay ?? -1) ? "Rain at night" : "Rain by day";
    return h("li", {},
      h("h3", { class: "when" }, when),
      h("p", { class: "short" }, (day ?? night)!.short),
      temp("High", day), temp("Low", night),
      h("div", { class: "temp" }, chance === null ? "–" : `${chance}%`, h("small", {}, chance === null ? "Rain chance" : rainLabel)),
      h("small", { class: "record" }, trackRecord(tracks, key, date, today)));
  }));
  byId("times").textContent = f
    ? `National Weather Service forecast, issued ${clock(f.issued_at)} and last checked ${clock(f.updated_at)}. The rain chance is the higher of the day’s and the night’s. Each day’s track record appears once 30 official forecasts made that far ahead have been checked against what happened.`
    : "The forecast is not available right now.";
  if (f) showAge(f.updated_at, 3, "This forecast");
}

export async function nowPage() {
  const live = await loadLive();
  let tracks: Track[] = [];
  const render = () => { const c = live.cities[city()]; if (c) show(city(), c, tracks); };
  const city = choice("city", "City", CITIES, render);
  render();
  ready();
  // The forecast is complete without the scores, so a failure from here on is not worth an error message
  tracks = await loadTracks().catch(() => []);
  if (tracks.length) render();
  const accuracy = await loadAccuracy().catch(() => null);
  const three = scores(accuracy?.cells ?? [], "temp_max", "fort-wayne").find((x) => x.source === "openmeteo_gfs" && x.lead === 3);
  if (three && three.n >= 30) {
    byId("headline").append(`Three days ahead, the GFS weather model misses Fort Wayne’s high by ${three.mae.toFixed(1)}° on average. `, h("a", { href: "/accuracy/" }, "See how accuracy fades"));
    byId("headline").hidden = false;
  }
}
