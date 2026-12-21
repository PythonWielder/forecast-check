// Local server for the built site. Data comes from web/tests/fixtures.
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".json": "application/json", ".woff2": "font/woff2" };
const data = { "/live/current.json": "current.json", "/live/pipeline.json": "pipeline.json", "/marts/v1/accuracy.json": "accuracy.json", "/marts/v1/track.json": "track.json", "/marts/v1/observed.json": "observed.json", "/marts/v1/charts.json": "charts.json", "/marts/v1/misses.json": "misses.json", "/marts/v1/days_2022.json": "days_2022.json", "/marts/v1/days_2026.json": "days_2026.json" };
const range = { rows: 1, first_date: "2021-03-24", last_date: "2026-12-20" };
createServer(async (req, res) => {
  const path = normalize(new URL(req.url, "http://x").pathname).replaceAll("\\", "/");
  const file = path.endsWith("/") ? path + "index.html" : path;
  try {
    const body = path === "/marts/v1/manifest.json"
      ? JSON.stringify({ built_at: new Date().toISOString(), sources: { openmeteo_gfs: range, nws_mos: range }, files: { "charts.json": "/marts/v1/charts.json", "misses.json": "/marts/v1/misses.json", "accuracy.json": "/marts/v1/accuracy.json", "track.json": "/marts/v1/track.json", ...Object.fromEntries(["fort-wayne", "south-bend", "indianapolis", "lafayette", "evansville"].flatMap((c) => [[`observed_${c}.json`, "/marts/v1/observed.json"], ...[2022, 2026].map((y) => [`days_${c}_${y}.json`, `/marts/v1/days_${y}.json`])])) } })
      : await readFile(data[path] ? join("tests/fixtures", data[path]) : join("dist", file));
    res.writeHead(200, { "content-type": types[extname(file)] ?? "application/octet-stream" }).end(body);
  } catch {
    res.writeHead(404, { "content-type": "text/html" }).end(await readFile("dist/404.html"));
  }
}).listen(4173, () => console.log("http://localhost:4173"));
