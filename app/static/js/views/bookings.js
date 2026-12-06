/* Visits: agenda of upcoming confirmed visits, items to verify, past and failed attempts. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { dateTime, longDateYear, monthLong, priceLabel, relativeFuture, time } from "../core/format.js";
import { findBooking, findWatch, state } from "../core/store.js";
import { href } from "../core/router.js";
import { icon } from "../ui/icons.js";
import { button, empty, kv, leaf, notice, pageHead, sectionHead, skeletonRows, status } from "../ui/components.js";
import { isRemote, modeLabel } from "../domain/watch.js";
import { bookingPlace, bookingStatus, groupBookings, isUpcoming } from "../domain/booking.js";
import { bookingRow } from "./parts.js";

const PORTAL = "https://portalpacjenta.luxmed.pl/";

function byMonth(bookings) {
  const groups = new Map();
  for (const booking of bookings) {
    const key = monthLong(booking.starts_at);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(booking);
  }
  return [...groups.entries()];
}

export const bookingsView = {
  title: () => t("nav.bookings"),
  live: true,
  render() {
    if (!state.loaded) return html`${pageHead({ title: t("nav.bookings") })}${skeletonRows(3)}`;
    const groups = groupBookings(state.bookings);
    const sub = groups.upcoming.length ? t("bookings.sub.upcoming", { count: groups.upcoming.length }) : t("bookings.sub.none");
    if (!state.bookings.length) {
      return html`${pageHead({ title: t("nav.bookings"), sub })}<div class="list">${empty({
        centered: true, iconName: "calendarCheck", title: t("bookings.empty.title"), text: t("bookings.empty.text"),
        action: button(t("bookings.empty.action"), { href: "#searches", size: "sm" }),
      })}</div>`;
    }
    return html`${pageHead({ title: t("nav.bookings"), sub })}
      <div class="page-stack narrow">
        ${groups.attention.length ? html`<section class="section" aria-labelledby="verify-title">
          ${sectionHead(t("bookings.verify"), { id: "verify-title" })}
          <div class="list">${groups.attention.map((booking) => bookingRow(booking))}</div>
        </section>` : ""}
        <section class="section" aria-labelledby="upcoming-title">
          ${sectionHead(t("bookings.upcoming"), { id: "upcoming-title" })}
          ${groups.upcoming.length
            ? byMonth(groups.upcoming).map(([month, items]) => html`<h3 class="group-label">${month}</h3><div class="list">${items.map((booking) => bookingRow(booking))}</div>`)
            : html`<div class="list">${empty({ title: t("bookings.noUpcoming.title"), text: t("bookings.noUpcoming.text") })}</div>`}
        </section>
        ${groups.past.length ? html`<details class="disclosure section-disclosure">
          <summary>${icon("chevronRight")}<span>${t("bookings.past", { count: groups.past.length })}</span></summary>
          <div class="list">${groups.past.slice(0, 50).map((booking) => bookingRow(booking))}</div>
        </details>` : ""}
        ${groups.other.length ? html`<details class="disclosure section-disclosure">
          <summary>${icon("chevronRight")}<span>${t("bookings.other", { count: groups.other.length })}</span></summary>
          <div class="list">${groups.other.slice(0, 50).map((booking) => bookingRow(booking))}</div>
        </details>` : ""}
        <p class="footnote">${icon("info", "icon-sm")}<span>${t("bookings.cancelNote")}</span></p>
      </div>`;
  },
};

const stamp = (value) => new Date(value).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");

function googleLink(booking) {
  const end = booking.ends_at || new Date(new Date(booking.starts_at).getTime() + 30 * 60000).toISOString();
  const params = new URLSearchParams({
    action: "TEMPLATE",
    text: (state.status.demo ? "DEMO • " : "") + (booking.service_name || t("booking.defaultTitle")),
    dates: `${stamp(booking.starts_at)}/${stamp(end)}`,
    details: [booking.doctor_name, booking.message].filter(Boolean).join("\n"),
    location: isRemote(booking.mode) ? modeLabel(booking.mode) : booking.facility_name || "",
  });
  return `https://calendar.google.com/calendar/render?${params}`;
}

export const bookingView = {
  title: () => findBooking(state.route.params.id)?.service_name || t("nav.bookings"),
  live: true,
  topbar: () => ({ back: { href: "#bookings", label: t("nav.bookings") } }),
  render() {
    if (!state.loaded) return html`<div class="loading-line" role="status"><span class="spinner"></span>${t("common.loading")}</div>`;
    const booking = findBooking(state.route.params.id);
    if (!booking) return html`${pageHead({ title: t("booking.notFound.title") })}<div class="list">${empty({ title: t("booking.notFound.title"), text: t("booking.notFound.text"), action: button(t("nav.bookings"), { href: "#bookings", size: "sm" }) })}</div>`;
    const meta = bookingStatus(booking.status);
    const watch = booking.watch_id ? findWatch(booking.watch_id) : null;
    const confirmed = booking.status === "confirmed";
    const upcoming = isUpcoming(booking);
    const range = booking.starts_at ? `${time(booking.starts_at)}${booking.ends_at ? `–${time(booking.ends_at)}` : ""}` : "—";
    const notes = [];
    if (booking.status === "uncertain" || booking.status === "pending") {
      notes.push(notice({
        tone: "warning", title: t("booking.uncertain.title"), text: booking.message || t("booking.uncertain.text"),
        actions: html`${button(t("booking.uncertain.verify"), { action: "verify-booking", variant: "primary", size: "sm", data: { id: booking.id } })}${booking.status === "uncertain" ? button(t("booking.uncertain.resolve"), { action: "resolve-booking", size: "sm", data: { id: booking.id } }) : ""}`,
      }));
    }
    if (booking.status === "failed") notes.push(notice({ tone: "danger", title: t("booking.failed.title"), text: booking.message || t("booking.failed.text") }));
    if (booking.status === "not_booked") notes.push(notice({ tone: "info", title: t("booking.notBooked.title"), text: booking.message || t("booking.notBooked.text") }));
    if (confirmed && booking.mode === "phone") notes.push(notice({ tone: "info", iconName: "phone", text: t("booking.phoneNote") }));
    if (confirmed && booking.mode === "video") notes.push(notice({ tone: "info", iconName: "video", text: t("booking.videoNote") }));
    return html`${pageHead({ title: booking.service_name || booking.watch_name, sub: confirmed ? (upcoming ? relativeFuture(booking.starts_at) : t("booking.past")) : "" })}
      <div class="page-stack narrow">
        <div class="list visit-hero">
          ${leaf(booking.starts_at, { large: true, tone: confirmed && upcoming ? "success" : "", muted: !confirmed || !upcoming })}
          <div class="visit-when">
            <p class="visit-date">${booking.starts_at ? longDateYear(booking.starts_at) : "—"}</p>
            <p class="visit-time num">${range}</p>
            ${!confirmed ? status(meta.tone, meta.label) : html`<span class="status tone-success">${meta.label}</span>`}
          </div>
        </div>
        ${notes.length ? html`<div class="attention-list">${notes}</div>` : ""}
        ${confirmed && upcoming ? html`<section class="section" aria-labelledby="calendar-title">
          ${sectionHead(t("booking.addToCalendar"), { id: "calendar-title" })}
          <div class="button-row">
            ${button(t("booking.google"), { href: googleLink(booking), iconName: "external", attrs: html`target="_blank" rel="noopener noreferrer"` })}
            ${button(t("booking.ics"), { href: `/api/bookings/${encodeURIComponent(booking.id)}/calendar.ics`, iconName: "download", attrs: html`download` })}
          </div>
        </section>` : ""}
        <section class="section" aria-labelledby="details-title">
          ${sectionHead(t("booking.details"), { id: "details-title" })}
          <div class="list list-pad">${kv([
            [t("booking.doctor"), booking.doctor_name || t("booking.doctorUnknown")],
            [isRemote(booking.mode) ? t("booking.form") : t("booking.place"), bookingPlace(booking)],
            [t("booking.price"), priceLabel(booking)],
            [t("booking.search"), watch ? html`<a href="${href("search", { id: watch.id })}">${watch.name}</a>` : booking.watch_name || "—"],
            booking.provider_booking_id && [t("booking.reference"), html`<span class="num">${booking.provider_booking_id}</span>`],
            [t("booking.created"), dateTime(booking.created_at)],
            booking.message && confirmed && [t("booking.message"), booking.message],
          ])}</div>
        </section>
        <div class="button-row">${button(t("booking.portal"), { href: PORTAL, iconName: "external", variant: "quiet", attrs: html`target="_blank" rel="noopener noreferrer"` })}</div>
        <p class="footnote">${icon("info", "icon-sm")}<span>${t("bookings.cancelNote")}</span></p>
      </div>`;
  },
};
