/* Delegated actions shared across screens. */
import { t } from "../core/i18n.js";
import { api } from "../core/api.js";
import { findBooking, findWatch, state } from "../core/store.js";
import { href } from "../core/router.js";
import { busy, on, refresh } from "../core/app.js";
import { notice } from "../ui/components.js";
import { confirmSheet, openMenu, toast } from "../ui/overlays.js";
import { LOCKED_STATUSES } from "../domain/watch.js";

async function changeWatch(id, verb, button) {
  await busy(button, async () => {
    try {
      await api(`/watches/${encodeURIComponent(id)}/${verb}`, { method: "POST", body: {} });
      await refresh({ quiet: true });
      toast(t(`toast.${verb}`));
    } catch (error) {
      toast(error.message, { type: "error" });
    }
  });
}

function archiveWatch(id) {
  const watch = findWatch(id);
  if (!watch) return;
  confirmSheet({
    title: t("archive.title"),
    text: t("archive.text", { name: watch.name }),
    confirmLabel: t("archive.confirm"),
    danger: true,
    onConfirm: async () => {
      await api(`/watches/${encodeURIComponent(id)}`, { method: "DELETE" });
      await refresh({ quiet: true });
      toast(t("toast.archived"));
      if (state.route.name === "search") location.hash = "#searches";
    },
  });
}

export function watchMenuItems(watch, { context = "list" } = {}) {
  const locked = LOCKED_STATUSES.has(watch.status);
  const canResume = ["paused", "error", "needs_auth"].includes(watch.status) && !watch.account_mismatch;
  return [
    context !== "detail" && { label: t("actions.open"), icon: "chevronRight", href: href("search", { id: watch.id }) },
    ["active", "paused"].includes(watch.status) && { label: t("actions.checkNow"), icon: "refresh", run: () => changeWatch(watch.id, "check") },
    !locked && { label: t("actions.edit"), icon: "edit", href: href("editSearch", { id: watch.id }) },
    watch.status === "active" && { label: t("actions.pause"), icon: "pause", run: () => changeWatch(watch.id, "pause") },
    canResume && { label: t("actions.resume"), icon: "play", run: () => changeWatch(watch.id, "resume") },
    watch.status !== "archived" && watch.status !== "verification_required" && "separator",
    watch.status !== "archived" && watch.status !== "verification_required" && { label: t("actions.archive"), icon: "archive", danger: true, run: () => archiveWatch(watch.id) },
  ];
}

async function copyText(value, field) {
  if (!value) return;
  try {
    await navigator.clipboard.writeText(value);
  } catch {
    field?.focus();
    field?.select?.();
    document.execCommand("copy");
  }
  toast(t("toast.copied"));
}

on({
  "pause-watch": (target) => changeWatch(target.dataset.id, "pause", target),
  "resume-watch": (target) => changeWatch(target.dataset.id, "resume", target),
  "check-watch": (target) => changeWatch(target.dataset.id, "check", target),
  "archive-watch": (target) => archiveWatch(target.dataset.id),
  "watch-menu": (target) => {
    const watch = findWatch(target.dataset.id);
    if (watch) openMenu(target, watchMenuItems(watch, { context: target.dataset.context }), { title: watch.name });
  },
  "toggle-password": (target) => {
    const input = document.getElementById(target.dataset.target);
    if (!input) return;
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    target.setAttribute("aria-pressed", String(show));
    target.setAttribute("aria-label", show ? t("common.hidePassword") : t("common.showPassword"));
  },
  "copy-field": (target) => {
    const field = document.getElementById(target.dataset.target);
    copyText(field?.value || field?.textContent || "", field);
  },
  "verify-booking": (target) => busy(target, async () => {
    try {
      const booking = await api(`/bookings/${encodeURIComponent(target.dataset.id)}/verify`, { method: "POST", body: {} });
      await refresh({ quiet: true });
      if (booking.status === "confirmed") toast(t("toast.verified"), { type: "success" });
      else toast(t("toast.stillUncertain"), { type: "warning" });
    } catch (error) {
      toast(error.message, { type: "error" });
    }
  }),
  "resolve-booking": (target) => {
    const booking = findBooking(target.dataset.id);
    if (!booking) return;
    confirmSheet({
      title: t("resolve.title"),
      body: notice({ tone: "warning", text: t("resolve.text") }),
      checkbox: t("resolve.checkbox"),
      confirmLabel: t("resolve.confirm"),
      danger: true,
      onConfirm: async () => {
        await api(`/bookings/${encodeURIComponent(booking.id)}/resolve`, { method: "POST", body: { outcome: "not_booked" } });
        await refresh({ quiet: true });
        toast(t("toast.resolved"));
      },
    });
  },
});
