// Local server for the built site. Data comes from web/tests/fixtures.
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".json": "application/json", ".woff2": "font/woff2" };
const data = { "/live/current.json": "current.json", "/live/pipeline.json": "pipeline.json", "/marts/v1/accuracy.json": "accuracy.json", "/marts/v1/track.json": "track.json", "/marts/v1/observed.json": "observed.json" };
createServer(async (req, res) => {
  const path = normalize(new URL(req.url, "http://x").pathname).replaceAll("\\", "/");
  const file = path.endsWith("/") ? path + "index.html" : path;
  try {
    const body = path === "/marts/v1/manifest.json"
      ? JSON.stringify({ built_at: new Date().toISOString(), files: { "accuracy.json": "/marts/v1/accuracy.json", "track.json": "/marts/v1/track.json", ...Object.fromEntries(["fort-wayne", "south-bend", "indianapolis", "lafayette", "evansville"].map((c) => [`observed_${c}.json`, "/marts/v1/observed.json"])) } })
      : await readFile(data[path] ? join("tests/fixtures", data[path]) : join("dist", file));
    res.writeHead(200, { "content-type": types[extname(file)] ?? "application/octet-stream" }).end(body);
  } catch {
    res.writeHead(404, { "content-type": "text/html" }).end(await readFile("dist/404.html"));
  }
}).listen(4173, () => console.log("http://localhost:4173"));
