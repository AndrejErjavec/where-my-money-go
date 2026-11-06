const iso = (date: Date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`

export function trailingRange(days: number, today = new Date()) {
  const end = new Date(today.getFullYear(), today.getMonth(), today.getDate())
  const start = new Date(end)
  start.setDate(start.getDate() - days + 1)
  return { date_from: iso(start), date_to: iso(end) }
}

export const periods = [
  { value: "all", label: "All time" },
  { value: "this_month", label: "This month" },
  { value: "last_month", label: "Last month" },
  { value: "7d", label: "Last 7 days" },
  { value: "30d", label: "Last 30 days" },
  { value: "365d", label: "Last year" },
  { value: "custom", label: "Custom…" },
] as const

export type Period = (typeof periods)[number]["value"]

/** Date range for a preset period; `custom` is chosen by the user, so it has none. */
export function periodRange(
  period: Exclude<Period, "custom">,
  today = new Date()
): { date_from?: string; date_to?: string } {
  const year = today.getFullYear()
  const month = today.getMonth()
  switch (period) {
    case "all":
      return { date_from: undefined, date_to: undefined }
    case "this_month":
      return {
        date_from: iso(new Date(year, month, 1)),
        date_to: iso(new Date(year, month + 1, 0)),
      }
    case "last_month":
      return {
        date_from: iso(new Date(year, month - 1, 1)),
        date_to: iso(new Date(year, month, 0)),
      }
    case "7d":
      return trailingRange(7, today)
    case "30d":
      return trailingRange(30, today)
    case "365d":
      return trailingRange(365, today)
  }
}
