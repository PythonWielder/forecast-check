export interface View {
  plugin?: string; title?: string; group_by?: string[]; split_by?: string[]; columns?: (string | null)[]; filter?: [string, string, unknown][]; sort?: [string, string][];
  group_rollup_mode?: string; split_rollup_mode?: string; filter_op?: string; windows?: unknown;
  aggregates?: Record<string, string>; expressions?: Record<string, string>; plugin_config?: Record<string, unknown>; columns_config?: Record<string, unknown>;
}
/** The parts of a view worth sharing. The rest is how the panel happens to be open. */
export const KEPT = ["plugin", "group_by", "split_by", "group_rollup_mode", "split_rollup_mode", "columns", "filter", "filter_op", "sort", "windows", "aggregates", "expressions", "plugin_config", "columns_config"] as const;

const FORECASTERS = ["GFS", "MOS", "NWS"];
export const PRESETS: Record<string, { name: string; about: string; view: View }> = {
  lead: {
    name: "Miss by days ahead", about: "Average miss for daytime highs, in °F. Lower is better. Only cases that all three forecasts cover.",
    view: { plugin: "Y Line", group_by: ["days_ahead"], split_by: ["source"], columns: ["miss"], aggregates: { miss: "avg" }, filter: [["measure", "==", "High"], ["all_sources", "==", true], ["source", "in", FORECASTERS]] },
  },
  city: {
    name: "City by city", about: "Average miss for highs forecast three days ahead, in °F. Only cases that all three forecasts cover.",
    view: { plugin: "Datagrid", group_rollup_mode: "rollup", group_by: ["city"], split_by: ["source"], columns: ["miss"], aggregates: { miss: "avg" }, filter: [["measure", "==", "High"], ["all_sources", "==", true], ["days_ahead", "==", 3], ["source", "in", FORECASTERS]] },
  },
  month: {
    name: "Too warm or too cold", about: "Average error for highs by month, in °F. Above zero, the forecast ran too warm; below zero, too cold.",
    view: { plugin: "Y Line", group_by: ["month"], split_by: ["source"], columns: ["error"], aggregates: { error: "avg" }, filter: [["measure", "==", "High"], ["source", "in", FORECASTERS]] },
  },
  rain: {
    name: "Does a 70% chance mean 70%?", about: "How often it rained, in percent, for each forecast chance of rain (to the nearest 10%). A perfect forecast would match its own number.",
    view: {
      plugin: "Datagrid", group_by: ["chance"], split_by: ["source"], columns: ["actual"], aggregates: { actual: "avg" }, expressions: { chance: '(round("forecast" / 10) * 10)::INTEGER' },
      filter: [["measure", "in", ["Rain chance, day", "Rain chance, night"]], ["source", "in", FORECASTERS]],
    },
  },
  worst: {
    name: "Biggest misses", about: "Every temperature forecast that was off by 25°F or more, worst first.",
    view: { plugin: "Datagrid", group_by: [], columns: ["date", "city", "source", "measure", "days_ahead", "forecast", "actual", "miss"], sort: [["miss", "desc"]], filter: [["miss", ">=", 25], ["measure", "in", ["High", "Low"]], ["source", "in", FORECASTERS]] },
  },
};

export const EXAMPLES: [string, string][] = [
  ["Average miss at every combination (GROUP BY CUBE)", `-- One pass gives every subtotal. "All" marks the totals.
SELECT CASE WHEN GROUPING(city) = 1 THEN 'All' ELSE city END AS city,
       CASE WHEN GROUPING(days_ahead) = 1 THEN 'All' ELSE days_ahead::TEXT END AS days_ahead,
       count(*) AS forecasts,
       round(avg(miss), 2) AS average_miss
FROM forecasts
WHERE source = 'NWS' AND measure = 'High'
GROUP BY CUBE (forecasts.city, forecasts.days_ahead)
ORDER BY GROUPING(forecasts.city), 1, GROUPING(forecasts.days_ahead), 2;`],
  ["Typical size of a miss (RMSE)", `-- Root mean squared error counts big misses more. Take the root last.
SELECT source, days_ahead, round(sqrt(avg(squared_error)), 2) AS rmse, count(*) AS cases
FROM forecasts
WHERE measure = 'High' AND all_sources
GROUP BY ALL
ORDER BY days_ahead, rmse;`],
  ["Which forecast won each year", `SELECT year, source, round(avg(miss), 2) AS average_miss
FROM forecasts
WHERE measure IN ('High', 'Low') AND all_sources AND days_ahead = 3
GROUP BY year, source
QUALIFY row_number() OVER (PARTITION BY year ORDER BY avg(miss)) = 1
ORDER BY year;`],
  ["Every forecast for one day", `SELECT source, days_ahead, forecast, actual, miss
FROM forecasts
WHERE city = 'Indianapolis' AND measure = 'Low' AND date = '2026-01-24'
ORDER BY source, days_ahead;`],
  ["What the columns are", `SUMMARIZE forecasts;`],
];
