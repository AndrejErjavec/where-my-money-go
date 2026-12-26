import type { TransactionAction } from "@/features/ledger/transaction-details"
import { useMemo, useState } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  TransactionFilters,
  transactionSortOptions,
} from "@/features/ledger/transaction-filters"
import { Table, TableBody, TableHeader } from "@/components/ui/table"
import type { DashboardOptions } from "@/lib/ledger-api"
import {
  TransactionColumns,
  TransactionRow,
} from "@/features/ledger/transaction-row"
import { FullyReturned } from "./fully-returned"
import { useDashboardQuery, type DashboardScope } from "./use-dashboard-query"

export function TransactionList({
  scope,
  active,
  refreshToken,
  reload,
  onAction,
}: {
  scope: DashboardScope
  active: boolean
  refreshToken: number
  reload: number
  onAction: (action: TransactionAction) => void
}) {
  const [filters, setFilters] = useState<
    Pick<
      DashboardOptions,
      "search" | "sort" | "offset" | "direction" | "source"
    > & {
      scope: DashboardScope
    }
  >({ scope, sort: "date_desc", offset: 0 })
  const [retry, setRetry] = useState(0)
  const offset = filters.scope === scope ? (filters.offset ?? 0) : 0
  const options = useMemo(
    () => ({
      ...scope,
      direction: scope.direction ?? filters.direction,
      search: filters.search,
      sort: filters.sort,
      source: filters.source,
      offset,
      limit: 25,
    }),
    [
      scope,
      filters.direction,
      filters.search,
      filters.sort,
      filters.source,
      offset,
    ]
  )
  const { data, loading, error, invalidDates } = useDashboardQuery(
    options,
    active,
    refreshToken,
    reload + retry
  )
  const page = data?.transactions
  function filter(
    update: Partial<
      Pick<DashboardOptions, "search" | "sort" | "direction" | "source">
    >
  ) {
    setFilters((previous) => ({ ...previous, ...update, offset: 0, scope }))
  }
  function paginate(offset: number) {
    setFilters((previous) => ({ ...previous, scope, offset }))
  }
  return (
    <>
      <Card
        className="min-w-0"
        role="region"
        aria-label="Matching transactions"
        aria-busy={loading}
      >
        <CardHeader className="flex flex-wrap items-center justify-between gap-3">
          <CardTitle>Matching transactions</CardTitle>
          <Button
            variant="outline"
            disabled={loading || invalidDates}
            onClick={() => setRetry((n) => n + 1)}
          >
            Refresh transactions
          </Button>
        </CardHeader>
        <CardContent className="min-w-0 space-y-4">
          <TransactionFilters
            search={filters.search ?? ""}
            sort={filters.sort ?? "date_desc"}
            sortOptions={transactionSortOptions}
            direction={scope.direction ?? filters.direction}
            hideType={!!scope.direction}
            onSearch={(search) => filter({ search: search || undefined })}
            onSort={(sort) => filter({ sort })}
            onDirection={(direction) => filter({ direction })}
            source={filters.source}
            onSource={(source) => filter({ source })}
          />
          <div className="min-h-5 text-sm" aria-live="polite">
            {loading && <p role="status">Updating transactions…</p>}
            {error && (
              <p role="alert" className="text-destructive">
                {error}
                {page && " Showing previous results."}
              </p>
            )}
            {invalidDates && (
              <p>
                Choose a valid date range to update transactions.
                {page && " Showing previous results."}
              </p>
            )}
          </div>
          {page && (
            <>
              {page.total === 0 ? (
                <p>No transactions match these filters.</p>
              ) : (
                <Table
                  className="transaction-table"
                  aria-label="Dashboard transactions"
                >
                  <TableHeader>
                    <TransactionColumns />
                  </TableHeader>
                  <TableBody>
                    {page.entries.map((entry) => (
                      <TransactionRow
                        key={entry.id}
                        entry={entry}
                        onAction={onAction}
                      />
                    ))}
                  </TableBody>
                </Table>
              )}
              <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
                <p role="status">
                  {page.total === 0
                    ? "0 matching transactions"
                    : `${page.offset + 1}–${Math.min(page.offset + page.entries.length, page.total)} of ${page.total} matching transactions`}
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    disabled={
                      loading ||
                      invalidDates ||
                      Boolean(error) ||
                      page.offset === 0
                    }
                    onClick={() =>
                      paginate(Math.max(0, page.offset - page.limit))
                    }
                  >
                    Previous results
                  </Button>
                  <Button
                    variant="outline"
                    disabled={
                      loading ||
                      invalidDates ||
                      Boolean(error) ||
                      page.offset + page.limit >= page.total ||
                      page.offset + page.limit > 1_000_000
                    }
                    onClick={() => paginate(page.offset + page.limit)}
                  >
                    Next results
                  </Button>
                </div>
              </div>
            </>
          )}
        </CardContent>
      </Card>
      {!!data?.returned_count && (
        <FullyReturned
          options={options}
          active={active}
          refreshToken={refreshToken}
          reload={reload + retry}
          onAction={onAction}
        />
      )}
    </>
  )
}
