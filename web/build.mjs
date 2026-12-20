import { build } from "esbuild";
import { cp, mkdir, rm, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import { pages } from "./src/pages.mjs";

await rm("dist", { recursive: true, force: true });
await cp("public", "dist", { recursive: true });
const { metafile } = await build({
  entryPoints: ["src/main.ts", "src/style.css"], bundle: true, minify: true, format: "esm", target: "es2022",
  outdir: "dist/assets", entryNames: "[name]-[hash]", assetNames: "[name]-[hash]", loader: { ".woff2": "file" }, metafile: true,
});
const asset = (end) => "/" + Object.keys(metafile.outputs).find((f) => f.endsWith(end)).replace("dist/", "");
for (const [file, html] of Object.entries(pages({ script: asset(".js"), css: asset(".css") }))) {
  await mkdir(dirname(`dist/${file}`), { recursive: true });
  await writeFile(`dist/${file}`, html);
}
