import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableHeader } from "@/components/ui/table"
import type { TransactionAction } from "@/features/ledger/transaction-details"
import {
  TransactionColumns,
  TransactionRow,
} from "@/features/ledger/transaction-row"
import type { InsightPeriod } from "@/lib/ledger-api"
import { CashFlow } from "./cash-flow"
import { CategoryTrends } from "./category-trends"
import type { OpenTransactions } from "./drill-down"
import { Headline } from "./headline"
import { Merchants } from "./merchants"
import { Section } from "./section"
import { useInsights } from "./use-insights"
import { WhatChanged } from "./what-changed"

const periods: { value: InsightPeriod; label: string }[] = [
  { value: "3", label: "3 months" },
  { value: "6", label: "6 months" },
  { value: "12", label: "12 months" },
  { value: "all", label: "All time" },
]

export function InsightsPanel({
  refreshToken,
  active,
  onAction,
  onOpen,
  onReview,
}: {
  refreshToken: number
  active: boolean
  onAction: (action: TransactionAction) => void
  onOpen: OpenTransactions
  onReview: () => void
}) {
  const [period, setPeriod] = useState<InsightPeriod>("12")
  const [month, setMonth] = useState<string>()
  const { data, loading, error, refresh } = useInsights(
    period,
    month,
    active,
    refreshToken
  )
  return (
    <div className="min-w-0 space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <div
          className="flex max-w-full gap-1 overflow-x-auto rounded-lg bg-muted p-1"
          role="group"
          aria-label="Insights period"
        >
          {periods.map((item) => (
            <Button
              key={item.value}
              size="sm"
              variant="ghost"
              aria-pressed={period === item.value}
              className={period === item.value ? "bg-card shadow-sm" : ""}
              onClick={() => setPeriod(item.value)}
            >
              {item.label}
            </Button>
          ))}
        </div>
        <Button variant="outline" disabled={loading} onClick={refresh}>
          Refresh insights
        </Button>
        {data?.data_to && (
          <span className="text-xs text-muted-foreground">
            Saved transactions from {data.data_from} to {data.data_to}
          </span>
        )}
      </div>
      <div hidden={!loading && !error} className="text-sm" aria-live="polite">
        {loading && <p role="status">Updating insights…</p>}
        {error && (
          <p role="alert" className="text-destructive">
            {error}
            {data && " Showing previous results."}
          </p>
        )}
      </div>
      {data && data.months.length === 0 && (
        <p className="rounded-lg border border-dashed p-5 text-sm text-muted-foreground">
          No dated transactions yet. Import a bank file to see insights.
        </p>
      )}
      {data && data.months.length > 0 && (
        <div
          className="min-w-0 space-y-6"
          role="region"
          aria-label="Insights overview"
          aria-busy={loading}
        >
          {data.untagged_share !== null && data.untagged_share !== "0.0" && (
            <div
              role="status"
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-primary/20 bg-primary/5 px-4 py-3 text-sm"
            >
              <span>
                {data.untagged_share}% of spending in these months (
                {data.untagged} EUR) is untagged, so the category figures are
                incomplete.
              </span>
              <Button size="sm" onClick={onReview}>
                Review untagged
              </Button>
            </div>
          )}
          <Headline data={data} />
          <CashFlow months={data.months} onOpen={onOpen} />
          <div className="grid items-start gap-6 xl:grid-cols-2">
            {data.change && (
              <WhatChanged
                change={data.change}
                onMonth={setMonth}
                onOpen={onOpen}
              />
            )}
            <Merchants data={data} onOpen={onOpen} />
          </div>
          <CategoryTrends
            months={data.months}
            categories={data.categories}
            onOpen={onOpen}
          />
          {data.largest.length > 0 && (
            <Section
              title="Biggest expenses"
              description="The largest single payments in these months."
            >
              <Table
                className="transaction-table"
                aria-label="Biggest expenses"
              >
                <TableHeader>
                  <TransactionColumns />
                </TableHeader>
                <TableBody>
                  {data.largest.map((entry) => (
                    <TransactionRow
                      key={entry.id}
                      entry={entry}
                      onAction={onAction}
                    />
                  ))}
                </TableBody>
              </Table>
            </Section>
          )}
          {data.undated_count > 0 && (
            <p className="text-xs text-muted-foreground">
              {data.undated_count} transaction
              {data.undated_count === 1 ? " has" : "s have"} no value date and
              cannot be placed in a month.
            </p>
          )}
        </div>
      )}
    </div>
  )
}
