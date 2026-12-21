import { h, s } from "./dom";

export type Values = (number | null)[];
export const real = (v: Values) => v.filter((x): x is number => x != null);
export const narrow = () => window.matchMedia("(max-width: 40rem)").matches;
const H = 200, LEFT = 40, RIGHT = 10, TOP = 12, BOTTOM = 28;

export function frame(label: string, values: number[], count: number, ticks: [number, string][], width = 440, step = 10, unit = "°") {
  const low = Math.floor(Math.min(...values) / step) * step, high = Math.max(low + step, Math.ceil(Math.max(...values) / step) * step);
  const x = (i: number) => LEFT + 8 + (i / (count - 1)) * (width - LEFT - RIGHT - 16);
  const y = (v: number) => H - BOTTOM - ((v - low) / (high - low)) * (H - TOP - BOTTOM);
  const svg = s("svg", { viewBox: `0 0 ${width} ${H}`, role: "img", "aria-label": label });
  for (let v = low; v <= high; v += high - low > 5 * step ? 2 * step : step) svg.append(s("line", { class: v === 0 && low < 0 ? "grid zero" : "grid", x1: LEFT, x2: width - RIGHT, y1: y(v), y2: y(v) }), s("text", { x: LEFT - 6, y: y(v) + 4, "text-anchor": "end" }, `${v}${unit}`));
  for (const [i, text] of ticks) svg.append(s("text", { x: x(i), y: H - 8, "text-anchor": "middle" }, text));
  return { svg, x, y };
}

function draw(svg: Element, values: Values, style: string, x: (i: number) => number, y: (v: number) => number, dots = true) {
  let path = "", pen = false;
  values.forEach((v, i) => { if (v === null) pen = false; else { path += `${pen ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`; pen = true; } });
  svg.append(s("path", { class: `series ${style}`, d: path }));
  if (dots) values.forEach((v, i) => { if (v !== null) svg.append(s("circle", { class: `dot ${style}`, cx: x(i), cy: y(v), r: 4.5 })); });
}

const mark = (style: string) => {
  const key = s("svg", { viewBox: "0 0 16 4", "aria-hidden": "true" });
  key.append(s("line", { class: `key ${style}`, x1: 0, x2: 16, y1: 2, y2: 2 }));
  return key;
};

export interface Line { name: string; style: string; values: Values; plain?: boolean }
interface Options { title: string; ticks: string[]; lines: Line[]; read: (v: number | null) => string; step?: number; unit?: string; wide?: boolean; note?: string }

/** Lines over the same points. Pointing at the chart shows every line's value in the legend. The first line is drawn on top. */
export function lineChart({ title, ticks, lines, read, step, unit, wide, note }: Options) {
  const width = wide && !narrow() ? 900 : 440, last = ticks.length - 1;
  const values = lines.flatMap((l) => real(l.values));
  const figure = h("figure", wide ? { class: "wide" } : {});
  if (!values.length) { figure.append(h("figcaption", {}, h("strong", {}, title)), h("p", {}, "No records for these dates.")); return figure; }
  const { svg, x, y } = frame(`${title}. The same values are in a table on this page.`, values, ticks.length, ticks.map((t, i): [number, string] => [i, t]), width, step, unit);
  const cursor = s("line", { class: "cursor", y1: TOP, y2: H - BOTTOM, visibility: "hidden" });
  svg.append(cursor);
  for (const line of [...lines].reverse()) draw(svg, line.values, line.style, x, y, !line.plain);
  const legend = h("div", { class: "legend" });
  const readers = lines.filter((l) => real(l.values).length).map((line) => {
    const value = h("strong");
    legend.append(h("span", {}, mark(line.style), `${line.name} `, value));
    return (i: number | null) => { value.textContent = i === null ? "" : read(line.values[i] ?? null); };
  });
  svg.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect(), at = (((e as PointerEvent).clientX - r.left) * width) / r.width;
    const i = Math.min(last, Math.max(0, Math.round(((at - LEFT - 8) / (width - LEFT - RIGHT - 16)) * last)));
    cursor.setAttribute("x1", String(x(i))); cursor.setAttribute("x2", String(x(i))); cursor.setAttribute("visibility", "visible");
    readers.forEach((f) => f(i));
  });
  svg.addEventListener("pointerleave", () => { cursor.setAttribute("visibility", "hidden"); readers.forEach((f) => f(null)); });
  figure.append(h("figcaption", {}, h("strong", {}, title), ...(note ? [h("span", { class: "small" }, note)] : []), legend), svg as unknown as HTMLElement);
  return figure;
}

interface Group { name: string; bars: { style: string; name: string; value: number }[] }

/** Thin bars in groups, each with its value beside it. */
export function barChart(title: string, note: string, groups: Group[]) {
  const W = 440, left = 96, row = 40, max = Math.max(...groups.flatMap((g) => g.bars.map((b) => b.value)));
  const spoken = groups.map((g) => `${g.name}: ${g.bars.map((b) => `${b.name} ${b.value.toFixed(1)}°`).join(", ")}`).join(". ");
  const svg = s("svg", { viewBox: `0 0 ${W} ${groups.length * row}`, role: "img", "aria-label": `${title}. ${spoken}.` });
  groups.forEach((g, i) => {
    svg.append(s("text", { class: "name", x: 0, y: i * row + 24 }, g.name));
    const thick = (row - 10) / g.bars.length - 2;
    g.bars.forEach((b, j) => {
      const top = i * row + 5 + j * (thick + 2), long = (b.value / max) * (W - left - 44);
      const bar = s("path", { class: `fill ${b.style}`, d: `M${left} ${top}h${long - 4}q4 0 4 4v${thick - 8}q0 4 -4 4h${4 - long}z` });
      bar.append(s("title", {}, `${g.name}, ${b.name}: ${b.value.toFixed(1)}°`));
      svg.append(bar, s("text", { x: left + long + 6, y: top + thick / 2 + 4 }, `${b.value.toFixed(1)}°`));
    });
  });
  const legend = h("div", { class: "legend" }, ...groups[0]!.bars.map((b) => h("span", {}, mark(b.style), b.name)));
  return h("figure", {}, h("figcaption", {}, h("strong", {}, title), h("span", { class: "small" }, note), legend), svg as unknown as HTMLElement);
}
