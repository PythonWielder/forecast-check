export interface Period { name: string; start: string; end: string; is_day: boolean; temp_f: number; rain_chance: number | null; short: string }
export interface CityNow {
  city_name: string; time_zone: string;
  forecast?: { issued_at: string; updated_at: string; periods: Period[] };
  observation?: { station: string; time: string; temp_f: number | null; text: string | null };
}
export interface Live { generated_at: string; cities: Record<string, CityNow> }
export interface Cell {
  city_key: string; variable_key: string; source_key: string; lead_days: number; n: number;
  sum_error: number; sum_abs_error: number; sum_sq_error: number; first_date: string; last_date: string;
}
interface Manifest { built_at: string; files: Record<string, string> }

async function json<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json() as Promise<T>;
}
export const loadLive = () => json<Live>("/live/current.json");
export async function loadAccuracy() {
  const manifest = await json<Manifest>("/marts/v1/manifest.json");
  return { builtAt: manifest.built_at, cells: await json<Cell[]>(manifest.files["accuracy.json"]!) };
}

export const SOURCE_NAMES: Record<string, string> = {
  openmeteo_gfs: "GFS model", climatology: "Long-term normal", persistence: "Repeat the last day",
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
