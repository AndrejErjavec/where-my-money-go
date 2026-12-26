import { TableCell, TableHead, TableRow } from "@/components/ui/table"
import type { LedgerTransaction } from "@/lib/ledger-api"
import {
  TransactionActions,
  type TransactionAction,
} from "./transaction-details"
import { SourceBadge } from "./source-badge"
import { ReturnNote } from "./return-note"
import { useCategoryColors } from "@/features/categories/category-colors"
import { formatDate } from "@/lib/format-date"

export function TransactionColumns() {
  return (
    <TableRow>
      <TableHead>Value date</TableHead>
      <TableHead>Description</TableHead>
      <TableHead>Counterparty</TableHead>
      <TableHead>Category</TableHead>
      <TableHead>Direction</TableHead>
      <TableHead className="text-right">Amount (EUR)</TableHead>
      <TableHead className="text-right">Actions</TableHead>
    </TableRow>
  )
}

export function TransactionRow({
  entry,
  onAction,
  showHistoryDetails = false,
}: {
  entry: LedgerTransaction
  onAction: (action: TransactionAction) => void
  showHistoryDetails?: boolean
}) {
  const { colorOf } = useCategoryColors()
  return (
    <TableRow
      className={entry.is_internal_transfer ? "transfer-row" : undefined}
    >
      <TableCell data-column="date">
        {entry.transaction_date
          ? formatDate(entry.transaction_date)
          : "Date unavailable"}
        {showHistoryDetails && entry.booking_date && (
          <span className="block text-xs text-muted-foreground">
            Booked {formatDate(entry.booking_date)}
          </span>
        )}
      </TableCell>
      <TableCell
        data-column="description"
        className="max-w-72 min-w-44 break-words whitespace-normal"
      >
        <span className="block font-medium">
          {entry.display_name ?? entry.namen}
          <SourceBadge entry={entry} />
        </span>
        {entry.display_name && (
          <span className="block text-xs text-muted-foreground">
            Original: {entry.namen}
          </span>
        )}
        {showHistoryDetails && (
          <span className="block text-xs text-muted-foreground">
            Account: {entry.account_number ?? "—"}
          </span>
        )}
      </TableCell>
      <TableCell
        data-column="counterparty"
        className="max-w-52 min-w-32 break-words whitespace-normal text-muted-foreground"
      >
        {entry.counterparty ?? "No counterparty"}
      </TableCell>
      <TableCell
        data-column="category"
        className="max-w-52 min-w-32 break-words whitespace-normal"
      >
        <span
          className="category-chip"
          data-state={
            !entry.tag || entry.tag.source === "unknown"
              ? "untagged"
              : entry.tag.category_name === "Unknown"
                ? "unknown"
                : "tagged"
          }
        >
          {entry.tag && entry.tag.source !== "unknown" && (
            <span
              aria-hidden="true"
              className="size-2 shrink-0 rounded-full"
              style={{
                backgroundColor: colorOf(entry.tag.category_name),
              }}
            />
          )}
          {entry.tag?.source === "unknown"
            ? "Untagged"
            : (entry.tag?.category_name ??
              (entry.tag_stale ? "Needs refresh" : "Untagged"))}
        </span>
        {entry.tag_stale && entry.tag && (
          <span className="state-chip mt-1">Needs refresh</span>
        )}
        {showHistoryDetails && entry.tag && (
          <span className="block text-xs text-muted-foreground">
            {entry.tag.reviewed ? "Reviewed" : "Not reviewed"} ·{" "}
            {entry.tag.source === "ai"
              ? "AI suggestion"
              : entry.tag.source === "unknown"
                ? "Unresolved"
                : "Saved decision"}
          </span>
        )}
      </TableCell>
      <TableCell data-column="direction" className="whitespace-normal">
        <span className="direction-chip" data-direction={entry.direction}>
          {entry.direction === "income" ? "Income" : "Expense"}
        </span>
        {entry.is_internal_transfer && (
          <span className="mt-1 block text-[11px] leading-snug font-normal whitespace-normal text-muted-foreground">
            ⇄ Internal transfer
          </span>
        )}
      </TableCell>
      <TableCell
        data-column="amount"
        className="text-right font-semibold tabular-nums"
      >
        {entry.net_amount} {entry.currency}
        <ReturnNote entry={entry} />
      </TableCell>
      <TableCell data-column="actions" className="text-right">
        <TransactionActions entry={entry} onAction={onAction} />
      </TableCell>
    </TableRow>
  )
}
