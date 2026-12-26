import { useEffect, useId, useState } from "react"
import { Dialog } from "@base-ui/react/dialog"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { SelectField } from "@/components/ui/select-field"
import { errorMessage } from "@/lib/api"
import { formatDate } from "@/lib/format-date"
import { useCategoryColors } from "@/features/categories/category-colors"
import {
  editLedgerTransaction,
  ledgerCategoryContext,
  ledgerHistory,
  type LedgerCategoryContext,
  type LedgerTransaction,
} from "@/lib/ledger-api"

// Mounted by the shell, so filtering, pagination and panel refreshes cannot erase a draft.
export function EditTransaction({
  entry,
  onClose,
  onChanged,
  onOpen,
  returnFocus,
}: {
  entry: LedgerTransaction
  onClose: () => void
  onChanged: () => void
  onOpen: (kind: "returns" | "delete", entry: LedgerTransaction) => void
  returnFocus?: HTMLButtonElement | null
}) {
  const id = useId()
  const { colorOf } = useCategoryColors()
  const [open, setOpen] = useState(true)
  const [current, setCurrent] = useState(entry)
  const [context, setContext] = useState<LedgerCategoryContext>()
  // null means untouched, so a reload shows the latest saved value.
  const [nameDraft, setNameDraft] = useState<string | null>(null)
  const [categoryDraft, setCategoryDraft] = useState<string | null>(null)
  const [transferDraft, setTransferDraft] = useState<boolean | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")

  const savedName = current.display_name ?? current.namen
  const savedCategory = context?.group.category ?? ""
  const name = nameDraft ?? savedName
  const category = categoryDraft ?? savedCategory
  const transfer = transferDraft ?? current.is_internal_transfer
  // Bank descriptions can carry padding, so an untouched name never counts.
  const nameChanged = nameDraft !== null && name.trim() !== savedName.trim()
  const categoryChanged = Boolean(context) && category !== savedCategory
  const transferChanged = transfer !== current.is_internal_transfer
  const dirty = nameChanged || categoryChanged || transferChanged
  const valid =
    Boolean(name.trim()) &&
    (!categoryChanged || Boolean(context?.categories.includes(category)))

  useEffect(() => {
    let active = true
    ledgerCategoryContext(entry.id)
      .then((value) => {
        if (active) setContext(value)
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason))
      })
    return () => {
      active = false
    }
  }, [entry.id])

  useEffect(() => {
    if (!dirty && !busy) return
    const handler = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener("beforeunload", handler)
    return () => window.removeEventListener("beforeunload", handler)
  }, [dirty, busy])

  async function save() {
    if (busy || !dirty || !valid) return
    setBusy(true)
    setError("")
    setNotice("")
    try {
      await editLedgerTransaction(entry.id, {
        name: nameChanged
          ? {
              display_name:
                name.trim() === current.namen.trim() ? null : name.trim(),
              expected_revision: current.name_revision,
            }
          : null,
        category:
          categoryChanged && context
            ? {
                category,
                group_revision: context.group.revision,
                taxonomy_version: context.taxonomy_version,
              }
            : null,
        transfer: transferChanged
          ? {
              is_internal_transfer: transfer,
              expected_revision: current.transfer_revision,
            }
          : null,
      })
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
      const [page, latestContext] = await Promise.all([
        ledgerHistory({ transaction_id: [entry.id], limit: 1 }),
        ledgerCategoryContext(entry.id),
      ])
      const latest = page.entries.find((item) => item.id === entry.id)
      if (!latest) throw new Error("Transaction not found.")
      setCurrent(latest)
      setContext(latestContext)
      setError("")
      setNotice(
        "Saved values reloaded. Your changes are kept; save to apply them."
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
            Edit transaction
          </Dialog.Title>
          <p className="text-sm break-words">
            {current.namen} ·{" "}
            {current.transaction_date && formatDate(current.transaction_date)} ·{" "}
            {current.amount} {current.currency}
          </p>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              void save()
            }}
          >
            <div className="space-y-2">
              <Label htmlFor={`${id}-name`}>Transaction name</Label>
              <Input
                id={`${id}-name`}
                value={name}
                maxLength={200}
                required
                disabled={busy}
                onChange={(event) =>
                  setNameDraft(
                    event.target.value === savedName ? null : event.target.value
                  )
                }
              />
              {name !== current.namen && current.display_name !== null && (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => setNameDraft(current.namen)}
                >
                  Restore original name
                </Button>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor={`${id}-category`}>Category</Label>
              <SelectField
                id={`${id}-category`}
                className="w-full"
                value={category}
                disabled={busy || !context}
                onValueChange={(value) =>
                  setCategoryDraft(value === savedCategory ? null : value)
                }
                options={[
                  {
                    value: "",
                    label: context ? "Choose category…" : "Loading…",
                  },
                  ...(context?.categories.map((item) => ({
                    value: item,
                    label: item,
                    color: colorOf(item),
                  })) ?? []),
                ]}
              />
              {context && (
                <p className="text-xs text-muted-foreground">
                  {context.group.count === 1
                    ? "Applies to this transaction and future matching ones."
                    : `Applies to all ${context.group.count} matching transactions and future ones.`}
                </p>
              )}
            </div>
            <Label className="flex items-center gap-2">
              <Checkbox
                checked={transfer}
                disabled={busy}
                onCheckedChange={(value) =>
                  setTransferDraft(
                    value === current.is_internal_transfer ? null : value
                  )
                }
              />
              Internal transfer (excluded from totals)
            </Label>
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
                  Reload saved values
                </Button>
              </div>
            )}
            {notice && (
              <p role="status" className="text-sm">
                {notice}
              </p>
            )}
            <div className="flex flex-wrap justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => setOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={busy || !dirty || !valid}>
                {busy ? "Saving…" : "Save changes"}
              </Button>
            </div>
          </form>
          <div className="space-y-2 border-t pt-4">
            <div className="flex flex-wrap gap-2">
              {(!current.is_internal_transfer ||
                current.returned_amount !== "0.00") && (
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy || dirty}
                  onClick={() => onOpen("returns", current)}
                >
                  {current.direction === "expense" ? "Returns" : "Refund for…"}
                </Button>
              )}
              <Button
                type="button"
                variant="destructive"
                disabled={busy || dirty}
                onClick={() => onOpen("delete", current)}
              >
                Delete
              </Button>
            </div>
            {dirty && (
              <p className="text-xs text-muted-foreground">
                Save or cancel your changes to use these actions.
              </p>
            )}
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
