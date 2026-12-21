export interface Period { name: string; start: string; end: string; is_day: boolean; temp_f: number; rain_chance: number | null; short: string }
export interface Amount { start: string; hours: number; amount: number }
type Series = (number | null)[];
export interface Hourly {
  issued_at: string; updated_at: string; start: string;
  temp_f: Series; feels_f: Series; wind_mph: Series; gust_mph: Series; wind_from_deg: Series; humidity: Series; clouds: Series; rain_chance: Series;
  water_in: Amount[]; snow_in: Amount[]; ice_in: Amount[];
}
export interface CityNow {
  city_name: string; time_zone: string;
  forecast?: { issued_at: string; updated_at: string; periods: Period[] };
  hourly?: Hourly;
  observation?: { station: string; time: string; temp_f: number | null; text: string | null };
}
export interface Live { generated_at: string; cities: Record<string, CityNow> }
export interface Cell {
  city_key: string; variable_key: string; source_key: string; lead_days: number; n: number;
  sum_error: number; sum_abs_error: number; sum_sq_error: number; first_date: string; last_date: string;
}
export interface Track { city_key: string; variable_key: string; lead_days: number; n: number; sum_abs_error: number }
export interface Pipeline {
  generated_at: string; results_at: string | null; parts: { name: string; last_good: string }[]; checks: Record<string, string>;
  sources: Record<string, { rows: number; first_date: string; last_date: string }>;
  days: { date: string; status: "good" | "partial" | "missed"; note: string }[];
}
type Range = { rows: number; first_date: string; last_date: string };
interface Manifest { built_at: string; files: Record<string, string>; sources: Record<string, Range> }
/** One city and year. Forecasts run seven to a day, 1 to 7 days ahead. */
type Parts = { high?: Series; low?: Series; rain?: Series };
export interface Days { start: string; actual: Parts; normal: Parts; sources: Record<string, Parts> }
export interface Miss { city_key: string; source_key: string; variable_key: string; date: string; lead_days: number; forecast_value: number; observed_value: number }
export interface Charts {
  bias: { city_key: string; variable_key: string; source_key: string; month: number; n: number; sum_error: number }[];
  rain: { city_key: string; source_key: string; lead_days: number; chance: number; n: number; sum_forecast: number; sum_observed: number; first_date: string; last_date: string }[];
  official: Cell[];
}

async function json<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json() as Promise<T>;
}
export const loadPipeline = () => json<Pipeline>("/live/pipeline.json");
export const loadLive = () => json<Live>("/live/current.json");
export async function loadAccuracy() {
  const manifest = await json<Manifest>("/marts/v1/manifest.json");
  const extra = manifest.files["charts.json"];
  const [cells, charts] = await Promise.all([json<Cell[]>(manifest.files["accuracy.json"]!), extra ? json<Charts>(extra).catch(() => null) : null]);
  return { builtAt: manifest.built_at, cells, charts };
}
/** Scores of the official forecast alone. */
export async function loadTracks() {
  return json<Track[]>((await json<Manifest>("/marts/v1/manifest.json")).files["track.json"]!);
}

export interface Observed { start: string; high: (number | null)[]; low: (number | null)[]; rain: (number | null)[]; snow: (number | null)[] }
let files: Promise<Manifest> | undefined;
const manifest = () => (files ??= json<Manifest>("/marts/v1/manifest.json"));
export const loadManifest = manifest;
export const fileUrl = async (name: string) => (await manifest()).files[name];
const loaded = new Map<string, Promise<unknown>>();
/** Moving from day to day stays in the same file, so keep it. */
function once<T>(url: string) {
  if (!loaded.has(url)) loaded.set(url, json<T>(url));
  return loaded.get(url) as Promise<T>;
}
export async function loadDays(city: string, year: number) {
  const url = (await manifest()).files[`days_${city}_${year}.json`];
  return url ? once<Days>(url) : null;
}
export const loadMisses = async () => once<Miss[]>((await manifest()).files["misses.json"]!);
export const loadSources = async () => (await manifest()).sources;
export async function loadObserved(city: string) {
  return json<Observed>((await manifest()).files[`observed_${city}.json`]!);
}

export const SOURCE_NAMES: Record<string, string> = {
  nws_official: "National Weather Service", nws_mos: "MOS (corrected model)", openmeteo_gfs: "GFS model", climatology: "Long-term normal", persistence: "Repeat the last day",
};
export const CITIES: [string, string][] = [
  ["fort-wayne", "Fort Wayne"], ["south-bend", "South Bend"], ["indianapolis", "Indianapolis"], ["lafayette", "Lafayette"], ["evansville", "Evansville"],
];

export interface Score { source: string; lead: number; n: number; mae: number }
/** Add the stored sums first, then divide. Averaging the cities' averages would be wrong. */
export function scores(cells: Cell[], variable: string, city: string): Score[] {
  const sums = new Map<string, Score & { sum: number }>();
  for (const c of cells) {
    if (c.variable_key !== variable || (city !== "all" && c.city_key !== city)) continue;
    const key = `${c.source_key}/${c.lead_days}`;
    const s = sums.get(key) ?? { source: c.source_key, lead: c.lead_days, n: 0, mae: 0, sum: 0 };
    s.n += c.n; s.sum += c.sum_abs_error; s.mae = s.sum / s.n;
    sums.set(key, s);
  }
  return [...sums.values()].sort((a, b) => a.lead - b.lead);
}
