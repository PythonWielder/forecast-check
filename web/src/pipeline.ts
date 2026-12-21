import { Pipeline, SOURCE_NAMES, loadLive, loadManifest, loadPipeline } from "./data";
import { byId, h, showAge } from "./dom";

const MARKS = { good: "✓", partial: "!", missed: "×" } as const;
const LABELS = { good: "Good", partial: "Partial", missed: "Missed" } as const;
const day = (iso: string, long = true) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric", ...(long && { year: "numeric" }) });
const ago = (hours: number) => hours < 1 ? "under an hour" : hours < 48 ? `${Math.floor(hours)} hour${Math.floor(hours) === 1 ? "" : "s"}` : `${Math.floor(hours / 24)} days`;

/** The daily jobs have until the next day's run; the hourly one has three hours. */
function late(p: Pipeline) {
  return p.parts.filter((x) => (Date.now() - Date.parse(x.last_good)) / 3.6e6 > (x.name.includes("hourly") ? 3 : 26));
}

function table(label: string, head: string[], rows: string[][]) {
  return h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": label }, h("table", { class: "plain" },
    h("thead", {}, h("tr", {}, ...head.map((t) => h("th", { scope: "col" }, t)))),
    h("tbody", {}, ...rows.map(([first, ...rest]) => h("tr", {}, h("th", { scope: "row" }, first!), ...rest.map((t) => h("td", {}, t)))))));
}

/** The status file is written once a day. The hourly forecast and the results carry newer times of their own, so read those too. */
async function latest() {
  const [p, live, build] = await Promise.all([loadPipeline(), loadLive().catch(() => null), loadManifest().catch(() => null)]);
  const newest = (name: string, at: string | undefined) => {
    const part = p.parts.find((x) => x.name.includes(name));
    if (part && at && Date.parse(at) > Date.parse(part.last_good)) part.last_good = at;
  };
  // The hourly part is only as good as its oldest city
  const updated = Object.values(live?.cities ?? {}).map((c) => c.forecast?.updated_at);
  if (updated.length && updated.every((t) => t)) newest("hourly", updated.sort()[0]);
  newest("daily update", build?.built_at);
  if (build) [p.sources, p.results_at] = [build.sources, build.built_at];
  return p;
}

export async function pipelinePage() {
  const p = await latest(), behind = late(p);
  const hours = (iso: string) => (Date.now() - Date.parse(iso)) / 3.6e6;
  byId("takeaway").textContent = behind.length === 0 ? "Every part of the pipeline is working" : behind.length === 1 ? `${behind[0]!.name} is behind` : `${behind.length} parts of the pipeline are behind`;
  showAge(p.generated_at, 30, "This status");

  const count = (s: keyof typeof MARKS) => p.days.filter((d) => d.status === s).length;
  const note = h("p", { class: "small", id: "day-note", role: "status" });
  const pick = (d: Pipeline["days"][number]) => { note.textContent = `${day(d.date)}: ${LABELS[d.status].toLowerCase()}. ${d.note}.`; };
  const squares = p.days.map((d) => {
    const b = h("button", { type: "button", class: `day ${d.status}`, "aria-label": `${day(d.date)}: ${LABELS[d.status]}` }, MARKS[d.status]);
    for (const event of ["click", "focus", "pointerenter"]) b.addEventListener(event, () => pick(d));
    return h("li", {}, b);
  });
  if (p.days.length) pick(p.days.at(-1)!);

  byId("status").replaceChildren(
    h("h2", {}, "Last good run"),
    table("Last good run", ["Part", "Last worked"], p.parts.map((x) => [x.name, `${ago(hours(x.last_good))} ago`])),
    h("h2", {}, "Daily runs"),
    h("p", {}, `${count("good")} good, ${count("partial")} partial and ${count("missed")} missed since ${day(p.days[0]!.date)}. Missed model forecasts and records are caught up on the next good run.`),
    h("ol", { class: "calendar" }, ...squares), note,
    h("h2", {}, "Results by source"),
    table("Results by source", ["Source", "Rows", "Days covered"], Object.entries(p.sources).map(([k, s]) => [SOURCE_NAMES[k] ?? k, s.rows.toLocaleString("en-US"), `${day(s.first_date)} to ${day(s.last_date)}`])),
    h("h2", {}, "Data checks"),
    h("p", { class: "small" }, `Run on every update. If one fails, nothing new is published and the last good results stay up.${p.results_at ? ` Last passed ${ago(hours(p.results_at))} ago.` : ""}`),
    h("ul", { class: "checks" }, ...Object.keys(p.checks).map((c) => h("li", {}, c))),
    h("h2", {}, "Look inside"),
    h("ul", { class: "links" },
      ...([["Source code", "https://github.com/PythonWielder/forecast-check"], ["How forecasts are scored", "https://github.com/PythonWielder/forecast-check/blob/main/docs/METHODOLOGY.md"],
        ["Where the data comes from", "https://github.com/PythonWielder/forecast-check/blob/main/docs/SOURCES.md"], ["List of current data files", "/marts/v1/manifest.json"]] as const)
        .map(([text, href]) => h("li", {}, h("a", { href }, text)))));
}
