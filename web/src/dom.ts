type Child = Node | string;
export function h<K extends keyof HTMLElementTagNameMap>(tag: K, attrs: Record<string, string> = {}, ...children: Child[]) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  e.append(...children);
  return e;
}
export function s(tag: string, attrs: Record<string, string | number> = {}, text = "") {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, String(v));
  e.textContent = text;
  return e;
}
export const byId = (id: string) => document.getElementById(id)!;

/** A group of choices kept in the URL, so any view can be shared. */
export function choice(name: string, legend: string, options: [string, string][], onChange: () => void) {
  const asked = new URLSearchParams(location.search).get(name);
  let value = options.some(([k]) => k === asked) ? asked! : options[0]![0];
  const group = h("fieldset", { "aria-label": legend });
  for (const [key, label] of options) {
    const input = h("input", { type: "radio", name, value: key });
    input.checked = key === value;
    input.addEventListener("change", () => {
      value = key;
      const url = new URL(location.href);
      url.searchParams.set(name, key);
      history.replaceState(null, "", url);
      onChange();
    });
    group.append(h("label", {}, input, h("span", {}, label)));
  }
  byId("filters").append(group);
  return () => value;
}

export function showAge(when: string, limitHours: number, what: string) {
  const hours = (Date.now() - Date.parse(when)) / 3.6e6;
  const notice = byId("stale");
  notice.hidden = hours <= limitHours;
  notice.textContent = hours < 48 ? `${what} is ${Math.floor(hours)} hours old. Updates may be delayed.` : `${what} is ${Math.floor(hours / 24)} days old. Updates may be delayed.`;
}

/** Show the page. Until this runs only the heading is visible, so nothing jumps while data loads. */
export const ready = () => document.querySelector(".loading")?.classList.remove("loading");

const formats = new Map<string, Intl.DateTimeFormat>();
/** Same result as toLocaleString, but a formatter is slow to make, so each kind is made once. */
export function when(t: number | string, options: Intl.DateTimeFormatOptions, locale = "en-US") {
  const key = locale + JSON.stringify(options);
  if (!formats.has(key)) formats.set(key, new Intl.DateTimeFormat(locale, options));
  return formats.get(key)!.format(new Date(t));
}
