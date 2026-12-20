// The picture other sites show when they link here: node social.mjs. Numbers come from the accuracy sample data.
import { chromium } from "@playwright/test";
import { readFileSync } from "node:fs";
const cells = JSON.parse(readFileSync("tests/fixtures/accuracy.json", "utf8")).filter((c) => c.variable_key === "temp_max");
const mae = (source) => [1, 2, 3, 4, 5, 6, 7].map((d) => {
  const rows = cells.filter((c) => c.source_key === source && c.lead_days === d);
  return rows.reduce((t, c) => t + c.sum_abs_error, 0) / rows.reduce((t, c) => t + c.n, 0);
});
const gfs = mae("openmeteo_gfs"), normal = mae("climatology")[0];
const x = (i) => 70 + i * 143, y = (v) => 290 - (v - 2) * 41;
const font = readFileSync("node_modules/@fontsource-variable/archivo/files/archivo-latin-standard-normal.woff2").toString("base64");
const html = `<style>
@font-face{font-family:A;src:url(data:font/woff2;base64,${font});font-weight:100 900;font-stretch:62% 125%}
*{margin:0;box-sizing:border-box}body{width:1200px;height:630px;padding:42px;background:linear-gradient(115deg,#9ccfee 50%,#73b5e5 50%);font-family:A;color:#1a2747}
main{height:546px;padding:34px 48px;border-radius:10px;border-top:12px solid #e2764a;background:#f3f8fc;box-shadow:0 20px 35px rgb(26 24 32/.28)}
h1{font-size:66px;line-height:1;font-stretch:125%;letter-spacing:-.04em;white-space:nowrap}p{margin-top:14px;font-size:31px;font-weight:500}svg{display:block;margin-top:14px;overflow:visible}text{font-family:A;font-weight:700}
</style><main><h1>Indiana Forecast Check</h1><p>Weather forecasts, tested against what really happened</p>
<svg width="1004" height="340" viewBox="0 0 1004 340">
<path d="M0 ${y(normal)}H1004" stroke="#66718a" stroke-width="4" stroke-dasharray="14 10"/><text x="0" y="${y(normal) - 12}" font-size="27" fill="#4a5570">Just guessing: ${normal.toFixed(1)}° off</text>
<polyline points="${gfs.map((v, i) => `${x(i)},${y(v)}`).join(" ")}" fill="none" stroke="#257de0" stroke-width="8" stroke-linejoin="round"/>
${gfs.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="${i === 6 ? 17 : 11}" fill="${i === 6 ? "#e2764a" : "#257de0"}" stroke="#f3f8fc" stroke-width="4"/>`).join("")}
<text x="${x(0)}" y="${y(gfs[0]) - 26}" font-size="44" text-anchor="middle" fill="#1a2747">${gfs[0].toFixed(1)}°</text><text x="${x(6)}" y="${y(gfs[6]) - 30}" font-size="44" text-anchor="middle" fill="#1a2747">${gfs[6].toFixed(1)}°</text>
<text x="0" y="328" font-size="27" fill="#4a5570">1 day ahead</text><text x="1004" y="328" font-size="27" text-anchor="end" fill="#4a5570">7 days ahead</text></svg></main>`;
const b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1200, height: 630 } });
await p.setContent(html); await p.evaluate(() => document.fonts.ready);
await p.screenshot({ path: "public/card.png" });
await b.close();
