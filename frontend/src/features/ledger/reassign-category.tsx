import { useEffect, useId, useState } from "react"
import { Dialog } from "@base-ui/react/dialog"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { SelectField } from "@/components/ui/select-field"
import { errorMessage } from "@/lib/api"
import { useCategoryColors } from "@/features/categories/category-colors"
import {
  ledgerCategoryContext,
  saveLedgerReview,
  setLedgerTransfer,
  undoLedgerReview,
  undoLedgerTransfer,
  type LedgerCategoryContext,
  type LedgerTransaction,
} from "@/lib/ledger-api"

export function ReassignCategory({
  entry,
  returnFocus,
  onChanged,
  onClose,
}: {
  entry: LedgerTransaction
  returnFocus: HTMLButtonElement | null
  onChanged: () => void
  onClose: () => void
}) {
  const id = useId()
  const { colorOf } = useCategoryColors()
  const [open, setOpen] = useState(true)
  const [context, setContext] = useState<LedgerCategoryContext>()
  const [category, setCategory] = useState("")
  const [reload, setReload] = useState(0)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [saved, setSaved] = useState(false)
  const [batch, setBatch] = useState<string>()
  const [status, setStatus] = useState("")
  const [transfer, setTransfer] = useState(entry.is_internal_transfer)
  const [transferRevision, setTransferRevision] = useState(
    entry.transfer_revision
  )
  const [transferBatch, setTransferBatch] = useState<string>()
  const [transferBusy, setTransferBusy] = useState(false)
  const [transferError, setTransferError] = useState("")
  const [transferStatus, setTransferStatus] = useState("")
  const dirty = category !== (context?.group.category ?? "")
  useEffect(() => {
    let active = true
    ledgerCategoryContext(entry.id)
      .then((value) => {
        if (!active) return
        setContext(value)
        setCategory((draft) => draft || value.group.category || "")
        setLoading(false)
      })
      .catch((reason: unknown) => {
        if (!active) return
        setError(errorMessage(reason))
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [entry.id, reload])
  useEffect(() => {
    if (saved || (!dirty && !busy)) return
    const handler = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener("beforeunload", handler)
    return () => window.removeEventListener("beforeunload", handler)
  }, [dirty, saved, busy])

  async function save() {
    if (!context || !category || busy || loading) return
    setBusy(true)
    setError("")
    try {
      const result = await saveLedgerReview(context.taxonomy_version, [
        {
          id: context.group.id,
          revision: context.group.revision,
          category,
        },
      ])
      setBatch(result.batch_id)
      setSaved(true)
      setStatus(
        `Category saved for ${context.group.count} matching transactions.`
      )
      onChanged()
    } catch (reason: unknown) {
      setError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }
  async function undo() {
    if (!batch || busy) return
    setBusy(true)
    setError("")
    try {
      await undoLedgerReview(batch)
      setBatch(undefined)
      setStatus("Previous category decisions restored.")
      onChanged()
    } catch (reason: unknown) {
      setError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }
  async function changeTransfer(
    action: () => ReturnType<typeof setLedgerTransfer>,
    message: string,
    keepBatch: boolean
  ) {
    if (transferBusy) return
    setTransferBusy(true)
    setTransferError("")
    try {
      const result = await action()
      setTransfer(result.is_internal_transfer)
      setTransferRevision(result.transfer_revision)
      setTransferBatch(keepBatch ? (result.batch_id ?? undefined) : undefined)
      setTransferStatus(message)
      onChanged()
    } catch (reason: unknown) {
      setTransferError(errorMessage(reason))
    } finally {
      setTransferBusy(false)
    }
  }
  function toggleTransfer() {
    const next = !transfer
    void changeTransfer(
      () => setLedgerTransfer(entry.id, next, transferRevision),
      next ? "Marked as internal transfer." : "Internal transfer mark removed.",
      true
    )
  }
  function undoTransfer() {
    if (!transferBatch) return
    const batchId = transferBatch
    void changeTransfer(
      () => undoLedgerTransfer(batchId),
      "Previous transfer state restored.",
      false
    )
  }
  function refreshContext() {
    setLoading(true)
    setError("")
    setReload((value) => value + 1)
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
          finalFocus={() => (returnFocus?.isConnected ? returnFocus : false)}
          className="fixed top-1/2 left-1/2 z-50 max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 space-y-4 overflow-y-auto rounded-lg border bg-popover p-6 text-popover-foreground shadow-xl"
        >
          <Dialog.Title className="text-lg font-semibold">
            Reassign category
          </Dialog.Title>
          <p className="text-sm break-words">
            {entry.display_name ?? entry.namen}
          </p>
          {loading && (
            <p role="status">Loading category and affected transactions…</p>
          )}
          {context && !saved && (
            <form
              className="space-y-4"
              onSubmit={(event) => {
                event.preventDefault()
                void save()
              }}
            >
              <div className="space-y-2">
                <Label htmlFor={id}>Category</Label>
                <SelectField
                  id={id}
                  className="w-full"
                  value={category}
                  disabled={busy || loading}
                  onValueChange={(value) => setCategory(value)}
                  options={[
                    { value: "", label: "Choose category…" },
                    ...context.categories.map((name) => ({
                      value: name,
                      label: name,
                      color: colorOf(name),
                    })),
                  ]}
                />
              </div>
              <div className="flex flex-wrap justify-end gap-2">
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy}
                  onClick={() => setOpen(false)}
                >
                  Cancel
                </Button>
                <Button
                  type="submit"
                  disabled={
                    busy || loading || !context.categories.includes(category)
                  }
                >
                  {busy ? "Saving…" : "Save category"}
                </Button>
              </div>
            </form>
          )}
          <section
            aria-labelledby={`${id}-transfer`}
            className="space-y-2 border-t pt-4"
          >
            <h3 id={`${id}-transfer`} className="text-sm font-medium">
              Internal transfer
            </h3>
            <p className="text-sm">
              Currently: {transfer ? "Internal transfer" : "Not a transfer"}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={transferBusy}
                onClick={toggleTransfer}
              >
                {transfer
                  ? "Unmark internal transfer"
                  : "Mark as internal transfer"}
              </Button>
              {transferBatch && (
                <Button
                  type="button"
                  variant="outline"
                  disabled={transferBusy}
                  onClick={undoTransfer}
                >
                  Undo transfer change
                </Button>
              )}
            </div>
            {transferStatus && (
              <p role="status" className="text-sm">
                {transferStatus}
              </p>
            )}
            {transferError && (
              <p role="alert" className="text-sm text-destructive">
                {transferError}
              </p>
            )}
          </section>
          {error && (
            <div className="space-y-2">
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
              {!saved && (
                <Button
                  variant="outline"
                  disabled={busy || loading}
                  onClick={refreshContext}
                >
                  Reload category and scope
                </Button>
              )}
            </div>
          )}
          {saved && (
            <div className="space-y-4">
              <p role="status" className="text-sm">
                {status}
              </p>
              <div className="flex flex-wrap justify-end gap-2">
                {batch && (
                  <Button
                    variant="outline"
                    disabled={busy}
                    onClick={() => void undo()}
                  >
                    Undo category change
                  </Button>
                )}
                <Button disabled={busy} onClick={() => setOpen(false)}>
                  Done
                </Button>
              </div>
            </div>
          )}
          {!context && !loading && (
            <Button variant="outline" onClick={() => setOpen(false)}>
              Cancel
            </Button>
          )}
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
