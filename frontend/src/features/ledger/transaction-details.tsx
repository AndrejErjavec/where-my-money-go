import type { LedgerTransaction } from "@/lib/ledger-api"
import { Button } from "@/components/ui/button"
import { DotsThreeIcon } from "@phosphor-icons/react"
import { formatDate } from "@/lib/format-date"
import { SourceBadge } from "./source-badge"
import { ReturnNote } from "./return-note"

export interface TransactionAction {
  entry: LedgerTransaction
  kind: "edit" | "returns" | "delete"
  trigger: HTMLButtonElement | null
}

export function TransactionDetails({
  entry,
  onAction,
}: {
  entry: LedgerTransaction
  onAction?: (action: TransactionAction) => void
}) {
  return (
    <span className="block space-y-1 break-words whitespace-normal">
      <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="min-w-0 font-medium">
          {entry.display_name ?? entry.namen}
          <SourceBadge entry={entry} />
        </span>
        {onAction && <TransactionActions entry={entry} onAction={onAction} />}
      </span>
      {entry.display_name && (
        <span className="block text-xs text-muted-foreground">
          Original: {entry.namen}
        </span>
      )}
      <span className="block text-xs text-muted-foreground">
        {entry.transaction_date
          ? formatDate(entry.transaction_date)
          : "Date unavailable"}{" "}
        · {entry.direction === "income" ? "Income" : "Expense"} · {entry.amount}{" "}
        {entry.currency}
      </span>
      <ReturnNote entry={entry} />
      {entry.is_internal_transfer && (
        <span className="block text-[11px] leading-snug font-normal text-muted-foreground">
          Internal transfer
        </span>
      )}
      <span className="block text-xs text-muted-foreground">
        {entry.counterparty ?? "No counterparty"}
      </span>
    </span>
  )
}

export function TransactionActions({
  entry,
  onAction,
}: {
  entry: LedgerTransaction
  onAction: (action: TransactionAction) => void
}) {
  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      aria-haspopup="dialog"
      aria-label={`Actions for ${entry.display_name ?? entry.namen}`}
      onClick={(event) =>
        onAction({ entry, kind: "edit", trigger: event.currentTarget })
      }
    >
      <DotsThreeIcon />
    </Button>
  )
}
