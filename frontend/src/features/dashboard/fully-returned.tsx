import { useMemo, useState } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Table, TableBody, TableHeader } from "@/components/ui/table"
import type { TransactionAction } from "@/features/ledger/transaction-details"
import {
  TransactionColumns,
  TransactionRow,
} from "@/features/ledger/transaction-row"
import type { DashboardOptions } from "@/lib/ledger-api"
import { useDashboardQuery } from "./use-dashboard-query"

/** Purchases whose money all came back. They follow the list filters and count nowhere. */
export function FullyReturned({
  options,
  active,
  refreshToken,
  reload,
  onAction,
}: {
  options: DashboardOptions
  active: boolean
  refreshToken: number
  reload: number
  onAction: (action: TransactionAction) => void
}) {
  const [position, setPosition] = useState({ scope: "", offset: 0 })
  // Paging restarts when the filters change, not when the main list turns a page.
  const scope = JSON.stringify({ ...options, offset: undefined })
  const offset = position.scope === scope ? position.offset : 0
  const query = useMemo(
    () => ({ ...options, returned_only: true, offset }),
    [options, offset]
  )
  const { data, loading, error } = useDashboardQuery(
    query,
    active,
    refreshToken,
    reload
  )
  const page = data?.transactions
  return (
    <Card
      className="min-w-0"
      role="region"
      aria-label="Fully returned"
      aria-busy={loading}
    >
      <CardHeader className="space-y-1">
        <CardTitle>Fully returned</CardTitle>
        <p className="text-sm text-muted-foreground">
          All of the money came back, so these are not counted in expenses.
        </p>
      </CardHeader>
      <CardContent className="min-w-0 space-y-4">
        {loading && !page && <p role="status">Loading returns…</p>}
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
            {page && " Showing previous results."}
          </p>
        )}
        {page && (
          <>
            <Table
              className="transaction-table"
              aria-label="Fully returned transactions"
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
            {page.total > page.limit && (
              <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
                <p role="status">
                  {page.offset + 1}–{page.offset + page.entries.length} of{" "}
                  {page.total} fully returned
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    disabled={loading || page.offset === 0}
                    onClick={() =>
                      setPosition({
                        scope,
                        offset: Math.max(0, page.offset - page.limit),
                      })
                    }
                  >
                    Previous returned
                  </Button>
                  <Button
                    variant="outline"
                    disabled={loading || page.offset + page.limit >= page.total}
                    onClick={() =>
                      setPosition({ scope, offset: page.offset + page.limit })
                    }
                  >
                    Next returned
                  </Button>
                </div>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
