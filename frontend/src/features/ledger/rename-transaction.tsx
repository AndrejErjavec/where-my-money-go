import { useEffect, useId, useState } from "react"
import { Dialog } from "@base-ui/react/dialog"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { errorMessage } from "@/lib/api"
import {
  ledgerHistory,
  renameLedgerTransaction,
  type LedgerTransaction,
} from "@/lib/ledger-api"

// Mounted by the shell, so filtering, pagination and panel refreshes cannot erase a draft.
export function RenameTransaction({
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
  const [open, setOpen] = useState(true)
  const [current, setCurrent] = useState(entry)
  const [name, setName] = useState(entry.display_name ?? entry.namen)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const dirty = name !== (entry.display_name ?? entry.namen)
  useEffect(() => {
    if (!dirty && !busy) return
    const handler = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener("beforeunload", handler)
    return () => window.removeEventListener("beforeunload", handler)
  }, [dirty, busy])

  async function save(value: string | null) {
    if (busy) return
    setBusy(true)
    setError("")
    try {
      await renameLedgerTransaction(entry.id, value, current.name_revision)
      onChanged()
      setOpen(false)
    } catch (reason: unknown) {
      setError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }
  async function reload() {
    setBusy(true)
    try {
      const page = await ledgerHistory({ transaction_id: [entry.id], limit: 1 })
      const latest = page.entries.find((item) => item.id === entry.id)
      if (!latest) throw new Error("Transaction not found.")
      setCurrent(latest)
      setError("")
      setNotice(
        "Current name reloaded. Your draft is retained; save to replace the current name."
      )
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
            Rename transaction
          </Dialog.Title>
          <Dialog.Description className="text-sm text-muted-foreground">
            Give this transaction a name you recognize. It applies only to this
            saved transaction.
          </Dialog.Description>
          <p className="text-sm break-words">
            Original bank description: {entry.namen}
          </p>
          <p className="text-sm break-words">
            Current name: {current.display_name ?? current.namen}
          </p>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              void save(name.trim())
            }}
          >
            <div className="space-y-2">
              <Label htmlFor={id}>Transaction name</Label>
              <Input
                id={id}
                value={name}
                maxLength={200}
                required
                disabled={busy}
                onChange={(event) => setName(event.target.value)}
              />
            </div>
            {error && (
              <div className="space-y-2">
                <p role="alert" className="text-sm text-destructive">
                  {error}
                </p>
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy}
                  onClick={() => void reload()}
                >
                  Reload current name
                </Button>
              </div>
            )}
            {notice && (
              <p role="status" className="text-sm">
                {notice}
              </p>
            )}
            <div className="flex flex-wrap justify-end gap-2">
              {current.display_name !== null && (
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy}
                  onClick={() => void save(null)}
                >
                  Restore original name
                </Button>
              )}
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => setOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={busy || !name.trim()}>
                {busy ? "Saving…" : "Save name"}
              </Button>
            </div>
          </form>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
