/* In-memory application state. Nothing here is persisted: patient data and session
   material disappear with the page. */

export const state = {
  booted: false,
  status: { setup: false, demo: false, version: "", passwordLogin: true, oidcEnabled: false, oidcLabel: "", headerAuth: false },
  user: null,
  authMethod: "password",
  route: { name: "overview", params: {} },
  loaded: false,
  online: true,
  stale: false,
  dashboard: null,
  connection: { status: "disconnected" },
  watches: [],
  bookings: [],
  events: [],
  slots: {},
  calendarSettings: null,
  authSettings: null,
  updateInfo: null,
  filters: { searches: "running", bookings: "all", activity: "all", query: "" },
};

const listeners = new Set();

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function update(patch) {
  Object.assign(state, patch);
  for (const listener of listeners) listener(state);
}

export function resetSession() {
  Object.assign(state, {
    user: null, loaded: false, dashboard: null, connection: { status: "disconnected" }, watches: [], bookings: [], events: [],
    slots: {}, calendarSettings: null, authSettings: null, updateInfo: null, stale: false,
  });
}

export const findWatch = (id) => state.watches.find((watch) => String(watch.id) === String(id));
export const findBooking = (id) => state.bookings.find((booking) => String(booking.id) === String(id));
