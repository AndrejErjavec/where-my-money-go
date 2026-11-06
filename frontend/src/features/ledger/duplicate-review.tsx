import { useEffect, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { TransactionDetails } from "./transaction-details"
import type { LedgerTransaction, LedgerUpload } from "@/lib/ledger-api"

export function DuplicateReview({
  conflicts,
  decisions,
  onDecision,
  candidates,
  error,
  reload,
  busy,
}: {
  conflicts: LedgerUpload["imported"]["conflicts"]
  decisions: Record<number, string | null>
  onDecision: (row: number, id: string | null) => void
  candidates: LedgerTransaction[]
  error: string
  reload: () => void
  busy: boolean
}) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    heading.current?.focus()
  }, [])
  const [page, setPage] = useState(0)
  const current = Math.min(
    page,
    Math.max(0, Math.ceil(conflicts.length / 10) - 1)
  )
  const byId = new Map(candidates.map((entry) => [entry.id, entry]))
  const chosen = conflicts.filter((item) =>
    Object.hasOwn(decisions, item.row_number)
  ).length
  return (
    <section
      className="space-y-4 rounded-lg border p-4"
      aria-labelledby="duplicate-heading"
    >
      <h3
        ref={heading}
        tabIndex={-1}
        id="duplicate-heading"
        className="font-semibold"
      >
        Review possible duplicates
      </h3>
      <p className="text-sm text-muted-foreground">
        Choose whether each CSV row is a separate transaction or matches one
        already saved. Nothing is added until every row has a choice.
      </p>
      <p role="status" className="text-sm">
        {chosen} of {conflicts.length} duplicate rows decided
      </p>
      {error && (
        <div className="space-y-2">
          <p role="alert" className="text-sm text-destructive">
            Could not load matching transactions: {error}
          </p>
          <Button
            type="button"
            variant="outline"
            onClick={reload}
            disabled={busy}
          >
            Reload matching transactions
          </Button>
        </div>
      )}
      <div
        className="max-h-96 space-y-5 overflow-y-auto"
        tabIndex={0}
        aria-label="Duplicate row choices"
      >
        {conflicts.slice(current * 10, (current + 1) * 10).map((item) => (
          <fieldset
            key={item.row_number}
            disabled={busy}
            className="space-y-2 border-t pt-3"
          >
            <legend className="px-1 text-sm font-medium">
              CSV row {item.row_number}
            </legend>
            {item.transaction_ids.map((id, index) => {
              const entry = byId.get(id)
              return (
                <label
                  key={id}
                  className="flex items-start gap-3 rounded-md border p-3 text-sm"
                >
                  <input
                    type="radio"
                    name={`duplicate-${item.row_number}`}
                    aria-label={`Link CSV row ${item.row_number} to existing transaction ${index + 1}`}
                    disabled={!entry}
                    checked={decisions[item.row_number] === id}
                    onChange={() => onDecision(item.row_number, id)}
                    className="mt-1 accent-primary"
                  />
                  <span className="min-w-0 flex-1">
                    <span className="mb-1 block">
                      Link to existing transaction {index + 1}
                    </span>
                    {entry ? (
                      <TransactionDetails entry={entry} />
                    ) : (
                      <span className="text-muted-foreground">
                        Transaction details unavailable; reload matches.
                      </span>
                    )}
                  </span>
                </label>
              )
            })}
            <label className="flex items-start gap-3 rounded-md border p-3 text-sm">
              <input
                type="radio"
                name={`duplicate-${item.row_number}`}
                checked={
                  Object.hasOwn(decisions, item.row_number) &&
                  decisions[item.row_number] === null
                }
                onChange={() => onDecision(item.row_number, null)}
                className="mt-1 accent-primary"
              />
              <span>
                Create a separate transaction for CSV row {item.row_number}
              </span>
            </label>
          </fieldset>
        ))}
      </div>
      {conflicts.length > 10 && (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            disabled={current === 0}
            onClick={() => setPage(current - 1)}
          >
            Previous duplicate rows
          </Button>
          <span className="text-sm">
            Rows {current * 10 + 1}–
            {Math.min((current + 1) * 10, conflicts.length)} of{" "}
            {conflicts.length}
          </span>
          <Button
            type="button"
            variant="outline"
            disabled={(current + 1) * 10 >= conflicts.length}
            onClick={() => setPage(current + 1)}
          >
            Next duplicate rows
          </Button>
        </div>
      )}
    </section>
  )
}
