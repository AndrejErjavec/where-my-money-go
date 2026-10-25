import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { errorMessage } from "@/lib/api"
import {
  ledgerHistory,
  type HistoryOptions,
  type LedgerHistory,
  type LedgerTransaction,
} from "@/lib/ledger-api"

export function TransactionDetails({ entry }: { entry: LedgerTransaction }) {
  return (
    <span className="block space-y-1 break-words whitespace-normal">
      <span className="block font-medium">{entry.namen}</span>
      <span className="block text-xs text-muted-foreground">
        {entry.transaction_date ?? "Date unavailable"} ·{" "}
        {entry.direction === "income" ? "Income" : "Expense"} · {entry.amount}{" "}
        {entry.currency}
      </span>
      <span className="block text-xs text-muted-foreground">
        {entry.counterparty ?? "No counterparty"}
      </span>
    </span>
  )
}
export function LedgerHistoryPanel({ refreshToken }: { refreshToken: number }) {
  const [filters, setFilters] = useState<HistoryOptions>({
    limit: 25,
    offset: 0,
  })
  const [result, setResult] = useState<{
    key: string
    page?: LedgerHistory
    error?: string
  }>()
  const [reload, setReload] = useState(0)
  const key = JSON.stringify([filters, refreshToken, reload])
  const loading = result?.key !== key
  useEffect(() => {
    let active = true
    ledgerHistory(filters)
      .then((page) => {
        if (active) setResult({ key, page })
      })
      .catch((reason: unknown) => {
        if (active) setResult({ key, error: errorMessage(reason) })
      })
    return () => {
      active = false
    }
  }, [filters, key])
  const page = loading ? undefined : result?.page
  const error = loading ? "" : result?.error
  function filter(update: Partial<HistoryOptions>) {
    setFilters((previous) => ({ ...previous, ...update, offset: 0 }))
  }
  return (
    <Card className="min-w-0" aria-labelledby="history-heading">
      <CardHeader className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <CardTitle id="history-heading">Saved transactions</CardTitle>
          <CardDescription>
            History stays available after you close the page.
          </CardDescription>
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
        <div className="flex flex-wrap gap-3">
          <div className="space-y-2">
            <Label htmlFor="ledger-from">From date</Label>
            <Input
              id="ledger-from"
              type="date"
              value={filters.date_from ?? ""}
              onChange={(event) =>
                filter({ date_from: event.target.value || undefined })
              }
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="ledger-to">To date</Label>
            <Input
              id="ledger-to"
              type="date"
              value={filters.date_to ?? ""}
              onChange={(event) =>
                filter({ date_to: event.target.value || undefined })
              }
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="ledger-direction">Transaction direction</Label>
            <NativeSelect
              id="ledger-direction"
              value={filters.direction ?? ""}
              onChange={(event) =>
                filter({
                  direction:
                    event.target.value === "income"
                      ? "income"
                      : event.target.value === "expense"
                        ? "expense"
                        : undefined,
                })
              }
            >
              <NativeSelectOption value="">All transactions</NativeSelectOption>
              <NativeSelectOption value="expense">Expense</NativeSelectOption>
              <NativeSelectOption value="income">Income</NativeSelectOption>
            </NativeSelect>
          </div>
        </div>
        {loading && <p role="status">Loading transactions…</p>}
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        {page && (
          <>
            {page.entries.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No saved transactions match this view.
              </p>
            ) : (
              <Table aria-label="Saved transactions">
                <TableHeader>
                  <TableRow>
                    <TableHead>Transaction</TableHead>
                    <TableHead>Account</TableHead>
                    <TableHead>Tag</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {page.entries.map((entry) => (
                    <TableRow key={entry.id}>
                      <TableCell className="max-w-md min-w-52">
                        <TransactionDetails entry={entry} />
                        {entry.booking_date && (
                          <span className="text-xs text-muted-foreground">
                            Booked {entry.booking_date}
                          </span>
                        )}
                      </TableCell>
                      <TableCell className="max-w-48 text-xs break-all whitespace-normal">
                        {entry.account_number ?? "—"}
                      </TableCell>
                      <TableCell className="min-w-36 whitespace-normal">
                        <span className="block">
                          {entry.tag?.category_name ??
                            (entry.tag_stale ? "Needs refresh" : "Not tagged")}
                        </span>
                        {entry.tag && (
                          <span className="text-xs text-muted-foreground">
                            {entry.tag.reviewed ? "Reviewed" : "Not reviewed"} ·{" "}
                            {entry.tag.source === "ai"
                              ? "AI suggestion"
                              : entry.tag.source === "unknown"
                                ? "Unresolved"
                                : "Saved decision"}
                          </span>
                        )}
                      </TableCell>
                    </TableRow>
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
                  disabled={page.offset === 0}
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
