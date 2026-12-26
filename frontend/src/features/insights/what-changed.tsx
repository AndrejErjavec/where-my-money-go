import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { SelectField } from "@/components/ui/select-field"
import type { LedgerInsights } from "@/lib/ledger-api"
import type { OpenTransactions } from "./drill-down"
import { Section } from "./section"
import { cents, monthLabel, monthRange, signed } from "./values"

const SHOWN = 8

function size(amount: string) {
  const value = cents(amount)
  return value < 0n ? -value : value
}

export function WhatChanged({
  change,
  onMonth,
  onOpen,
}: {
  change: NonNullable<LedgerInsights["change"]>
  onMonth: (month: string) => void
  onOpen: OpenTransactions
}) {
  const [all, setAll] = useState(false)
  const rows = change.categories.filter((row) => cents(row.difference) !== 0n)
  const unchanged = change.categories.length - rows.length
  const largest = rows.reduce(
    (most, row) => (size(row.difference) > most ? size(row.difference) : most),
    0n
  )
  const months = change.baseline_months
  const usual =
    months.length === 1
      ? monthLabel(months[0])
      : `the average of ${months.map((month) => monthLabel(month)).join(", ")}`
  const total = cents(change.difference)
  return (
    <Section
      title="What changed"
      description="Which categories made one month cost more or less than usual."
    >
      <div className="max-w-56 space-y-2">
        <Label htmlFor="insights-month">Month to compare</Label>
        <SelectField
          id="insights-month"
          value={change.month}
          options={[...change.options].reverse().map((month) => ({
            value: month,
            label: monthLabel(month),
          }))}
          onValueChange={onMonth}
        />
      </div>
      <p className="text-sm">
        <strong>
          {monthLabel(change.month)}: {change.current} EUR spent
          {change.partial && " so far"}
        </strong>
        ,{" "}
        {total === 0n
          ? "the same as"
          : `${change.difference.replace("-", "")} EUR ${total > 0n ? "more than" : "less than"}`}{" "}
        {usual} ({change.average} EUR).
      </p>
      {change.partial && (
        <p className="text-xs text-muted-foreground">
          This month is partial, so lower spending is expected.
        </p>
      )}
      <ul className="space-y-1" aria-label="Changes by category">
        {(all ? rows : rows.slice(0, SHOWN)).map((row) => {
          const more = cents(row.difference) > 0n
          const width = largest
            ? Number((size(row.difference) * 500n) / largest) / 10
            : 0
          return (
            <li key={row.category_id ?? "untagged"}>
              <button
                type="button"
                className="insight-change-row"
                aria-label={`${row.category_name}: ${signed(row.difference)} EUR, ${row.current} EUR against ${row.average} EUR usual`}
                onClick={() =>
                  onOpen(
                    {
                      ...monthRange(change.month),
                      direction: "expense",
                      category_id: row.category_id ?? undefined,
                      untagged: row.category_id === null,
                    },
                    `${row.category_name}, ${monthLabel(change.month)}`
                  )
                }
              >
                <span className="min-w-0 text-[13px] font-semibold break-words">
                  {row.category_name}
                </span>
                <span className="insight-diverging" aria-hidden="true">
                  <span
                    data-more={more}
                    style={{
                      width: `${width}%`,
                      left: more ? "50%" : `${50 - width}%`,
                    }}
                  />
                </span>
                <span className="text-right text-[13px] font-semibold tabular-nums">
                  {signed(row.difference)} EUR
                  <span className="block text-xs font-normal text-muted-foreground">
                    {row.current} vs {row.average}
                  </span>
                </span>
              </button>
            </li>
          )
        })}
      </ul>
      <p className="text-xs text-muted-foreground">
        Bars to the right mean more spending than usual, bars to the left less.
        {unchanged > 0 &&
          ` ${unchanged} ${unchanged === 1 ? "category is" : "categories are"} unchanged.`}
      </p>
      {rows.length > SHOWN && (
        <Button variant="outline" onClick={() => setAll(!all)}>
          {all ? "Show fewer changes" : `Show all ${rows.length} changes`}
        </Button>
      )}
    </Section>
  )
}
