# Indiana Forecast Check

How accurate are weather forecasts in Indiana, and do human forecasters beat the models? **[weather.sharlay.com](https://weather.sharlay.com)**

[![Check](https://github.com/PythonWielder/forecast-check/actions/workflows/check.yml/badge.svg)](https://github.com/PythonWielder/forecast-check/actions/workflows/check.yml)

The site shows the current National Weather Service forecast for five Indiana cities, and how far off GFS model forecasts have been since March 2021. It is under construction: [PROGRESS.md](PROGRESS.md) lists what exists and what comes next.

- [Where the data comes from](docs/SOURCES.md)
- [How forecasts are compared with reality](docs/METHODOLOGY.md)
- [The full plan](WEATHER_DASHBOARD_SPEC.md)

## Run it locally

Needs Node.js 26. Uses saved sample data.

```
cd web
npm ci
npm run build
node serve.mjs
```

Then open http://localhost:4173

## Credits

Forecasts and observations: National Weather Service and NOAA. Past model forecasts: [Open-Meteo.com](https://open-meteo.com/), CC BY 4.0. Not affiliated with or endorsed by NOAA or the National Weather Service. Built with Claude Code.
