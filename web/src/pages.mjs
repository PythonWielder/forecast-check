// Page shells. Content comes from the data files, so a page never needs a rebuild to stay current.
import { PRESETS } from "./presets.ts";

const csp = "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'";
// Explore runs WebAssembly, and its chart library starts workers from memory and styles its own parts. Still no eval and no other sites.
// The hash allows one line of the pivot table's own, which widens a filter box as you type: this.parentNode.dataset.value=this.value
const exploreCsp = csp.replace("script-src 'self'", "script-src 'self' 'wasm-unsafe-eval' blob: 'unsafe-hashes' 'sha256-ql0fd2+U9UEu870FX0Rf6Z8yqUKlNLSDxPI1ipIxack='; worker-src 'self' blob:").replace("style-src 'self'", "style-src 'self' 'unsafe-inline'");

const shell = ({ path, title, description, body, script, css, policy = csp }) => `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="${policy}">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${title}</title>
  <meta name="description" content="${description}">
  <link rel="canonical" href="https://weather.sharlay.com${path}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="Indiana Forecast Check">
  <meta property="og:title" content="${title}">
  <meta property="og:description" content="${description}">
  <meta property="og:url" content="https://weather.sharlay.com${path}">
  <meta property="og:image" content="https://weather.sharlay.com/card.png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:image:alt" content="Average forecast miss, growing from one to seven days ahead">
  <meta name="twitter:card" content="summary_large_image">
  <link rel="icon" href="/favicon.svg" type="image/svg+xml">
${[css].flat().map((c) => `  <link rel="stylesheet" href="${c}">\n`).join("")}  <script type="module" src="${script}"></script>
</head>
<body>
  <nav aria-label="Main">
    <a class="brand" href="/">Indiana Forecast Check</a>
    <a href="/"${path === "/" ? ' aria-current="page"' : ""}>Now</a>
    <a href="/history/"${path === "/history/" ? ' aria-current="page"' : ""}>Look back</a>
    <a href="/accuracy/"${path === "/accuracy/" ? ' aria-current="page"' : ""}>Accuracy</a>
    <a href="/explore/"${path === "/explore/" ? ' aria-current="page"' : ""}>Explore</a>
    <a href="/pipeline/"${path === "/pipeline/" ? ' aria-current="page"' : ""}>Pipeline</a>
  </nav>
  <main>${body}
    <noscript><p>This page needs JavaScript to load the latest data. For forecasts, visit <a href="https://www.weather.gov">weather.gov</a>.</p></noscript>
  </main>
  <footer>
    <p>Forecasts and observations: National Weather Service and NOAA. Past model forecasts: <a href="https://open-meteo.com/">Weather data by Open-Meteo.com</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>), summarized here. MOS and airport report archives: <a href="https://mesonet.agron.iastate.edu/">Iowa Environmental Mesonet</a>. Not affiliated with or endorsed by NOAA or the National Weather Service.</p>
    <p><a href="https://github.com/PythonWielder/forecast-check">Source code</a> by <a href="https://dan.sharlay.com">Dan Sharlay</a></p>
  </footer>
</body>
</html>
`;

export const pages = ({ explore, ...assets }) => ({
  "index.html": shell({
    ...assets, path: "/", title: "Indiana Forecast Check",
    description: "The current National Weather Service forecast for five Indiana cities, and how accurate forecasts there turn out to be.",
    body: `
    <div id="now" class="sheet loading">
      <h1 id="title">Indiana weather</h1>
      <div class="filters" id="filters"></div>
      <p class="notice" id="stale" role="status" hidden></p>
      <p id="latest"></p>
      <div id="hourly" hidden></div>
      <h2>Next seven days</h2>
      <ol class="days" id="days"></ol>
      <p class="small" id="times"></p>
      <p><a href="https://www.weather.gov">Check weather.gov for warnings and safety information</a></p>
    </div>
    <aside class="headline" id="headline" hidden></aside>`,
  }),
  "accuracy/index.html": shell({
    ...assets, path: "/accuracy/", title: "Accuracy – Indiana Forecast Check",
    description: "How far off weather forecasts are in Indiana, by days ahead, city, month and chance of rain.",
    body: `
    <div id="accuracy" class="sheet loading">
      <h1 id="takeaway">How accurate are the forecasts?</h1>
      <div class="filters" id="filters"></div>
      <p class="notice" id="stale" role="status" hidden></p>
      <figure id="by-lead"></figure>
      <figure id="people" hidden></figure>
      <div class="charts" id="more"></div>
    </div>`,
  }),
  "history/index.html": shell({
    ...assets, path: "/history/", title: "Look back – Indiana Forecast Check",
    description: "What the weather was in past years in five Indiana cities, and what was forecast for any day since 2021.",
    body: `
    <div id="history" class="sheet loading">
      <h1 id="takeaway">The same week in past years</h1>
      <div class="filters" id="filters"></div>
      <div class="pick" id="pick"></div>
      <p class="notice" id="stale" role="status" hidden></p>
      <div id="weeks"></div>
    </div>`,
  }),
  "explore/index.html": shell({
    ...explore, policy: exploreCsp, path: "/explore/", title: "Explore – Indiana Forecast Check",
    description: "Pivot, chart and query more than a million scored weather forecasts for Indiana, right in the browser.",
    body: `
    <div id="explore" class="sheet">
      <h1>Explore the forecasts</h1>
      <p>Every scored forecast since 2021, ready to regroup, filter, chart or query. Start with one of these:</p>
      <div class="filters" id="presets"><fieldset aria-label="Ready-made views">${Object.entries(PRESETS).map(([k, p]) => `<label><input type="radio" name="view" value="${k}"><span>${p.name}</span></label>`).join("")}</fieldset></div>
      <p class="notice" id="stale" role="status" hidden></p>
      <div id="loader"><p id="load-status" role="status">Loading…</p><progress id="progress" max="100" value="0" aria-labelledby="load-status"></progress></div>
      <div id="tools" hidden>
        <p id="about" role="status"></p>
        <p class="small small-screen">To build your own views, use a larger screen. The ready-made views and SQL work here.</p>
        <perspective-viewer id="viewer" theme="Pro Light"></perspective-viewer>
        <div class="pick"><button id="copy" type="button">Copy link to this view</button><button id="csv" type="button">Download CSV</button><span id="said" role="status"></span></div>
        <details>
          <summary>What the columns mean</summary>
          <dl class="meanings">
            <dt>source</dt><dd>NWS is the official National Weather Service forecast, which people edit. GFS and MOS are computer forecasts. Normal is the long-term average for the date, and Repeat copies the last complete day.</dd>
            <dt>forecast, actual</dt><dd>Temperatures in °F. Rain chances in percent, where an actual of 100 means it rained and 0 means it did not.</dd>
            <dt>error</dt><dd>Forecast minus actual. Above zero is too warm.</dd>
            <dt>miss</dt><dd>How far off, ignoring direction.</dd>
            <dt>squared_error</dt><dd>The error times itself. Its average is the mean squared error, not RMSE: use the SQL example for that.</dd>
            <dt>all_sources</dt><dd>True when every forecaster covered the case. Filter on it to compare them fairly.</dd>
            <dt>measure</dt><dd>Keep to one kind at a time. Averaging temperatures with rain chances means nothing.</dd>
          </dl>
        </details>
        <h2>Ask with SQL</h2>
        <p>The table is called <code>forecasts</code>. Everything runs in your browser, so nothing here can break the site.</p>
        <div class="pick"><label for="examples">Example</label><select id="examples"></select></div>
        <textarea id="sql" rows="11" spellcheck="false" autocapitalize="off" autocomplete="off" aria-label="SQL query"></textarea>
        <div class="pick"><button id="run" type="button" disabled>Run</button><button id="sql-csv" type="button" disabled>Download result</button><span id="sql-status" role="status"></span></div>
        <div id="result" class="scroll" tabindex="0" role="region" aria-label="Query result" hidden></div>
      </div>
    </div>`,
  }),
  "pipeline/index.html": shell({
    ...assets, path: "/pipeline/", title: "Pipeline – Indiana Forecast Check",
    description: "Whether the data behind Indiana Forecast Check is arriving, current and passing its checks.",
    body: `
    <div id="pipeline" class="sheet loading">
      <h1 id="takeaway">Pipeline status</h1>
      <p class="notice" id="stale" role="status" hidden></p>
      <div id="status"></div>
    </div>`,
  }),
  "404.html": shell({
    ...assets, path: "/404.html", title: "Page not found – Indiana Forecast Check", description: "Page not found.",
    body: `
    <div class="sheet"><h1>Page not found</h1><p><a href="/">See the current forecast</a></p></div>`,
  }),
});
