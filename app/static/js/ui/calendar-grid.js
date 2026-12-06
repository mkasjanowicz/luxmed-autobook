/* Coverage calendar: date range × chosen weekdays − excluded days, as a month grid.
   Tapping a searched day excludes it; tapping an excluded day brings it back.
   Keyboard: arrows move by day/week, Home/End by row, Enter/Space toggles. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { dayNumber, longDate, monthShort } from "../core/format.js";
import { coverage } from "../domain/watch.js";

function cellLabel(cell) {
  const date = longDate(cell.day);
  if (!cell.inRange) return `${date}, ${t("coverage.outside")}`;
  if (cell.past) return `${date}, ${t("coverage.past")}`;
  if (cell.excluded) return `${date}, ${t("coverage.excludedState")}`;
  if (cell.idle) return `${date}, ${t("coverage.idleState")}`;
  return `${date}, ${t("coverage.searchedState")}`;
}

export function calendarGrid(draft, today, { focusDay = "" } = {}) {
  const cells = coverage(draft, today);
  if (!cells.length) return html`<p class="hint">${t("coverage.pickDates")}</p>`;
  const weeks = [];
  for (let index = 0; index < cells.length; index += 7) weeks.push(cells.slice(index, index + 7));
  const toggleable = (cell) => cell.inRange && !cell.past && !cell.idle;
  const focusTarget = cells.find((cell) => cell.day === focusDay && toggleable(cell)) || cells.find(toggleable) || cells.find((cell) => cell.inRange);
  return html`<div class="coverage" role="grid" aria-label="${t("coverage.label")}" aria-describedby="coverage-help">
    <div class="coverage-row coverage-head" role="row">${[0, 1, 2, 3, 4, 5, 6].map((day) => html`<span role="columnheader" class="coverage-weekday" title="${t(`days.long.${day}`)}">${t(`days.short.${day}`)}</span>`)}</div>
    ${weeks.map((week) => html`<div class="coverage-row" role="row">${week.map((cell) => {
      const state = !cell.inRange ? "outside" : cell.past ? "past" : cell.excluded ? "excluded" : cell.idle ? "idle" : "searched";
      const showMonth = cell.inRange && (cell.day === draft.date_from || cell.day.endsWith("-01"));
      return html`<span role="gridcell" class="coverage-cell">
        <button type="button" class="coverage-day is-${state}${cell.day === today ? " is-today" : ""}" data-day="${cell.day}" data-action="toggle-day"
          tabindex="${cell === focusTarget ? "0" : "-1"}" aria-label="${cellLabel(cell)}"
          ${toggleable(cell) ? html`aria-pressed="${String(cell.excluded)}"` : html`aria-disabled="true"`}>
          ${showMonth ? html`<span class="coverage-month">${monthShort(cell.day)}</span>` : ""}<span class="coverage-num">${dayNumber(cell.day)}</span>
        </button>
      </span>`;
    })}</div>`)}
  </div>`;
}

/** Keyboard navigation inside a rendered grid. Call once per container. */
export function bindGridKeys(container) {
  container.addEventListener("keydown", (event) => {
    const current = event.target.closest(".coverage-day");
    if (!current) return;
    const buttons = [...container.querySelectorAll(".coverage-day")];
    const index = buttons.indexOf(current);
    const moves = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 7, ArrowUp: -7 };
    let next = null;
    if (event.key in moves) next = index + moves[event.key];
    else if (event.key === "Home") next = index - (index % 7);
    else if (event.key === "End") next = index - (index % 7) + 6;
    else if (event.key === " " || event.key === "Enter") {
      event.preventDefault();
      current.click();
      return;
    }
    if (next === null) return;
    event.preventDefault();
    const target = buttons[Math.max(0, Math.min(buttons.length - 1, next))];
    for (const button of buttons) button.tabIndex = -1;
    target.tabIndex = 0;
    target.focus();
  });
}
