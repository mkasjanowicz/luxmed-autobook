---
name: Luxmed AutoBook
description: A calm personal health agenda for a self-hosted LUX MED appointment watcher; time first, state before decoration.
colors:
  bg: "oklch(0.975 0.006 258)"
  bg-nav: "oklch(0.955 0.009 258)"
  surface: "oklch(1 0 0)"
  surface-2: "oklch(0.962 0.008 258)"
  surface-3: "oklch(0.935 0.011 258)"
  line: "oklch(0.915 0.01 258)"
  line-strong: "oklch(0.855 0.014 258)"
  ink: "oklch(0.235 0.04 264)"
  ink-2: "oklch(0.445 0.03 262)"
  ink-3: "oklch(0.525 0.026 260)"
  ink-disabled: "oklch(0.7 0.015 258)"
  accent: "oklch(0.52 0.175 262)"
  accent-hover: "oklch(0.465 0.17 263)"
  accent-press: "oklch(0.42 0.16 264)"
  accent-ink: "oklch(0.48 0.17 262)"
  accent-soft: "oklch(0.948 0.03 258)"
  accent-line: "oklch(0.83 0.075 260)"
  on-accent: "oklch(1 0 0)"
  success: "oklch(0.5 0.095 180)"
  success-soft: "oklch(0.955 0.028 176)"
  success-dot: "oklch(0.66 0.125 176)"
  warning: "oklch(0.52 0.12 60)"
  warning-soft: "oklch(0.966 0.038 84)"
  warning-dot: "oklch(0.76 0.15 72)"
  danger: "oklch(0.52 0.19 26)"
  danger-soft: "oklch(0.963 0.02 24)"
  danger-dot: "oklch(0.62 0.2 26)"
  neutral-dot: "oklch(0.7 0.02 258)"
  focus: "oklch(0.58 0.18 262)"
  selection: "oklch(0.88 0.06 258)"
  night-bg: "oklch(0.168 0.024 264)"
  night-bg-nav: "oklch(0.148 0.022 264)"
  night-surface: "oklch(0.205 0.026 264)"
  night-surface-2: "oklch(0.238 0.028 264)"
  night-surface-3: "oklch(0.275 0.03 264)"
  night-line: "oklch(0.285 0.026 264)"
  night-line-strong: "oklch(0.36 0.03 264)"
  night-ink: "oklch(0.955 0.008 258)"
  night-ink-2: "oklch(0.79 0.02 260)"
  night-ink-3: "oklch(0.69 0.022 260)"
  night-accent: "oklch(0.55 0.175 263)"
  night-accent-ink: "oklch(0.78 0.11 258)"
  night-accent-soft: "oklch(0.27 0.055 264)"
  night-success: "oklch(0.8 0.1 176)"
  night-success-soft: "oklch(0.255 0.04 190)"
  night-warning: "oklch(0.84 0.12 82)"
  night-danger: "oklch(0.78 0.13 24)"
  night-focus: "oklch(0.72 0.14 260)"
typography:
  display:
    fontFamily: "Onest, ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "1.875rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  numeral:
    fontFamily: "Onest, ui-sans-serif, system-ui, sans-serif"
    fontSize: "2.25rem"
    fontWeight: 620
    lineHeight: 1
    letterSpacing: "-0.02em"
    fontFeature: "tnum"
  headline:
    fontFamily: "Onest, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 620
    lineHeight: 1.2
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Onest, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 620
    lineHeight: 1.2
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Onest, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 420
    lineHeight: 1.5
  body-strong:
    fontFamily: "Onest, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 540
    lineHeight: 1.5
  label:
    fontFamily: "Onest, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 540
    lineHeight: 1.5
  meta:
    fontFamily: "Onest, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 420
    lineHeight: 1.5
  caption:
    fontFamily: "Onest, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 540
    lineHeight: 1.5
  leaf-weekday:
    fontFamily: "Onest, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 620
    lineHeight: 1
    letterSpacing: "0.02em"
rounded:
  sm: "6px"
  md: "10px"
  lg: "14px"
  full: "999px"
spacing:
  s-1: "4px"
  s-2: "8px"
  s-3: "12px"
  s-4: "16px"
  s-5: "20px"
  s-6: "24px"
  s-8: "32px"
  s-10: "40px"
  s-12: "48px"
  s-16: "64px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.md}"
    padding: "0 16px"
    height: "40px"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
  button-primary-active:
    backgroundColor: "{colors.accent-press}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.md}"
    padding: "0 16px"
    height: "40px"
  button-secondary-hover:
    backgroundColor: "{colors.surface-2}"
  button-quiet:
    backgroundColor: "transparent"
    textColor: "{colors.accent-ink}"
    rounded: "{rounded.md}"
    padding: "0 16px"
    height: "40px"
  button-quiet-hover:
    backgroundColor: "{colors.accent-soft}"
  button-plain:
    backgroundColor: "transparent"
    textColor: "{colors.ink-2}"
    rounded: "{rounded.md}"
    padding: "0 16px"
    height: "40px"
  button-sm:
    typography: "{typography.label}"
    padding: "0 12px"
    height: "32px"
  icon-button:
    backgroundColor: "transparent"
    textColor: "{colors.ink-2}"
    rounded: "{rounded.md}"
    size: "44px"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "40px"
  grouped-list:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.lg}"
  list-row:
    textColor: "{colors.ink}"
    padding: "12px 16px"
    height: "56px"
  notice:
    backgroundColor: "{colors.surface-2}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "12px 16px"
  notice-warning:
    backgroundColor: "{colors.warning-soft}"
    textColor: "{colors.warning}"
  notice-danger:
    backgroundColor: "{colors.danger-soft}"
    textColor: "{colors.danger}"
  date-leaf:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    width: "48px"
    height: "52px"
  date-leaf-large:
    typography: "{typography.numeral}"
    rounded: "{rounded.lg}"
    width: "72px"
    height: "80px"
  chip:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink-2}"
    typography: "{typography.label}"
    rounded: "{rounded.full}"
    padding: "0 12px"
    height: "32px"
  chip-selected:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.accent-ink}"
  day-toggle:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink-2}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    height: "44px"
  day-toggle-selected:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
  coverage-day-searched:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    rounded: "{rounded.sm}"
    height: "44px"
  segmented:
    backgroundColor: "{colors.surface-3}"
    rounded: "{rounded.md}"
    padding: "3px"
  segmented-selected:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    height: "32px"
  nav-link:
    textColor: "{colors.ink-2}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "38px"
  nav-link-current:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
  tab-bar:
    backgroundColor: "{colors.bg-nav}"
    textColor: "{colors.ink-3}"
    height: "56px"
  sheet:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    width: "480px"
  toast:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.bg}"
    typography: "{typography.meta}"
    rounded: "{rounded.md}"
    height: "48px"
  flow-bar:
    backgroundColor: "{colors.bg-nav}"
    padding: "12px 16px"
---

# Design System: Luxmed AutoBook

## Overview

**Creative North Star: "The Quiet Agenda"**

AutoBook reads like a personal agenda that happens to run an automation, never like an admin console. Every screen opens on time: the page title greets ("Dzień dobry") and a single sentence summarises the state ("2 wyszukiwania w toku · najbliższa wizyta jutro o 16:00"); then come the things that block booking, then the next visit marked by its date leaf, then the running searches, each with its check rhythm ("Ostatnio przed chwilą" → "Następne za 5 min"). Numbers live inside sentences. Nothing on screen exists for decoration; each element says what the automation is doing, what it found, or what needs the owner.

The palette is restrained: cool porcelain ground and deep navy ink by day, navy night surfaces by dark, one refined blue for action and selection, and teal kept back for the moments that earned it — a confirmed visit, a connected account. Density is calm but not sparse: grouped inset lists with hairline dividers carry everything, one radius family softens them, and Onest with tabular figures keeps every time and count steady. The same codebase feels native on an iPhone Home Screen (large title, bottom tab bar, bottom sheets) and like a desktop app in a browser (quiet sidebar, content column up to 1080px).

Confirmed rejections from the owner: KPI widgets and stat strips, nested cards, gradients and glows, pill clutter, oversized icons, decorative animation, glassmorphism everywhere.

**Key Characteristics:**
- Time first: next visit, next check, what needs you now — in that order on every screen.
- One container: the grouped inset list; rows divided by 1px hairlines.
- Status is a 7px dot plus words, never a pill.
- Blue means "you can act here or this is selected"; teal means "this really happened".
- Tabular figures for every time, date and count.
- Motion only reports state changes; 120–320ms exponential ease-out.

## Colors

A cool, low-chroma navy family (hue 258–264) with one saturated blue and three semantic tones that stay quiet until they mean something.

### Primary
- **Logo Blue** (`accent`): the single action colour. Primary buttons, selected weekday toggles, searched days in the coverage calendar, the current onboarding step, the switch track when on, the live status dot. Hover deepens to `accent-hover`, press to `accent-press`.
- **Link Blue** (`accent-ink`): blue as text and icon: text links, back link, current nav icon, current tab, quiet buttons, "38 terminów" matches links. In dark theme it lifts to `night-accent-ink` to keep 4.5:1.
- **Blue Mist** (`accent-soft`) and **Blue Hairline** (`accent-line`): selected chips and choice cards, quiet-button hover, current settings row; `accent-line` is the hover border for chips and day toggles.

### Secondary
- **Outcome Teal** (`success`, `success-soft`, `success-dot`): confirmed outcomes only. The leaf of an upcoming confirmed visit, the booked/connected event icon, a done onboarding step.

### Tertiary
- **Attention Amber** (`warning`, `warning-soft`, `warning-dot`): things that need the owner (uncertain booking, re-authentication) and the DEMO banner. Also the 8px nav attention dot.
- **Failure Red** (`danger`, `danger-soft`, `danger-dot`): failures and destructive actions only — failed booking, error state, "Usuń" actions, field errors.

### Neutral
- **Porcelain** (`bg`) / **Nav Porcelain** (`bg-nav`): page ground and the sidebar, tab bar and flow bar ground, one step darker.
- **Paper** (`surface`) → `surface-2` → `surface-3`: one tonal step per layer — list surface, then hover/row-lead tile/notice, then tracks (segmented, rhythm, switch off).
- **Hairline** (`line`) and **Rule** (`line-strong`): dividers between rows and around containers; `line-strong` borders interactive controls (inputs, secondary buttons, chips, day toggles).
- **Navy Ink** (`ink`), **Slate** (`ink-2`), **Mist Slate** (`ink-3`), `ink-disabled`: primary text, secondary text and meta, tertiary hints/icons, disabled.
- **Navy Night** (`night-*`): the dark theme reuses the same semantic names at hue 264; ground is navy, never neutral grey.

### Named Rules
**The Reserved Teal Rule.** Teal marks real outcomes only: a confirmed booking and a connected account. Routine successes (a scan ran, a search was saved, a link copied) read neutral — `surface-2` tile and `ink-3` icon.

**The One Blue Rule.** Blue is for action and selection, never ornament. If a blue element cannot be pressed and is not selected or live, it is wrong.

**The Navy Ink Rule.** Text is deep navy (`ink`), never pure black; the dark theme ground is navy night, never neutral grey. Amber is attention, red is failure — neither is used for emphasis.

## Typography

**Display Font:** Onest (with ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto)
**Body Font:** Onest (same stack; local variable woff2, weights 100–900, OFL)

**Character:** One humanist grotesque at four tuned variable weights (420 / 540 / 620 / 700): soft enough to feel personal, exact enough for a timetable. Headings tighten their tracking slightly; dates and counts always sit on tabular figures.

### Hierarchy
- **Display** (700, 1.875rem, 1.2, −0.025em): page titles on phones (iOS large-title feel). On ≥768px the page title steps down to 1.5rem / −0.02em because the sidebar carries the frame.
- **Numeral** (620, 2.25rem, 1, tabular): the day number in the large date leaf.
- **Headline** (620, 1.25rem, 1.2, −0.015em): the next-visit time ("Jutro, 16:00"), visit date, sheet titles, settings section titles.
- **Title** (620, 1.0625rem, 1.2, −0.01em): section titles ("Najbliższa wizyta", "Wyszukiwania").
- **Body** (420, 0.9375rem, 1.5): default text; row titles and buttons step to 540. Prose blocks cap at 46ch (empty states) or the 680px reading column.
- **Label / Meta** (540 / 420, 0.8125rem): form labels, status words, segmented options, chips; row meta, hints, rhythm labels.
- **Caption** (0.75rem): coverage legend, summary facts, brand subline.
- **Leaf weekday** (620, 0.6875rem, +0.02em, uppercase): the weekday on the date leaf ("PON") — the only uppercase text in the system.

### Named Rules
**The Tabular Time Rule.** Every time, date, duration and count is set in tabular figures (`font-variant-numeric: tabular-nums`).

**The Numbers-in-Sentences Rule.** Quantities are written into sentences and row meta ("Znaleziono 63 nowe terminy", "Szukam w 2 wyszukiwaniach"), never enlarged into stat tiles.

**The 16px Input Rule.** On phones and coarse pointers, inputs render at 1rem so iOS never zooms.

## Layout

**Shell.** Below 768px: a compact top bar (title fades in on scroll), large page title, content, and a fixed 4-tab bottom bar (56px plus safe area); "+" lives in the top bar. From 768px: a 248px sidebar on `bg-nav` (brand, "Nowe wyszukiwanie" primary button with its `N` shortcut, nav, and the live monitoring status at the foot) beside a content column capped at 1080px. Safe-area insets are honoured on every edge.

**Rhythm.** A 4px base scale (4 / 8 / 12 / 16 / 20 / 24 / 32 / 40 / 48 / 64). Sections stack 32px apart; inside a section, title and list sit 12px apart; rows pad 12px × 16px with a 56px minimum. Page padding is 16px on phones, 40px × 32px from 768px, 48px inline from 1180px.

**Breakpoints that change structure.** 768px: sidebar shell. 900px: search rows become a single tabular line (name · state · check rhythm · matches · actions). 1024px: settings becomes two-pane (section list 220–280px + detail); below that it is a drill-in list. 1100px: search detail splits 1.5fr / 1fr, and the editor gains a sticky summary aside while the bottom flow bar disappears. 1180px: overview splits 1.65fr / 1fr (agenda left, "Ostatnio" history right).

**Touch.** On coarse pointers every control is at least 44px tall (`--control-h` and `--control-h-sm` both become 44px; chips, segmented options, nav links and day toggles follow). Weekday toggles on the narrowest phones may shrink to about 24px wide while keeping 44px height (WCAG 2.5.8).

### Named Rules
**The Time First Rule.** The first content on every screen is time: the next visit, the next check, or what needs the owner now. Attention notices are the only thing allowed above it.

**The Last → Next Rule.** The check rhythm always reads last check → next check, left to right or top to bottom, with the progress track between them.

## Elevation & Depth

Depth is tonal first: porcelain ground, white paper lists, one surface step per layer, and 1px hairlines. Shadows are navy-tinted, offset-plus-soft-blur, and come in three strengths tied to role, not decoration. In dark theme they turn to pure black at higher opacity. Translucency exists only in phone system chrome: the top bar and tab bar use a saturate + 18–20px blur over 82–86% ground, exactly as iOS bars do; nothing else is frosted.

### Shadow Vocabulary
- **Whisper** (`--shadow-1`): resting lists, secondary/primary buttons, the current nav link and segmented thumb, the editor summary, the desktop sign-in panel.
- **Float** (`--shadow-2`): things that hover over content — popover menu, picker list, map pins and tips.
- **Modal** (`--shadow-3`): dialogs/sheets and toasts.

### Named Rules
**The Hairline Before Shadow Rule.** Separate with a 1px `line` and a tonal step first; reach for `--shadow-2` or `--shadow-3` only when the element literally floats above the page.

**The Opaque Action Bar Rule.** Sticky and fixed action bars (the editor flow bar, sheet footers) are opaque `bg-nav`/`surface` with a top hairline. No blur.

## Shapes

One radius family: 6px for small controls (day toggles, coverage days, menu items, focus ring), 10px for controls and tiles (buttons, inputs, row-lead icon tiles, segmented, menus, toasts, the small date leaf), 14px for containers (grouped lists, notices, sheets, coverage frame, large date leaf). Nested radii stay concentric — the segmented thumb is 7px inside a 10px track with 3px padding. Full rounding is reserved for things that are round by nature: status and nav dots, the switch, the rhythm track, the sheet grabber, and editor preset chips. Borders are 1px; the dashed 1.5px border means "excluded day" in the coverage calendar. Icons are drawn for the project on a 24px grid with a 1.75 stroke and round joins, rendered at 16, 18, 20 or 24px.

## Components

### Buttons
Quiet, solid, unshowy.
- **Shape:** gently curved (10px), 40px tall (44px on touch), 16px side padding; small variant 32px / 12px / 13px text.
- **Primary:** Logo Blue fill, white 540 text, no border, whisper shadow.
- **Hover / Focus / Active:** hover deepens one step in 120ms; press scales to 0.98 and goes to `accent-press`; focus is a 2px `focus` outline offset 2px. Busy state hides the label behind a 1rem spinner.
- **Secondary:** Paper with a `line-strong` border; **Quiet:** transparent, Link Blue text, Blue Mist hover; **Plain:** transparent, Slate text; **Danger:** red text on Paper, solid red only for the final destructive confirmation.
- **Icon button:** 44px square transparent target, Slate glyph, `surface-2` hover; compacts to 34px only on desktop fine pointers.

### Chips
- **Style:** fully rounded presets in the editor (date-range presets "14 dni" / "30 dni" / "60 dni" / "90 dni"); Paper, `line-strong` border, Slate 540 label.
- **State:** selected turns Blue Mist with a blue border and Link Blue text. Chips are input presets, never status.

### Cards / Containers
- **Corner Style:** 14px.
- **Background:** Paper on Porcelain.
- **Shadow Strategy:** Whisper only (see Elevation & Depth).
- **Border:** 1px Hairline; children separated by 1px Hairline top borders.
- **Internal Padding:** rows 12px × 16px; padded panels 16px; editor summary 20px.

### Inputs / Fields
- **Style:** Paper, 1px `line-strong`, 10px, 40px (44px touch); label above in 13px/540, hint below in Mist Slate; optional marked in-label ("opcjonalnie").
- **Focus:** border turns `focus` with a 3px 28%-tinted ring.
- **Error / Disabled:** red border and a red icon+text line under the field; disabled and read-only go to `surface-2`.

### Navigation
- **Sidebar:** Slate 540 links, 38px (44px touch), 10px radius; hover `surface-2`; current is a Paper tile with whisper shadow and hairline ring, its icon in Link Blue. Counts sit right in tabular Mist Slate; an 8px amber dot flags attention.
- **Tab bar (phones):** four tabs, 24px icons over 11px labels, Mist Slate idle, Link Blue current, amber dot for attention.
- **Top bar (phones):** sticky, title fades in after scroll, back link in Link Blue with a 24px chevron.

### Status
A 7px dot plus 13px/540 words. Neutral dot by default; amber, red or teal per tone; the live "Szuka" dot is blue with a 3px tinted halo that breathes on a 2.4s cycle — the only looping motion in the product.

### Notices
Attention rows at 14px radius on a soft tone fill with a 20px icon, a 620 title, one line of text, and one action. On ≥640px the action moves to the right of the row. Danger notices are `role="alert"`.

### Date Leaf (signature)
A small calendar leaf: weekday in uppercase caption over the day number, 48×52px at 10px radius in rows, 72×80px at 14px with the month underneath for the next visit. A confirmed upcoming visit tints the border and weekday teal; uncertain tints the weekday amber; past or unconfirmed visits are muted on `surface-2`.

### Check Rhythm Line (signature)
A 3–6px rounded track in `surface-3`, filled in a 55% blue mix up to now, with a 7–10px blue "now" dot ringed in Paper. Labels read last check, then next check, in tabular Slate with the next check emphasised.

### Coverage Calendar (signature)
The search's date range × weekdays − excluded days drawn as a 7-column month grid of 44px tappable days inside a 14px Paper frame (max 440px wide from 768px). Searched days are solid Logo Blue; excluded days have a dashed 1.5px Mist Slate border and struck-through number; idle days sit on `surface-2`; today carries a 4px dot. A legend and one summary sentence sit above it.

### Sheets, Menus, Toasts
Dialogs are 480px (640px wide variant) at 14px with the Modal shadow and a `scrim` backdrop; on phones they become bottom sheets with a grabber, square bottom corners and safe-area footer padding. Desktop popover menus are 200–280px at 10px with the Float shadow. Toasts are inverted (Navy Ink ground, Porcelain text), 48px, stacked at most three, bottom-centre above the tab bar on phones and bottom-right on desktop. Routine toasts ("Zapisano", "Skopiowano") carry a neutral check; only a confirmed booking or a connected account uses the teal one.

## Do's and Don'ts

### Do:
- **Do** open every screen on time: title, one summary sentence, attention, next visit, then running searches.
- **Do** put everything in grouped inset lists (14px, 1px Hairline, rows 56px minimum) and divide with hairlines.
- **Do** show status as a 7px dot plus Polish words ("Szuka", "Wstrzymane").
- **Do** reserve teal for a confirmed booking or a connected account; render routine events with the neutral `surface-2` tile and `ink-3` icon.
- **Do** order the check rhythm last check → next check, and label approximations honestly ("Wznowienie ok. {time}").
- **Do** set every time, date and count in tabular figures.
- **Do** give every control a 44px target on coarse pointers.
- **Do** keep motion to state changes: 120ms for hover/press, 200ms for dialogs, 320ms for bottom sheets, exponential ease-out, all collapsed under `prefers-reduced-motion`.
- **Do** keep sticky action bars opaque with a top hairline.

### Don't:
- **Don't** build KPI widgets or stat strips; put numbers in sentences.
- **Don't** nest cards or put a container inside a grouped list row.
- **Don't** use gradients or glows as fills or decoration; the only halos are the focus ring and the live status dot.
- **Don't** use pills for status or metadata; full-radius chips are only for tappable editor presets.
- **Don't** enlarge icons past 24px or place them in decorative tiles; the 44px empty-state tile is the ceiling.
- **Don't** add decorative or looping animation beyond the live status breath and loading indicators.
- **Don't** frost surfaces; translucent blur belongs only to the phone top bar and tab bar.
- **Don't** use teal for routine success, amber for emphasis, or red for anything but failure and destruction.
- **Don't** split settings into two panes below 1024px.
