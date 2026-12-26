import { useEffect, useId, useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { errorMessage } from "@/lib/api"
import {
  addLedgerReturn,
  ledgerRefunds,
  ledgerRefundTargets,
  removeLedgerReturn,
  type LedgerRefunds,
  type LedgerTransaction,
  type RefundTarget,
} from "@/lib/ledger-api"
import { normalizeAmount } from "./manual-draft"
import {
  cents,
  describe,
  MatchPicker,
  RecordedList,
  ReturnDialog,
} from "./return-dialog"

type Targets = Awaited<ReturnType<typeof ledgerRefundTargets>>

/** The incoming side of a return: say which purchase this money came back for. */
export function MarkRefund({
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
  const [state, setState] = useState<LedgerRefunds>()
  const [search, setSearch] = useState("")
  const [offset, setOffset] = useState(0)
  const [targets, setTargets] = useState<Targets>()
  const [selected, setSelected] = useState<RefundTarget | null>(null)
  const [amount, setAmount] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [reload, setReload] = useState(0)

  useEffect(() => {
    let current = true
    ledgerRefunds(entry.id)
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
    let current = true
    const timer = setTimeout(() => {
      ledgerRefundTargets(entry.id, { search, offset, limit: 5 })
        .then((next) => {
          if (!current) return
          setTargets(next)
          // A retry after a conflict must carry the purchase's current revision.
          setSelected(
            (previous) =>
              next.entries.find(
                (item) => item.transaction_id === previous?.transaction_id
              ) ?? previous
          )
        })
        .catch((reason: unknown) => {
          if (current) setError(errorMessage(reason))
        })
    }, 200)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [entry.id, search, offset, reload])

  const available = state?.available_amount
  const value = normalizeAmount(amount)
  const match = (purchase: RefundTarget) => ({
    id: purchase.transaction_id,
    title: describe(purchase),
    detail: [
      `${purchase.remaining} of ${purchase.amount.replace("-", "")} ${entry.currency} not yet returned`,
      purchase.counterparty,
    ]
      .filter(Boolean)
      .join(" · "),
  })

  // A failed save keeps the draft and reloads what is saved, so it can be resubmitted.
  async function write(action: () => Promise<unknown>, saved: () => void) {
    setBusy(true)
    setError("")
    try {
      await action()
      saved()
      onChanged()
      setState(await ledgerRefunds(entry.id))
    } catch (reason: unknown) {
      setError(errorMessage(reason))
    } finally {
      setReload((n) => n + 1)
      setBusy(false)
    }
  }

  function add() {
    if (busy || !value || !selected) return
    void write(
      () =>
        addLedgerReturn(selected.transaction_id, {
          amount: value,
          return_transaction_id: entry.id,
          expected_revision: selected.returns_revision,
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
      title="Refund for a purchase"
      entry={entry}
      busy={busy}
      onClose={onClose}
      returnFocus={returnFocus}
    >
      {!state && !error && <p role="status">Loading refunds…</p>}
      {state && (
        <>
          <p role="status" className="text-sm font-medium">
            Used as refund {state.used_amount} {entry.currency} · counts as
            income {state.available_amount} {entry.currency}
          </p>
          <RecordedList
            label="Refunded purchases"
            noun="refund"
            busy={busy}
            items={state.refunds.map((item) => ({
              id: item.id,
              amount: `${item.amount} ${entry.currency}`,
              description: describe(item.purchase),
            }))}
            onRemove={(returnId) => {
              const link = state.refunds.find((item) => item.id === returnId)
              if (!link) return
              void write(
                () =>
                  removeLedgerReturn(
                    link.purchase.transaction_id,
                    link.id,
                    link.purchase.returns_revision
                  ),
                () => {}
              )
            }}
          />
        </>
      )}
      {state && available !== "0.00" && !entry.is_internal_transfer && (
        <form
          className="space-y-3 border-t pt-3"
          onSubmit={(event) => {
            event.preventDefault()
            add()
          }}
        >
          <MatchPicker
            label="Search purchases"
            empty="No purchase with an open amount matches."
            search={search}
            onSearch={(next) => {
              setSearch(next)
              setOffset(0)
            }}
            page={
              targets && { ...targets, entries: targets.entries.map(match) }
            }
            onOffset={setOffset}
            selected={selected && match(selected)}
            onSelect={(purchaseId) => {
              const purchase = targets?.entries.find(
                (item) => item.transaction_id === purchaseId
              )
              if (!purchase || !available) return
              setSelected(purchase)
              setAmount(
                cents(purchase.remaining) < cents(available)
                  ? purchase.remaining
                  : available
              )
            }}
            disabled={busy}
          />
          <div className="space-y-2">
            <Label htmlFor={`${id}-amount`}>
              Refunded amount ({entry.currency})
            </Label>
            <Input
              id={`${id}-amount`}
              inputMode="decimal"
              value={amount}
              disabled={busy}
              aria-invalid={amount !== "" && !value}
              onChange={(event) => setAmount(event.target.value)}
            />
          </div>
          <Button type="submit" disabled={busy || !value || !selected}>
            {busy ? "Saving…" : "Add refund"}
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
