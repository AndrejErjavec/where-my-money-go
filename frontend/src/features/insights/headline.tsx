import { Card } from "@/components/ui/card"
import type { LedgerInsights } from "@/lib/ledger-api"
import { cents, difference, signed } from "./values"

function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return null
  const low = Math.min(...values)
  const span = Math.max(...values) - low || 1
  const points = values
    .map(
      (value, index) =>
        `${(index / (values.length - 1)) * 100},${22 - ((value - low) / span) * 20}`
    )
    .join(" ")
  return (
    <svg
      className="insight-sparkline"
      viewBox="0 0 100 24"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <polyline points={points} />
    </svg>
  )
}

function Tile({
  label,
  value,
  change,
  good,
  trend,
}: {
  label: string
  value: string
  change: string
  good?: boolean
  trend: number[]
}) {
  return (
    <Card className="gap-1 p-5" role="group" aria-label={label}>
      <span className="text-[12.5px] font-bold text-muted-foreground">
        {label}
      </span>
      <span className="font-heading text-[26px] font-bold break-words">
        {value}
      </span>
      <span className="text-xs text-muted-foreground">
        {good !== undefined && (
          <span aria-hidden="true" className="insight-mark" data-good={good} />
        )}
        {change}
      </span>
      <Sparkline values={trend} />
    </Card>
  )
}

export function Headline({ data }: { data: LedgerInsights }) {
  const { current, previous, months } = data
  if (!current) {
    return (
      <p className="rounded-lg border border-dashed p-5 text-sm text-muted-foreground">
        Averages appear once a month is finished and fully imported.
      </p>
    )
  }
  const finished = months.filter((item) => item.has_data && !item.partial)
  const span = `${current.months} finished month${current.months === 1 ? "" : "s"}`
  const versus = previous
    ? `the ${previous.months} months before`
    : "No earlier period to compare"
  const spending =
    previous && difference(current.average_expenses, previous.average_expenses)
  const saved = previous && difference(current.net, previous.net)
  const rate =
    previous?.savings_rate != null && current.savings_rate !== null
      ? (Number(current.savings_rate) - Number(previous.savings_rate)).toFixed(
          1
        )
      : null
  return (
    <section aria-label="Headline figures" className="space-y-2">
      <div className="grid gap-4 md:grid-cols-3">
        <Tile
          label="Average monthly spending"
          value={`${current.average_expenses} EUR`}
          change={spending ? `${signed(spending)} EUR vs ${versus}` : versus}
          good={
            spending && cents(spending) !== 0n
              ? cents(spending) < 0n
              : undefined
          }
          trend={finished.map((item) => Number(item.expenses))}
        />
        <Tile
          label="Net saved"
          value={`${current.net} EUR`}
          change={saved ? `${signed(saved)} EUR vs ${versus}` : versus}
          good={saved && cents(saved) !== 0n ? cents(saved) > 0n : undefined}
          trend={finished.map((item) => Number(item.net))}
        />
        <Tile
          label="Savings rate"
          value={
            current.savings_rate === null
              ? "No income"
              : `${current.savings_rate}%`
          }
          change={
            rate === null
              ? versus
              : `${Number(rate) > 0 ? "+" : ""}${rate} points vs ${versus}`
          }
          good={rate && Number(rate) !== 0 ? Number(rate) > 0 : undefined}
          trend={finished
            .filter((item) => cents(item.income) > 0n)
            .map((item) => Number(item.net) / Number(item.income))}
        />
      </div>
      <p className="text-xs text-muted-foreground">
        Based on {span}. Unfinished and partly imported months are left out of
        these figures.
      </p>
    </section>
  )
}
