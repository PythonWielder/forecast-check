// Page shells. Content comes from the data files, so a page never needs a rebuild to stay current.
const csp = "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'";

const shell = ({ path, title, description, body, script, css }) => `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="${csp}">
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
  <link rel="stylesheet" href="${css}">
  <script type="module" src="${script}"></script>
</head>
<body>
  <nav aria-label="Main">
    <a class="brand" href="/">Indiana Forecast Check</a>
    <a href="/"${path === "/" ? ' aria-current="page"' : ""}>Now</a>
    <a href="/history/"${path === "/history/" ? ' aria-current="page"' : ""}>Look back</a>
    <a href="/accuracy/"${path === "/accuracy/" ? ' aria-current="page"' : ""}>Accuracy</a>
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

export const pages = (assets) => ({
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
