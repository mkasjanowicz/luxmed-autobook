/* Hash router. Routes map to a name, params, a tab (for navigation highlighting) and a depth
   (for push/pop transitions). Legacy hashes such as #settings/account keep working. */

const SETTINGS_SECTIONS = ["account", "appearance", "calendar", "login", "security", "about"];

export function parse(hash) {
  const path = String(hash || "").replace(/^#\/?/, "").split(/[?#]/)[0];
  const parts = path.split("/").filter(Boolean).map((part) => decodeURIComponent(part));
  const [head, second, third] = parts;
  switch (head) {
    case undefined:
    case "overview":
      return route("overview", "overview", 0);
    case "searches":
      if (second === "new") return route("editor", "searches", 2, { id: null });
      if (second && third === "edit") return route("editor", "searches", 2, { id: second });
      if (second) return route("search", "searches", 1, { id: second });
      return route("searches", "searches", 0);
    case "bookings":
      if (second) return route("booking", "bookings", 1, { id: second });
      return route("bookings", "bookings", 0);
    case "activity":
      return route("activity", "activity", 0);
    case "settings":
      if (second && SETTINGS_SECTIONS.includes(second)) return route("settings", "settings", 1, { section: second });
      return route("settings", "settings", 0, { section: null });
    default:
      return route("notFound", null, 0);
  }
}

function route(name, tab, depth, params = {}) {
  return { name, tab, depth, params };
}

export function href(name, params = {}) {
  switch (name) {
    case "overview": return "#overview";
    case "searches": return "#searches";
    case "search": return `#searches/${encodeURIComponent(params.id)}`;
    case "newSearch": return "#searches/new";
    case "editSearch": return `#searches/${encodeURIComponent(params.id)}/edit`;
    case "bookings": return "#bookings";
    case "booking": return `#bookings/${encodeURIComponent(params.id)}`;
    case "activity": return "#activity";
    case "settings": return params.section ? `#settings/${params.section}` : "#settings";
    default: return "#overview";
  }
}

export { SETTINGS_SECTIONS };
