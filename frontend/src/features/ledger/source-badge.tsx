import type { LedgerTransaction } from "@/lib/ledger-api"

// Imported is the norm, so only hand-entered transactions are marked.
export function SourceBadge({ entry }: { entry: LedgerTransaction }) {
  if (entry.source !== "manual") return null
  return (
    <span className="ml-1.5 inline-flex items-center gap-1 rounded-md border border-primary/30 bg-primary/10 px-1.5 py-0.5 align-middle text-[11px] leading-none font-semibold whitespace-nowrap">
      <span aria-hidden="true" className="size-1.5 rounded-full bg-primary" />
      Manual
    </span>
  )
}
