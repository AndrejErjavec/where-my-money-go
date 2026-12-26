import type { LedgerTransaction } from "@/lib/ledger-api"
import { Button } from "@/components/ui/button"
import { useRef } from "react"
import { Menu } from "@base-ui/react/menu"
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
  const trigger = useRef<HTMLButtonElement>(null)
  const item = (
    kind: TransactionAction["kind"],
    label: string,
    className = ""
  ) => (
    <Menu.Item
      className={`cursor-default rounded-md px-3 py-2 outline-none data-highlighted:bg-muted ${className}`}
      onClick={() => onAction({ entry, kind, trigger: trigger.current })}
    >
      {label}
    </Menu.Item>
  )
  return (
    <Menu.Root>
      <Menu.Trigger
        ref={trigger}
        render={<Button variant="ghost" size="sm" />}
        aria-label={`Actions for ${entry.display_name ?? entry.namen}`}
      >
        <DotsThreeIcon />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner align="end" sideOffset={4} className="z-50">
          <Menu.Popup className="min-w-44 rounded-lg border bg-popover p-1 text-sm text-popover-foreground shadow-lg outline-none">
            {item("edit", "Edit")}
            {(!entry.is_internal_transfer ||
              entry.returned_amount !== "0.00") &&
              item(
                "returns",
                entry.direction === "expense" ? "Returns" : "Refund for…"
              )}
            {item("delete", "Delete", "text-destructive")}
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  )
}
