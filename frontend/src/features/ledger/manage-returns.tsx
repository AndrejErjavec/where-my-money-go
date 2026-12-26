import { useEffect, useId, useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { errorMessage } from "@/lib/api"
import {
  addLedgerReturn,
  ledgerReturnCandidates,
  ledgerReturns,
  removeLedgerReturn,
  type LedgerReturns,
  type LedgerTransaction,
  type ReturnSource,
} from "@/lib/ledger-api"
import { normalizeAmount } from "./manual-draft"
import {
  cents,
  describe,
  MatchPicker,
  RecordedList,
  ReturnDialog,
} from "./return-dialog"

type Mode = "link" | "typed"
type Candidates = Awaited<ReturnType<typeof ledgerReturnCandidates>>

export function ManageReturns({
  entry,
  onClose,
  onChanged,
  returnFocus,
}: {
  entry: LedgerTransaction
  onClose: () => void
  onChanged: () => void
  returnFocus?: HTMLButtonElement | null
}) {
  const id = useId()
  const [state, setState] = useState<LedgerReturns>()
  const [mode, setMode] = useState<Mode>("link")
  const [search, setSearch] = useState("")
  const [offset, setOffset] = useState(0)
  const [candidates, setCandidates] = useState<Candidates>()
  const [selected, setSelected] = useState<ReturnSource | null>(null)
  const [amount, setAmount] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [reload, setReload] = useState(0)

  useEffect(() => {
    let current = true
    ledgerReturns(entry.id)
      .then((next) => {
        if (current) setState(next)
      })
      .catch((reason: unknown) => {
        if (current) setError(errorMessage(reason))
      })
    return () => {
      current = false
    }
  }, [entry.id, reload])

  useEffect(() => {
    if (mode !== "link") return
    let current = true
    const timer = setTimeout(() => {
      ledgerReturnCandidates(entry.id, { search, offset, limit: 5 })
        .then((next) => {
          if (current) setCandidates(next)
        })
        .catch((reason: unknown) => {
          if (current) setError(errorMessage(reason))
        })
    }, 200)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [entry.id, mode, search, offset, reload])

  const remaining = state?.remaining_amount
  const value = normalizeAmount(amount)
  const complete = remaining === "0.00"
  const match = (source: ReturnSource) => ({
    id: source.transaction_id,
    title: describe(source),
    detail: [
      `${source.available} ${entry.currency} available`,
      source.counterparty,
    ]
      .filter(Boolean)
      .join(" · "),
  })

  function pick(source: ReturnSource) {
    setSelected(source)
    if (!remaining) return
    setAmount(
      cents(source.available) < cents(remaining) ? source.available : remaining
    )
  }

  // A failed save keeps the draft and reloads what is saved, so it can be resubmitted.
  async function write(
    action: () => Promise<LedgerReturns>,
    saved: () => void
  ) {
    setBusy(true)
    setError("")
    try {
      setState(await action())
      saved()
      onChanged()
    } catch (reason: unknown) {
      setError(errorMessage(reason))
    } finally {
      setReload((n) => n + 1)
      setBusy(false)
    }
  }

  function add() {
    if (busy || !state || !value || (mode === "link" && !selected)) return
    void write(
      () =>
        addLedgerReturn(entry.id, {
          amount: value,
          return_transaction_id:
            mode === "link" ? (selected?.transaction_id ?? null) : null,
          expected_revision: state.returns_revision,
        }),
      () => {
        setSelected(null)
        setAmount("")
        setOffset(0)
      }
    )
  }

  return (
    <ReturnDialog
      title="Returns"
      entry={entry}
      busy={busy}
      onClose={onClose}
      returnFocus={returnFocus}
    >
      {!state && !error && <p role="status">Loading returns…</p>}
      {state && (
        <>
          <p role="status" className="text-sm font-medium">
            Returned {state.returned_amount} {entry.currency} · counts as{" "}
            {state.remaining_amount} {entry.currency}
          </p>
          <RecordedList
            label="Recorded returns"
            noun="return"
            busy={busy}
            items={state.returns.map((item) => ({
              id: item.id,
              amount: `${item.amount} ${entry.currency}`,
              description: item.source
                ? describe(item.source)
                : "Typed amount, no bank transaction",
            }))}
            onRemove={(returnId) =>
              void write(
                () =>
                  removeLedgerReturn(
                    entry.id,
                    returnId,
                    state.returns_revision
                  ),
                () => {}
              )
            }
          />
        </>
      )}
      {state && !complete && (
        <form
          className="space-y-3 border-t pt-3"
          onSubmit={(event) => {
            event.preventDefault()
            add()
          }}
        >
          <fieldset className="flex flex-wrap gap-4 text-sm">
            <legend className="mb-2 font-medium">Add a return</legend>
            {(
              [
                ["link", "Incoming transaction"],
                ["typed", "Type amount only"],
              ] as const
            ).map(([option, label]) => (
              <label key={option} className="flex items-center gap-2">
                <input
                  type="radio"
                  name={`${id}-mode`}
                  checked={mode === option}
                  disabled={busy}
                  onChange={() => {
                    setMode(option)
                    setSelected(null)
                  }}
                />
                {label}
              </label>
            ))}
          </fieldset>
          {mode === "link" && (
            <MatchPicker
              label="Search incoming transactions"
              empty="No incoming transaction is available. You can type the amount instead."
              search={search}
              onSearch={(value) => {
                setSearch(value)
                setOffset(0)
              }}
              page={
                candidates && {
                  ...candidates,
                  entries: candidates.entries.map(match),
                }
              }
              onOffset={setOffset}
              selected={selected && match(selected)}
              onSelect={(sourceId) => {
                const source = candidates?.entries.find(
                  (item) => item.transaction_id === sourceId
                )
                if (source) pick(source)
              }}
              disabled={busy}
            />
          )}
          <div className="space-y-2">
            <Label htmlFor={`${id}-amount`}>
              Returned amount ({entry.currency})
            </Label>
            <Input
              id={`${id}-amount`}
              inputMode="decimal"
              value={amount}
              disabled={busy}
              aria-invalid={amount !== "" && !value}
              onChange={(event) => setAmount(event.target.value)}
            />
            {mode === "typed" && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => setAmount(state.remaining_amount)}
              >
                Everything ({state.remaining_amount})
              </Button>
            )}
          </div>
          <Button
            type="submit"
            disabled={busy || !value || (mode === "link" && !selected)}
          >
            {busy ? "Saving…" : "Add return"}
          </Button>
        </form>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </ReturnDialog>
  )
}
