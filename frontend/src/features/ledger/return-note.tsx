import type { LedgerTransaction } from "@/lib/ledger-api"

/** Explains why a transaction counts less than the bank amount. */
export function ReturnNote({ entry }: { entry: LedgerTransaction }) {
  if (entry.returned_amount === "0.00") return null
  const full = entry.net_amount === "0.00"
  const original = entry.amount.replace("-", "")
  return (
    <span className="block text-[11px] leading-snug font-normal whitespace-normal text-muted-foreground">
      {entry.direction === "expense"
        ? full
          ? `↩ Fully returned: ${original} ${entry.currency}`
          : `↩ Partial return: ${entry.returned_amount} of ${original} returned`
        : full
          ? `↩ Used as a return: ${original} ${entry.currency}`
          : `↩ ${entry.returned_amount} of ${original} used as a return`}
    </span>
  )
}
