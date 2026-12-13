import type { TransactionAction } from "@/features/ledger/transaction-details"
import { useEffect, useId, useMemo, useState } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { MultiSelectField } from "@/components/ui/multi-select-field"
import { useCategoryColors } from "@/features/categories/category-colors"
import {
  TransactionFilters,
  transactionSortOptions,
} from "./transaction-filters"
import { Table, TableBody, TableHeader } from "@/components/ui/table"
import { TransactionColumns, TransactionRow } from "./transaction-row"
import { errorMessage } from "@/lib/api"
import {
  ledgerHistory,
  type HistoryOptions,
  type LedgerHistory,
} from "@/lib/ledger-api"

// Option value for transactions without a valid category; category IDs are
// server-generated and never take this form.
const UNTAGGED = "__untagged__"

export function LedgerHistoryPanel({
  refreshToken,
  active,
  onAction,
}: {
  refreshToken: number
  active: boolean
  onAction: (action: TransactionAction) => void
}) {
  const id = useId()
  const title = "Saved transactions"
  const [filters, setFilters] = useState<HistoryOptions>({
    limit: 25,
    offset: 0,
    sort: "date_desc",
  })
  const [result, setResult] = useState<{
    key: string
    page?: LedgerHistory
    error?: string
  }>()
  const [reload, setReload] = useState(0)
  const { categories } = useCategoryColors()
  // A selected category may have been deleted since it was chosen; asking for
  // it would fail, so the request only names categories that still exist.
  const query = useMemo<HistoryOptions>(() => {
    if (!filters.category_id || categories.length === 0) return filters
    const known = new Set(categories.map((category) => category.id))
    const category_id = filters.category_id.filter((id) => known.has(id))
    return {
      ...filters,
      category_id: category_id.length ? category_id : undefined,
    }
  }, [filters, categories])
  const categoryOptions = useMemo(
    () => [
      { value: UNTAGGED, label: "Untagged", color: null },
      ...categories.map((category) => ({
        value: category.id,
        label: category.name,
        color: category.color,
      })),
    ],
    [categories]
  )
  const selectedCategories = [
    ...(query.untagged ? [UNTAGGED] : []),
    ...(query.category_id ?? []),
  ]
  const key = JSON.stringify([query, refreshToken, reload])
  const loading = result?.key !== key
  useEffect(() => {
    if (!active) return
    let current = true
    ledgerHistory(query)
      .then((page) => {
        if (current) setResult({ key, page })
      })
      .catch((reason: unknown) => {
        if (current)
          setResult((previous) => ({
            key,
            page: previous?.page,
            error: errorMessage(reason),
          }))
      })
    return () => {
      current = false
    }
  }, [active, query, key])
  const page = result?.page
  const error = loading ? "" : result?.error
  function filter(update: Partial<HistoryOptions>) {
    setFilters((previous) => ({ ...previous, ...update, offset: 0 }))
  }
  return (
    <Card className="min-w-0" aria-labelledby={`${id}-heading`}>
      <CardHeader className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <CardTitle id={`${id}-heading`}>{title}</CardTitle>
        </div>
        <Button
          variant="outline"
          disabled={loading}
          onClick={() => setReload((n) => n + 1)}
        >
          Refresh history
        </Button>
      </CardHeader>
      <CardContent className="min-w-0 space-y-4">
        <TransactionFilters
          search={filters.search ?? ""}
          sort={filters.sort ?? "date_desc"}
          sortOptions={transactionSortOptions}
          direction={filters.direction}
          onSearch={(search) => filter({ search: search || undefined })}
          onSort={(sort) => filter({ sort })}
          onDirection={(direction) => filter({ direction })}
          source={filters.source}
          onSource={(source) => filter({ source })}
          extra={
            <div className="min-w-0 space-y-2">
              <Label htmlFor={`${id}-categories`}>Categories</Label>
              <MultiSelectField
                id={`${id}-categories`}
                className="w-full"
                placeholder="All categories"
                value={selectedCategories}
                options={categoryOptions}
                onValueChange={(values) => {
                  const category_id = values.filter(
                    (value) => value !== UNTAGGED
                  )
                  filter({
                    category_id: category_id.length ? category_id : undefined,
                    untagged: values.includes(UNTAGGED) || undefined,
                  })
                }}
              />
            </div>
          }
        />
        <div className="flex flex-wrap gap-3">
          <div className="space-y-2">
            <Label htmlFor={`${id}-from`}>From date</Label>
            <Input
              id={`${id}-from`}
              type="date"
              value={filters.date_from ?? ""}
              onChange={(event) =>
                filter({ date_from: event.target.value || undefined })
              }
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor={`${id}-to`}>To date</Label>
            <Input
              id={`${id}-to`}
              type="date"
              value={filters.date_to ?? ""}
              onChange={(event) =>
                filter({ date_to: event.target.value || undefined })
              }
            />
          </div>
        </div>
        {loading && <p role="status">Loading transactions…</p>}
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
            {page && " Showing previous results."}
          </p>
        )}
        {page && (
          <>
            {page.entries.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No saved transactions match this view.
              </p>
            ) : (
              <Table className="transaction-table" aria-label={title}>
                <TableHeader>
                  <TransactionColumns />
                </TableHeader>
                <TableBody>
                  {page.entries.map((entry) => (
                    <TransactionRow
                      key={entry.id}
                      entry={entry}
                      onAction={onAction}
                      showHistoryDetails
                    />
                  ))}
                </TableBody>
              </Table>
            )}
            <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
              <p role="status">
                {page.total === 0
                  ? "0 transactions"
                  : `${page.offset + 1}–${Math.min(page.offset + page.entries.length, page.total)} of ${page.total} transactions`}
              </p>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  disabled={loading || !!error || page.offset === 0}
                  onClick={() =>
                    setFilters({
                      ...filters,
                      offset: Math.max(0, page.offset - page.limit),
                    })
                  }
                >
                  Previous transactions
                </Button>
                <Button
                  variant="outline"
                  disabled={
                    loading ||
                    !!error ||
                    page.offset + page.limit >= page.total ||
                    page.offset + page.limit > 1_000_000
                  }
                  onClick={() =>
                    setFilters({ ...filters, offset: page.offset + page.limit })
                  }
                >
                  Next transactions
                </Button>
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
