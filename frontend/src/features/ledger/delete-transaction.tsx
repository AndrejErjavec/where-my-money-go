import { useState } from "react"
import { Dialog } from "@base-ui/react/dialog"
import { Button } from "@/components/ui/button"
import { errorMessage } from "@/lib/api"
import { formatDate } from "@/lib/format-date"
import {
  deleteLedgerTransaction,
  type LedgerTransaction,
} from "@/lib/ledger-api"

export function DeleteTransaction({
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
  const [open, setOpen] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function remove() {
    if (busy) return
    setBusy(true)
    setError("")
    try {
      await deleteLedgerTransaction(entry.id)
      onChanged()
      setOpen(false)
    } catch (reason: unknown) {
      setError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(value) => {
        if (!busy) setOpen(value)
      }}
      onOpenChangeComplete={(value) => {
        if (!value) onClose()
      }}
    >
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-black/30 backdrop-blur-sm" />
        <Dialog.Popup
          finalFocus={
            returnFocus
              ? () => (returnFocus.isConnected ? returnFocus : false)
              : true
          }
          className="fixed top-1/2 left-1/2 z-50 max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 space-y-4 overflow-y-auto rounded-lg border bg-popover p-6 text-popover-foreground shadow-xl"
        >
          <Dialog.Title className="text-lg font-semibold">
            Delete transaction
          </Dialog.Title>
          <p className="text-sm break-words">
            {entry.display_name ?? entry.namen} ·{" "}
            {entry.transaction_date && formatDate(entry.transaction_date)} ·{" "}
            {entry.amount} {entry.currency}
          </p>
          <p className="text-sm text-muted-foreground">
            This permanently deletes the transaction and its review history. A
            category you chose stays saved for matching transactions.
            {entry.returned_amount !== "0.00" &&
              (entry.direction === "expense"
                ? " Its recorded returns are removed, so linked incoming money counts as income again."
                : " The purchases it was a return for will count in full again.")}
            {entry.source === "imported" &&
              " Importing an overlapping CSV will not add it back."}{" "}
            This cannot be undone.
          </p>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => setOpen(false)}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              disabled={busy}
              onClick={() => void remove()}
            >
              {busy ? "Deleting…" : "Delete transaction"}
            </Button>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
