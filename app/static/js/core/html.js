/* Escaping template literal. Every interpolation is escaped unless it is already SafeHtml. */

export class SafeHtml {
  constructor(value) {
    this.value = value;
  }
  toString() {
    return this.value;
  }
}

const ENTITIES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;", "`": "&#96;" };

export function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"'`]/g, (char) => ENTITIES[char]);
}

export function raw(value) {
  return value instanceof SafeHtml ? value : new SafeHtml(String(value ?? ""));
}

function interpolate(value) {
  if (value === null || value === undefined || value === false || value === true) return "";
  if (value instanceof SafeHtml) return value.value;
  if (Array.isArray(value)) return value.map(interpolate).join("");
  return escapeHtml(value);
}

export function html(strings, ...values) {
  let out = strings[0];
  for (let index = 0; index < values.length; index += 1) out += interpolate(values[index]) + strings[index + 1];
  return new SafeHtml(out);
}

export function join(items, separator = "") {
  return new SafeHtml(items.filter((item) => item !== null && item !== undefined && item !== false).map(interpolate).join(interpolate(separator)));
}

export function classes(...names) {
  return names.flat().filter(Boolean).join(" ");
}
