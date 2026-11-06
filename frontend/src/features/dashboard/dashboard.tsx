import type { TransactionAction } from "@/features/ledger/transaction-details"
import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { SelectField } from "@/components/ui/select-field"
import { TransactionList } from "./transaction-list"
import { useDashboardQuery, type DashboardScope } from "./use-dashboard-query"
import { CategoryChart, type Category } from "./chart"
import { periodRange, periods, type Period } from "./dates"

export function DashboardPanel({
  refreshToken,
  active,
  onAction,
  onCategory,
  onReview,
}: {
  onCategory: (scope: DashboardScope, name: string) => void
  onReview: () => void
  refreshToken: number
  active: boolean
  onAction: (action: TransactionAction) => void
}) {
  const [filters, setFilters] = useState<DashboardScope>({})
  const [period, setPeriod] = useState<Period>("all")
  const [reload, setReload] = useState(0)
  const { data, loading, error, invalidDates } = useDashboardQuery(
    filters,
    active,
    refreshToken,
    reload
  )
  function filter(update: Partial<DashboardScope>) {
    setFilters((previous) => ({ ...previous, ...update }))
  }
  const untagged = (data?.categories ?? [])
    .filter((item) => item.category_id === null)
    .reduce((sum, item) => sum + item.count, 0)
  function selectCategory(category: Category) {
    onCategory(
      {
        ...filters,
        direction: category.direction,
        category_id: category.category_id ?? undefined,
        untagged: category.category_id === null,
      },
      category.category_name
    )
  }
  return (
    <div className="min-w-0 space-y-6">
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <div
            className="flex max-w-full gap-1 overflow-x-auto rounded-lg bg-muted p-1"
            aria-label="Period shortcuts"
          >
            {periods
              .filter((item) =>
                ["all", "7d", "30d", "365d"].includes(item.value)
              )
              .map((item) => (
                <Button
                  key={item.value}
                  size="sm"
                  variant="ghost"
                  aria-pressed={period === item.value}
                  className={period === item.value ? "bg-card shadow-sm" : ""}
                  onClick={() => {
                    setPeriod(item.value)
                    if (item.value !== "custom") filter(periodRange(item.value))
                  }}
                >
                  {item.label}
                </Button>
              ))}
          </div>
          <div className="min-w-0">
            <Label htmlFor="dashboard-period" className="sr-only">
              Period
            </Label>
            <SelectField
              id="dashboard-period"
              value={period}
              options={periods}
              onValueChange={(value) => {
                const next = periods.find((item) => item.value === value)
                if (!next) return
                setPeriod(next.value)
                if (next.value !== "custom") filter(periodRange(next.value))
              }}
            />
          </div>
          <Button
            variant="outline"
            disabled={loading || invalidDates}
            onClick={() => setReload((n) => n + 1)}
          >
            Refresh dashboard
          </Button>
        </div>
        {period === "custom" && (
          <div className="grid max-w-xl gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="dashboard-from">Dashboard from date</Label>
              <Input
                id="dashboard-from"
                type="date"
                aria-invalid={invalidDates}
                value={filters.date_from ?? ""}
                onChange={(e) =>
                  filter({ date_from: e.target.value || undefined })
                }
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="dashboard-to">Dashboard to date</Label>
              <Input
                id="dashboard-to"
                type="date"
                aria-invalid={invalidDates}
                value={filters.date_to ?? ""}
                onChange={(e) =>
                  filter({ date_to: e.target.value || undefined })
                }
              />
            </div>
          </div>
        )}
        <p className="text-xs text-muted-foreground">
          {filters.date_from || filters.date_to
            ? `${filters.date_from ?? "Any start date"} – ${filters.date_to ?? "Any end date"}`
            : "All saved dates"}{" "}
          · Undated transactions appear only in All time.
        </p>
        {invalidDates && (
          <p role="alert">From date must be on or before to date.</p>
        )}
      </div>
      <div
        hidden={!loading && !invalidDates && !error}
        className="text-sm"
        aria-live="polite"
      >
        {loading && <p role="status">Updating overview…</p>}
        {invalidDates && data && (
          <p>Showing previous overview until the dates are valid.</p>
        )}
        {!invalidDates && error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
            {data && " Showing previous overview."}
          </p>
        )}
      </div>
      {untagged > 0 && !invalidDates && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-primary/20 bg-primary/5 px-4 py-3 text-sm"
        >
          <span>
            {untagged} untagged transaction{untagged === 1 ? "" : "s"} in this
            period.
          </span>
          <Button size="sm" onClick={onReview}>
            Review them
          </Button>
        </div>
      )}
      {data && (
        <div
          className="space-y-6"
          role="region"
          aria-label="Dashboard overview"
          aria-busy={loading}
        >
          <Card className="gap-0 py-0">
            <div className="overview-split">
              <CategoryChart
                title="Income"
                amount={data.income}
                currency={data.currency}
                categories={data.categories.filter(
                  (c) => c.direction === "income"
                )}
                onSelect={selectCategory}
              />
              <CategoryChart
                title="Expenses"
                amount={data.expenses}
                currency={data.currency}
                categories={data.categories.filter(
                  (c) => c.direction === "expense"
                )}
                onSelect={selectCategory}
              />
            </div>
            <p className="overview-footer">
              Totals sum amount magnitudes by recorded income/expense direction,
              excluding transfers between your own accounts. These are volumes,
              not an account balance. Undated transactions appear only with no
              date filter. Select a category band or row to open matching
              transactions.
            </p>
          </Card>
        </div>
      )}
      <TransactionList
        scope={filters}
        active={active}
        refreshToken={refreshToken}
        reload={reload}
        onAction={onAction}
      />
    </div>
  )
}
