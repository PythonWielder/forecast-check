import { build } from "esbuild";
import { createHash } from "node:crypto";
import { cp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { basename, dirname } from "node:path";
import { promisify } from "node:util";
import { brotliCompress, constants } from "node:zlib";
import { pages } from "./src/pages.mjs";

await rm("dist", { recursive: true, force: true });
await cp("public", "dist", { recursive: true });

// The Explore page's WebAssembly. CloudFront does not compress files this big, so they are stored compressed
const lib = "node_modules/", cache = lib + ".cache/packed/", squeeze = promisify(brotliCompress);
const hash = (data) => createHash("sha256").update(data).digest("hex").slice(0, 8);
async function pack(from, name) {
  const raw = await readFile(from), saved = `${cache}${hash(raw)}-${basename(from)}`, file = `assets/packed/${name(hash(raw))}`;
  const small = await readFile(saved).catch(async () => {
    const out = await squeeze(raw, { params: { [constants.BROTLI_PARAM_QUALITY]: 9, [constants.BROTLI_PARAM_LGWIN]: 24, [constants.BROTLI_PARAM_SIZE_HINT]: raw.length } });
    await mkdir(cache, { recursive: true });
    await writeFile(saved, out);
    return out;
  });
  await mkdir(dirname(`dist/${file}`), { recursive: true });
  await writeFile(`dist/${file}`, small);
  return { url: "/" + file, size: raw.length };
}
const [client, viewer, duckdb, worker, extension] = await Promise.all([
  pack(`${lib}@perspective-dev/client/dist/wasm/perspective-js.wasm`, (h) => `client-${h}.wasm`),
  pack(`${lib}@perspective-dev/viewer/dist/wasm/perspective-viewer.wasm`, (h) => `viewer-${h}.wasm`),
  pack(`${lib}@duckdb/duckdb-wasm/dist/duckdb-eh.wasm`, (h) => `duckdb-${h}.wasm`),
  pack(`${lib}@duckdb/duckdb-wasm/dist/duckdb-browser-eh.worker.js`, (h) => `duckdb-${h}.worker.js`),
  pack("vendor/parquet.duckdb_extension.wasm", (h) => `duckdb-${h}/v1.4.3/wasm_eh/parquet.duckdb_extension.wasm`), // DuckDB decides the end of this path
]);
const FILES = { client: client.url, viewer: viewer.url, duckdb: duckdb.url, worker: worker.url, extensions: extension.url.split("/v1.")[0], duckdbSize: duckdb.size };

const { metafile } = await build({
  entryPoints: ["src/main.ts", "src/style.css", "src/explore.ts", "src/explore.css"], bundle: true, minify: true, format: "esm", target: "es2022",
  outdir: "dist/assets", entryNames: "[name]-[hash]", assetNames: "[name]-[hash]", loader: { ".woff2": "file" }, metafile: true, define: { FILES: JSON.stringify(FILES) },
});
const asset = (entry) => "/" + Object.keys(metafile.outputs).find((f) => metafile.outputs[f].entryPoint === entry).replace("dist/", "");
const css = asset("src/style.css");
for (const [file, html] of Object.entries(pages({ script: asset("src/main.ts"), css, explore: { script: asset("src/explore.ts"), css: [css, asset("src/explore.css")] } }))) {
  await mkdir(dirname(`dist/${file}`), { recursive: true });
  await writeFile(`dist/${file}`, html);
}
