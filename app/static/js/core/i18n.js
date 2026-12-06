/* Message lookup with interpolation and CLDR plural categories. Add a locale by
   creating locales/<code>.js with the same keys and registering it below. */
import pl from "../locales/pl.js";

const catalogs = { pl };
let locale = "pl";
let messages = catalogs[locale];
let pluralRules = new Intl.PluralRules(locale);

export function setLocale(code) {
  if (!catalogs[code]) return;
  locale = code;
  messages = catalogs[code];
  pluralRules = new Intl.PluralRules(code);
}

export function getLocale() {
  return locale;
}

export function intlLocale() {
  return messages.meta?.intl || locale;
}

function lookup(key) {
  return key.split(".").reduce((node, part) => (node && typeof node === "object" ? node[part] : undefined), messages);
}

export function has(key) {
  return lookup(key) !== undefined;
}

function fill(template, vars) {
  return template.replace(/\{(\w+)\}/g, (match, name) => (vars[name] === undefined || vars[name] === null ? match : String(vars[name])));
}

/** t("searches.title") or t("count.searches", { count: 3 }) for plural objects. */
export function t(key, vars = {}) {
  const value = lookup(key);
  if (value === undefined) return key;
  if (typeof value === "string") return fill(value, vars);
  if (typeof value === "object" && "count" in vars) {
    const category = pluralRules.select(Number(vars.count));
    const form = value[category] ?? value.other ?? value.many;
    return fill(form, { ...vars, count: formatCount(vars.count) });
  }
  return key;
}

export function formatCount(value) {
  return Number(value).toLocaleString(intlLocale());
}
