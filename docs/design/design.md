# Transaction Categorizer — Design Specification

> UI visual work only; not needed for backend or logic changes.

Version 1.0 · 30 October 2026
Source canvas: "Transaction Categorizer UI" (Claude Design). Artboards: Dashboard, Import, Review possible duplicates, History, Review category decisions, States, Mobile, Dark appearance.
Functional source of truth: `current-features-designer-brief.md` (30 October 2026). This document describes *how* the product looks and behaves visually; the brief describes *what* it does. When they disagree on behavior, the brief wins.

---

## 1. Design narrative

Transaction Categorizer is a private, single-user money workspace. People open it to do careful work: import a bank export, decide what each payment was, and understand where money went. The interface has to feel **trustworthy like a ledger** and **friendly like a personal tool** at the same time.

The design resolves that tension with one rule:

> **Structure is calm and neutral. Color carries meaning.**

- The *frame* — page background, cards, tables, controls — is quiet: near-white surfaces, thin borders, compact type, no decorative gradients or illustrations.
- *Color* appears where it tells the user something: a category's identity, the direction of money, the status of a tag, the severity of a message, the current navigation location.
- One deliberate exception sets the personality: the **dark indigo sidebar** with pastel icon tiles. It anchors the product, makes navigation instantly recognizable, and lets the work area stay light.

The visual language is "colorful but not playful": saturated hues are used in small doses (dots, bars, chips, icon tiles), while large surfaces are white or very lightly tinted.

### Design principles

1. **Meaning before decoration.** Every colored element maps to a concept from the brief (category, direction, status, transfer, severity). Nothing is colored "for fun".
2. **Never color alone.** Direction is always written ("Income" / "Expense") with an arrow; Untagged has a hatched pattern *and* a dashed outline; status chips always include text. Sign (+/−) is shown but never relied upon — an expense may legitimately display without a minus.
3. **Separate the separate.** Tagged, reviewed, Unknown, Untagged, Needs refresh and own-account transfer are different dimensions in the data, so each gets its own visual token and never borrows another's.
4. **Saved is safe.** Messages always distinguish "nothing was saved" from "saved, but something else is incomplete". Errors say what was kept.
5. **Keep context visible.** Loaded content stays on screen during refresh; failed refreshes are labeled as *previous results* rather than cleared.
6. **Dense, not cramped.** Tables and lists favor scanability (tabular numbers, aligned amounts, 40px controls) with generous card padding around them.

---

## 2. Layout system

### 2.1 App shell (desktop)

```
┌──────────┬───────────────────────────────────────────────┐
│ Sidebar  │  Page header (title · subtitle · actions)     │
│ 248px    │  Page content (cards, stacked, gap 18px)      │
│ dark     │                                               │
└──────────┴───────────────────────────────────────────────┘
```

- Outer padding: **16px** around the whole app; **16px** gap between sidebar and content.
- Sidebar: `flex: 1 1 248px`. Content: `flex: 999 1 560px; min-width: 0`. On narrow viewports the row wraps and the sidebar stacks above content; the dedicated mobile pattern (§7) replaces it with a slide-out panel.
- Content inner padding: **12px 12px 32px**. Vertical rhythm between page sections: **18px**.
- Page width is fluid; no max-width on desktop pages (tables benefit from width).

### 2.2 Page header

- Left: `h1` page title (Manrope 800/700, **28px**), optional subtitle below (Inter 14px, muted, max ~720px).
- Optional eyebrow above the title (Inter 12px, 700, uppercase, letter-spacing .08em, muted) — used for context such as "Import · <filename>" or "Category memory".
- Right: primary page controls (period segmented control, refresh). They wrap under the title on narrow widths.

### 2.3 Cards

- White surface, 1px border, **12px** radius, shadow `0 1px 2px rgba(21,18,43,.05)`.
- Default padding **20–24px**; table cards use **0** padding with an inner header row (16px 18px).
- Split cards (e.g. Income | Expenses) divide halves with a 1px `#F0EFF5` rule, not separate cards.
- Card footers that explain rules use a **neutral band** (`#FAFAFC` background, top rule, 13px muted text).

---

## 3. Design tokens

### 3.1 Neutrals

| Token | Hex | Use |
|---|---|---|
| `ink` | `#15122B` | Primary text, dark buttons |
| `ink-sidebar` | `#1A1433` | Sidebar background |
| `ink-sidebar-raised` | `#2A2247` | Sidebar cards, hover, theme switch track |
| `muted` | `#5C5875` | Secondary text (≥ 4.5:1 on white) |
| `page` | `#F7F7FA` | App background |
| `surface` | `#FFFFFF` | Cards, inputs |
| `surface-subtle` | `#FAFAFC` | Table headers, card footers |
| `border` | `#E6E4EF` | Card borders |
| `border-control` | `#D8D5E6` | Buttons, inputs |
| `divider` | `#F0EFF5` | Row and section rules |
| `track` | `#EEEDF4` | Segmented control track, empty bars |

> Implementation note: some artboards still use near-identical legacy values (`#1A1433` for ink text, `#E4E0F0` borders, `#D9D3EC` control borders, `#5E5878` muted). Consolidate them to the tokens above.

### 3.2 Brand / action

| Token | Hex | Use |
|---|---|---|
| `primary` | `#5B3DF5` | Primary buttons, selected outlines, progress |
| `primary-ink` | `#3D23C9` | Links, ghost buttons |
| `primary-soft` | `#EEEBFF` | Selected rows, filter bar, transfer chip background |
| `primary-softer` | `#FAF9FF` | Highlighted table rows (transfer-marked) |
| `focus` | `#8B74FF` | Focus ring (3px, 2px offset) |
| `attention` | `#FF6B4A` | Review count badge, active underline accents |

### 3.3 Direction

| Direction | Chip bg | Chip text | Glyph |
|---|---|---|---|
| Income | `#E3F6F2` | `#0B5A52` | ↙ arrow (down-left) |
| Expense | `#FDEBE5` | `#94300F` | ↗ arrow (up-right) |

### 3.4 Category palette

Each category has a **solid** color (dots, band segments, bars) and a **soft chip** pair.

| Category | Solid | Chip bg | Chip text |
|---|---|---|---|
| Housing | `#5B3DF5` | `#EEEBFF` | `#3D23C9` |
| Groceries | `#22A06B` | `#E6F6EE` | `#11643F` |
| Restaurants | `#FF6B4A` | `#FDEBE5` | `#A8341A` |
| Car / fuel | `#F5B32E` | `#FFF4D8` | `#7A4F00` |
| Subscriptions / digital | `#E64B9A` | `#FCE3F1` | `#9C1A5B` |
| Phone / internet | `#3B9EFF` | `#E0F0FF` | `#0B5CAD` |
| Income | `#14B8A6` | `#E3F6F2` | `#0B5A52` |
| Reimbursements / refunds | `#3B9EFF` | `#E0F0FF` | `#0B5CAD` |
| Gifts / interest | `#F5B32E` | `#FFF4D8` | `#7A4F00` |
| Transfers | `#6B6584` | `#EFEEF4` | `#3F3A57` |
| Unknown | `#6B6584` | `#EFEEF4` | `#3F3A57` + bold “?” |
| **Untagged** (virtual) | hatch `#8E88A6`/white 45° | white | `#4A4560`, 1.5px dashed `#8E88A6` border |

The remaining categories of the 28-category taxonomy reuse this hue set (violet, green, coral, amber, pink, blue, teal, slate). Within one chart, adjacent categories must not share a hue; when more than 8 categories are visible, the long tail may collapse to slate.

### 3.5 Status

| Status | Background | Text | Border |
|---|---|---|---|
| Success | `#DDF7F3` | `#0B5A52` | `#8FDDD0` |
| Warning | `#FFF3D6` | `#5C3B00` | `#F0C96A` |
| Error | `#FFE4E1` | `#8A1C12` | `#F4A99E` |
| Info | `#ECE8FF` | `#2E1A99` | `#CFC5FF` |
| Needs refresh chip | `#FFF4D8` | `#6B4500` | `#F0C96A` |
| Unsaved chip | `#5B3DF5` | `#FFFFFF` | — |
| Reviewed chip | `#DDF7F3` | `#0B5A52` | — (with ✓ icon) |
| Not reviewed chip | `#FFFFFF` | `#4A4560` | `#D9D3EC` |
| Own-account transfer chip | `#EEEBFF` | `#2E1A99` | — (with ⇄ icon) |

### 3.6 Sidebar accent tiles

| Destination | Tile color |
|---|---|
| Dashboard | `#B7A8FF` |
| Import | `#7FE0D3` |
| Review | `#FFB5A3` |
| History | `#FFD98A` |

Tiles are 34×34px, 8px radius, icon in `#1A1433`.

### 3.7 Typography

| Role | Family | Size / weight | Notes |
|---|---|---|---|
| Page title (h1) | Manrope | 28px / 800 (700 acceptable) | letter-spacing −0.02em |
| Section title (h2) | Manrope | 17–18px / 700 | |
| Hero amount | Manrope | 34px / 800 | unit “EUR” at 16px muted |
| Body | Inter | 14px / 400, line-height 1.45 | |
| Labels, buttons | Inter | 13–13.5px / 600 | |
| Table header | Inter | 11.5px / 700, uppercase, +0.07em | |
| Eyebrow | Inter | 12px / 700, uppercase, +0.08em | |
| Meta / helper | Inter | 12.5–13px / 400, muted | |

All numbers use `font-variant-numeric: tabular-nums`. Amounts are right-aligned in tables.

### 3.8 Shape, spacing, elevation

- Radii: **6px** chips · **7–8px** buttons/inputs · **10px** alerts, segmented tracks · **12px** cards · **14px** sidebar.
- Spacing scale (px): 4 · 6 · 8 · 10 · 12 · 14 · 16 · 18 · 20 · 24 · 32.
- Elevation: one level only (`0 1px 2px rgba(21,18,43,.05)` on cards; `0 1px 2px rgba(21,18,43,.12)` on the selected segment). No floating shadows, no glassmorphism.
- Prohibited: gradient fills, colored left-border cards, emoji, illustrations, decorative blobs.

### 3.9 Iconography

- Stroke icons, 24-unit viewBox, 2px stroke, round caps/joins, `currentColor`, 18px default (14–16px inside chips).
- Core set: grid (Dashboard), upload (Import), checklist (Review), clock (History), refresh, search, arrows ↙/↗, swap ⇄ (transfer), undo, alert triangle, check, sparkle (decisions/AI), shield (privacy), file, link, plus, chevrons, close, sidebar toggle.
- Decorative icons are `aria-hidden`; icon-only buttons carry `aria-label`.

---

## 4. Components

### 4.1 Sidebar (all desktop screens — unchanged from the original proposal)

Top to bottom:
1. **Brand row** — four-square logo (violet / coral / teal / amber), "Transaction Categorizer" in Manrope 700 16px on two lines, icon button "Collapse sidebar".
2. **Navigation** — Dashboard, Import, Review, History. Each item: 48px min-height, 10px radius, pastel icon tile + label (Inter 600 15px, `#E4DFFF`). Hover `#2A2247`. **Active item: white pill with ink text**, `aria-current="page"`. Review shows a coral count badge (`#FF6B4A` on ink text) for groups needing review.
3. **"Your decisions win"** card (`#2A2247`, amber sparkle) — saved human decisions take priority over AI.
4. **"What AI sees"** card (`#2A2247`, teal shield) — only NAMEN text and category definitions; descriptions may still contain personal details. Copy must never imply full anonymity.
5. **Appearance** (pinned to bottom) — label + three-way switch Light / Dark / System; active option is a white pill. System is default.

Collapsed state: icon tiles only (≈72px wide), labels in tooltips, cards hidden, theme as a single icon button.

### 4.2 Buttons

| Variant | Style | Use |
|---|---|---|
| Default | white, `border-control`, ink text | Most actions |
| Primary | `primary` fill, white text | One per area: Import CSV, Continue AI tagging, Import with these choices, Apply to selected |
| Ink | `ink` fill, white text | Pagination "Next", forward navigation |
| Ghost | transparent, `primary-ink` text | Secondary inline actions: Undo, Skip for now, Back |
| Small | 34px height, 10px padding | Row-level actions |

Heights: **40px** default, **34px** small (on touch layouts min 44px). Disabled: 45% opacity, `not-allowed` cursor; a disabled action is always accompanied by text explaining why (e.g. "9 choices still needed").

AI-cost actions carry an inline tag: **"Uses AI"** (lavender) vs **"No AI"** (white on teal button).

### 4.3 Segmented control

Track `#EEEDF4`, 10px radius, 3px padding. Options 34px high, 13px/600. Selected: white pill with subtle shadow, ink text, `aria-pressed="true"`. Used for: period (All time / Last week / Last month / Last year / Custom), direction filter (All / Expense / Income).

### 4.4 Chips

6px radius, 3px 8px padding, 12.5px/600, optional 9px round dot or 14px icon.
Kinds: category, direction, status (§3.5), transfer, count badge. Chips never wrap internally.

### 4.5 Category band (signature component)

A horizontal 100%-stacked bar showing how one direction splits across categories.

- Height **14px** (desktop), 10–12px (mobile/dark), radius = half height, **2px gaps** between segments, track `#F0EFF5`.
- Segments use category solids in descending amount order; Untagged uses the hatch.
- Has `role="img"` and an `aria-label`; the exact values are always available in the category list beneath.

### 4.6 Category list row

Grid: `10px dot | name + mini-bar | count | amount` (`10px 1fr 44px 90px`), 40px min-height, 8px radius, full-row `<button>`.
- Mini-bar: 6px high, width = share of the direction total, category solid.
- Hover `#F5F4FA`; selected: `primary-soft` background, `aria-pressed="true"`.
- Order: amount descending, ties by name. Untagged row adds "missing or stale tags".

### 4.7 Tables

- Header row: `#FAFAFC`, 11.5px uppercase, top and bottom rules.
- Body rows: 12px 16px cells, `#F0EFF5` dividers, middle vertical alignment.
- Columns (dashboard list): Value date · Description · Counterparty · Category · Direction · Amount (EUR, right) · row action.
- Transfer-marked rows: `#FAF9FF` background + transfer chip under the description.
- Wide tables scroll horizontally inside their card (min-width 960px).
- Pagination footer: "Showing 1–25 of 86 · page 1 of 4", Previous (default) / Next (ink).

### 4.8 Alerts

Icon + bold lead sentence + plain explanation, optional trailing action button. 10px radius, 14px 16px padding. Use `role="alert"` for failures, `role="status"` for progress/success.
Copy pattern: **what happened → what is safe → what to do**. Example: "Nothing was saved — 2 groups changed since you loaded them. Your 4 drafts are kept. Refresh mappings, then save again."

### 4.9 Form controls

Inputs/selects 40px, 8px radius, `border-control`. Every control has a visible or programmatic label. Invalid: 2px `#D93A1E` border, `aria-invalid`, message in `#8A1C12` 12.5px/600 directly below, linked via `aria-describedby`.
Switch (AI toggle, transfer in mobile): 48×28 (44×26), `primary` when on, `#C9C3DD` when off, `role="switch"`.

### 4.10 Stat tiles

Neutral by default: white, 1px border, 12px radius, label 12.5px muted 700, value Manrope 26–28px. Color is **not** used on stat tiles (the "Latest saved import" counters are explicitly neutral); meaning is conveyed by the adjacent progress bar and alerts.

### 4.11 Bars that need attention

- **Filter bar** (category selected): `primary-soft` background, `#D9D1FF` border — "Filtered by [chip] · totals, bands and list · Clear category".
- **Unsaved-changes bar** (Review): `primary` fill, white text — count, hidden-by-filter note, Undo last save (disabled while drafts exist), Discard changes, Save changes · N groups · M transactions.
- **Bulk-edit bar** (Review): `ink` fill — "N selected", category combobox, Apply to selected, Clear selection.
- **Decision footer** (Duplicates): `ink` fill — remaining choices count + Cancel + disabled primary.

---

## 5. Screens

### 5.1 Dashboard (Direction A layout, original sidebar)

1. **Header** — "Dashboard", subtitle about transfers; period segmented control + icon refresh ("Refresh dashboard" refreshes overview and list).
2. **Period hint** — muted line: "Trailing 30 days including today · 01.10.2026 – 30.10.2026 · undated transactions appear only in All time". Custom shows From/To inputs inline.
3. **Totals by category card** (split in two halves):
   - Direction chip + transaction/category counts.
   - Hero amount (exact, two decimals, "EUR").
   - Category band.
   - Category list rows (all categories with value; selectable).
   - Footer band: totals are directional volumes, not a balance · own-account transfers left out · selecting a category filters totals, bands and list.
4. **Matching transactions card** — title, "86 matches · showing 1–25 · search and sort affect this list only", search (max 200 chars), sort select (Newest / Oldest / Highest / Lowest), Refresh transactions; table; pagination.

Rules made visible: search/sort/pagination never change totals; transfers remain in the list and its count; Untagged and Unknown are separate.

### 5.2 Import

- **How import works** — three numbered steps (Validate whole file → Save transactions → Tag), lightly tinted per step.
- **New import card** — selected-file block (violet outline, filename, size, replace/remove), format helper (semicolon CSV, UTF-8/Windows-1250, one account, max 10 MB), account select ("Main account · EUR") with RAČUN-match note, AI switch with off-state explanation, collapsible read-only category list (28), primary **Import CSV**.
- **Latest saved import card** — "Tagging incomplete" status chip, success alert ("186 transactions saved. 164 new, 22 linked"), **five neutral stat tiles** (In this import, Tagged, Awaiting tagging, Reviewed, Unknown or untagged), coverage bar (teal tagged / amber striped pending), dimension note, classification error alert, usage panel (AI calls x of 4, descriptions sent, input/output tokens, estimated USD "not your provider bill"), actions Check import status · Apply saved tags (No AI) · Continue AI tagging (Uses AI), session-only recovery note.
- **Other import states** grid — First use, Settings loading (skeletons), Settings unavailable + Reload settings, File could not be imported (row number explained), Processing with AI off, Connection lost + Retry same file.

### 5.3 Review possible duplicates

- Back link, eyebrow with filename, title, explanation that identical-looking payments are never auto-merged.
- Info alert: nothing from this file is saved yet.
- Progress card: "3 of 12 rows decided" + bar + chips (linked / separate / need a choice).
- Failed-resubmission alert when applicable.
- **Conflict cards** (two columns, stack on narrow): left = the CSV row (row number, status chip, description, value date, direction, amount, counterparty); right = radio fieldset of candidates with full details and transfer status, plus "Create a separate transaction". Selected option: violet border + soft fill. Disabled options explain why (already linked to another row / details not loaded). Candidate-load failure shows an inline error with Reload matches.
- Pagination (10 rows), "choices are kept when you change pages".
- Ink decision footer with disabled "Import with these choices" until complete.

### 5.4 History

- Header + "Refresh history"; subtitle points to Dashboard for search/category filtering.
- Filter card: value date From/To, direction segmented control, live count.
- Row grid: value date · description with meta (counterparty or "No counterparty", booking date, account or "Account not recorded") and transfer action · category (or Not tagged / Needs refresh with explanation) · status & source (Reviewed / Not reviewed + Saved decision / AI suggestion / Unresolved) · direction chip + amount.
- "Date unavailable" in italics; undated sort last.
- States grid: loading, refresh failed (previous results), error, no results.

### 5.5 Review category decisions

- Header + Refresh mappings; subtitle explains that ledger tags change only after Apply saved tags.
- Three counters (groups needing review, unresolved observations, exact decision groups), lightly tinted.
- Conflict alert example.
- Card with **tabs** (Needs review · Inconsistent tags · All tagged; active tab has coral underline), filters (source file incl. "All imports (may overlap)", text, type, tag), ink bulk bar, and the group grid: checkbox (page select supports mixed), NAMEN, type, recipient/sender ("—" when missing), count, category select, actions.
- Row states: selected (soft fill), draft (violet inset left marker + Unsaved chip), invalid (red inset + inline message), expanded details (source, reviewed, original tags with counts, files and row references), reviewed Unknown ("Reviewed — AI won't guess"), legacy mapping ("count wasn't recorded"), Skip for now, Leave Unknown / reviewed.
- Violet unsaved-changes bar and post-save success with Undo last save.
- **Confirm reviewed categories** panel: explanation of exact vs broad mappings, "Not a ledger import — creates no transactions, uses no AI", dashed drop zone, Save confirmed mappings, success / failure / saving examples.

### 5.6 States catalogue

Dashboard overview (category selected with filter bar, invalid date range, empty chart, overview refresh failed), transaction list (loading with overview retained, no matches, failed page with previous results, sort & paginate), own-account transfer marker (not marked, saving, marked with Undo, save failed, conflict/unsafe undo), appearance switch.

---

## 6. Interaction & state rules

| Situation | Visual behavior |
|---|---|
| Refresh in progress | Keep content; show inline spinner / `aria-busy`; no full-screen loader |
| Refresh failed | Warning alert labelled "previous results"; content dimmed to ~70% only for overview tiles |
| Invalid date range | Both inputs red, message below, previous results kept |
| Empty period | Zero totals, dashed empty ring/band, "No income in this period" |
| Category selected | Filter bar appears; selected row `aria-pressed`; list resets to page 1 |
| Transfer saving | Button disabled with spinner "Saving…" |
| Transfer saved | Row gets transfer chip + soft row tint; "Undo transfer change" ghost button |
| Unsafe undo | Warning: undo not applied to avoid overwriting a newer decision |
| Review drafts | Unsaved chip per row, sticky-feel violet bar, leave-page warning |
| Batch save conflict | Error alert; nothing saved; drafts kept |
| Network uncertainty on import | Warning with "Retry same file" (idempotent) |

Motion: 150–200ms ease-out for hover/press and panel slide; no decorative animation. Respect `prefers-reduced-motion`.

---

## 7. Mobile (≤ 480px)

- Top bar: menu button (opens slide-out navigation), page title, icon refresh. Navigation panel is the same dark sidebar (318px), closes on selection or Escape and returns focus to the trigger.
- Period shortcuts as a horizontally scrolling chip row.
- Totals card: income and expense blocks stacked, each with hero amount and category band; top three categories with "Show all 8 categories".
- Transactions as cards: description (wraps), date · counterparty, signed amount, direction chip, category or transfer chip.
- Duplicate review: one conflict per screen; incoming row in an ink card ("CSV row 14 · in your file") above full-detail radio options; Previous/Next row and the import action fixed at the bottom. Users always see full context before linking.
- Touch targets ≥ 44px.

## 8. Dark appearance

Same structure and hue order, re-tuned for dark surfaces:

| Token | Hex |
|---|---|
| Page | `#110D22` |
| Card | `#1C1733` |
| Border / divider | `#2E2750` |
| Sidebar | `#0A0716` (border `#241E40`) |
| Text / muted | `#F1EEFF` / `#ABA4CC` |
| Income chip | `#123F3A` / `#7FE0D3` |
| Expense chip | `#4A1D12` / `#FFB5A3` |
| Category solids | violet `#7B61FF`, green `#34C77B`, coral `#FF7A5C`, amber `#F5B32E`, teal `#2DD4BF`, blue `#5AB0FF`, slate `#6E6890` |

Selected segment becomes light (`#F1EEFF` on `#110D22`). Active nav item is `#2A2247` with a 1px `#4A4170` ring instead of a white pill.

---

## 9. Accessibility checklist

- Text contrast ≥ 4.5:1 (including muted and chip text); large hero numbers ≥ 3:1.
- Direction, category state, and severity are always written, never color-only; Untagged uses pattern + dashed border.
- Real `<button>`, `<a>`, `<input>`, `<label>`, `<fieldset>/<legend>` for radio groups; tabs use `role="tablist"`.
- Visible focus ring on every interactive element: 3px `#8B74FF`, 2px offset.
- Charts (`role="img"`) have labels and an adjacent full-value list; category rows are keyboard-selectable.
- Status changes announced via `role="status"` / `role="alert"`; long-running controls set `aria-busy`.
- Long descriptions, account identifiers and amounts wrap or scroll; nothing is truncated without a way to see it.

## 10. Content conventions

- UI language: English. Bank data (NAMEN, counterparties) displayed exactly as imported, including Slovenian characters.
- Amounts: two decimals, comma thousands separator, tabular numerals, currency "EUR" (column header in tables, suffix elsewhere). Show the original sign; never infer direction from it.
- Dates: `dd.mm.yyyy`. Missing values: "Date unavailable", "No counterparty", "Account not recorded", "—" in dense review grids.
- Naming: "History" replaces the former "View" label. Use "category" in UI copy; "tag" only in fixed terms (Apply saved tags, Untagged, Needs refresh).
- Placeholder data in brackets (e.g. "[Employer]") marks content that must come from real records.

## 11. Out of scope (do not design as working features)

Login and sharing, budgets and goals, manual transaction editing, per-transaction category editing, taxonomy management, account management, automatic transfer detection, import-history browser, background job monitor. API-only capabilities (categorized CSV download, recategorize, legacy mapping editor) may be added later as clearly labeled new workflows.
