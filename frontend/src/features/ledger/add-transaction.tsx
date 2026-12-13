import { useEffect, useId, useState } from "react"
import { Dialog } from "@base-ui/react/dialog"
import { PlusIcon } from "@phosphor-icons/react"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { SelectField } from "@/components/ui/select-field"
import { useCategoryColors } from "@/features/categories/category-colors"
import { errorMessage } from "@/lib/api"
import {
  addLedgerTransaction,
  ledgerContext,
  previewLedgerTransaction,
  type LedgerContext,
} from "@/lib/ledger-api"
import { emptyDraft, normalizeAmount, type ManualDraft } from "./manual-draft"

type Preview = Awaited<ReturnType<typeof previewLedgerTransaction>>

// Stays mounted in the shell, so closing the dialog or switching views keeps the draft.
export function AddTransaction({ onAdded }: { onAdded: () => void }) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<ManualDraft>(emptyDraft)
  const [context, setContext] = useState<LedgerContext>()
  const [preview, setPreview] = useState<{ key: string; value: Preview }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [reload, setReload] = useState(0)
  const { categories } = useCategoryColors()
  const accountId = draft.accountId || context?.default_account_id || ""
  const namen = draft.namen.trim()
  const counterparty = draft.counterparty.trim() || null
  const category = categories.find((item) => item.id === draft.categoryId)
  const amount = normalizeAmount(draft.amount)
  const previewKey = JSON.stringify([
    namen,
    draft.direction,
    counterparty,
    reload,
  ])
  const matches = preview?.key === previewKey ? preview.value : undefined
  const needsPreview = Boolean(open && category && namen)
  const ready =
    accountId &&
    draft.date &&
    amount &&
    namen &&
    (!draft.categoryId || (category && matches))
  const dirty = Boolean(draft.amount || draft.namen || draft.counterparty)

  useEffect(() => {
    if (!dirty && !busy) return
    const handler = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener("beforeunload", handler)
    return () => window.removeEventListener("beforeunload", handler)
  }, [dirty, busy])

  useEffect(() => {
    if (!open) return
    let current = true
    ledgerContext()
      .then((value) => {
        if (current) setContext(value)
      })
      .catch((reason: unknown) => {
        if (current) setError(errorMessage(reason))
      })
    return () => {
      current = false
    }
  }, [open, reload])

  useEffect(() => {
    if (!needsPreview) return
    let current = true
    const timer = setTimeout(() => {
      previewLedgerTransaction({
        namen,
        direction: draft.direction,
        counterparty,
      })
        .then((value) => {
          if (current) setPreview({ key: previewKey, value })
        })
        .catch((reason: unknown) => {
          if (current) setError(errorMessage(reason))
        })
    }, 300)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [needsPreview, namen, draft.direction, counterparty, previewKey])

  function change(update: Partial<ManualDraft>) {
    setDraft((previous) => ({ ...previous, ...update }))
    setError("")
  }
  function clear() {
    setDraft(emptyDraft())
    setError("")
  }
  async function save() {
    if (busy || !ready || !amount) return
    setBusy(true)
    setError("")
    try {
      await addLedgerTransaction({
        id: draft.id,
        account_id: accountId,
        date: draft.date,
        direction: draft.direction,
        amount,
        namen,
        counterparty,
        category_id: draft.categoryId || null,
        is_internal_transfer: draft.transfer,
        context_revision: draft.categoryId ? (matches?.revision ?? null) : null,
      })
      setDraft(emptyDraft())
      setNotice("Transaction added.")
      setOpen(false)
      onAdded()
    } catch (reason: unknown) {
      setError(errorMessage(reason))
      // Matching transactions may have changed; show their current effect.
      setReload((value) => value + 1)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(value) => {
        if (!busy) setOpen(value)
        if (value) setNotice("")
      }}
    >
      <span aria-live="polite" className="text-sm text-muted-foreground">
        {notice}
      </span>
      <Dialog.Trigger render={<Button />}>
        <PlusIcon aria-hidden="true" />
        Add transaction
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-black/30 backdrop-blur-sm" />
        <Dialog.Popup className="fixed top-1/2 left-1/2 z-50 max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-xl -translate-x-1/2 -translate-y-1/2 space-y-4 overflow-y-auto rounded-lg border bg-popover p-6 text-popover-foreground shadow-xl">
          <Dialog.Title className="text-lg font-semibold">
            Add transaction
          </Dialog.Title>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              void save()
            }}
          >
            <fieldset disabled={busy} className="grid gap-4 sm:grid-cols-2">
              <div className="min-w-0 space-y-2">
                <Label htmlFor={`${id}-account`}>Account</Label>
                <SelectField
                  id={`${id}-account`}
                  className="w-full"
                  disabled={busy || !context}
                  value={accountId}
                  options={(context?.accounts ?? []).map((account) => ({
                    value: account.id,
                    label: account.account_number ?? account.name,
                  }))}
                  onValueChange={(accountId) => change({ accountId })}
                />
              </div>
              <div className="min-w-0 space-y-2">
                <Label htmlFor={`${id}-date`}>Value date</Label>
                <Input
                  id={`${id}-date`}
                  type="date"
                  required
                  value={draft.date}
                  onChange={(event) => change({ date: event.target.value })}
                />
              </div>
              <div className="min-w-0 space-y-2">
                <Label htmlFor={`${id}-type`}>Type</Label>
                <SelectField
                  id={`${id}-type`}
                  className="w-full"
                  disabled={busy}
                  value={draft.direction}
                  options={[
                    { value: "expense", label: "Expense" },
                    { value: "income", label: "Income" },
                  ]}
                  onValueChange={(value) =>
                    change({
                      direction: value === "income" ? "income" : "expense",
                    })
                  }
                />
              </div>
              <div className="min-w-0 space-y-2">
                <Label htmlFor={`${id}-amount`}>Amount (EUR)</Label>
                <Input
                  id={`${id}-amount`}
                  inputMode="decimal"
                  required
                  aria-invalid={draft.amount !== "" && !amount}
                  aria-describedby={`${id}-amount-help`}
                  value={draft.amount}
                  onChange={(event) => change({ amount: event.target.value })}
                />
                <p
                  id={`${id}-amount-help`}
                  className="text-xs text-muted-foreground"
                >
                  Above zero, at most two decimals.
                </p>
              </div>
              <div className="min-w-0 space-y-2 sm:col-span-2">
                <Label htmlFor={`${id}-namen`}>Description</Label>
                <Input
                  id={`${id}-namen`}
                  required
                  maxLength={500}
                  value={draft.namen}
                  onChange={(event) => change({ namen: event.target.value })}
                />
              </div>
              <div className="min-w-0 space-y-2">
                <Label htmlFor={`${id}-counterparty`}>
                  Counterparty (optional)
                </Label>
                <Input
                  id={`${id}-counterparty`}
                  maxLength={200}
                  value={draft.counterparty}
                  onChange={(event) =>
                    change({ counterparty: event.target.value })
                  }
                />
              </div>
              <div className="min-w-0 space-y-2">
                <Label htmlFor={`${id}-category`}>Category (optional)</Label>
                <SelectField
                  id={`${id}-category`}
                  className="w-full"
                  disabled={busy}
                  value={category ? draft.categoryId : ""}
                  options={[
                    { value: "", label: "Use saved decisions" },
                    ...categories.map((item) => ({
                      value: item.id,
                      label: item.name,
                      color: item.color,
                    })),
                  ]}
                  onValueChange={(categoryId) => change({ categoryId })}
                />
              </div>
              <Label className="flex items-center gap-2 sm:col-span-2">
                <Checkbox
                  checked={draft.transfer}
                  disabled={busy}
                  onCheckedChange={(transfer) => change({ transfer })}
                />
                Between my own accounts (excluded from totals)
              </Label>
            </fieldset>
            {category && (
              <p role="status" className="text-sm text-muted-foreground">
                {!namen
                  ? "Enter a description to see what this category affects."
                  : !matches
                    ? "Checking matching transactions…"
                    : matches.count === 0
                      ? "This category will also apply to future transactions with the same description, type and counterparty."
                      : `This also sets the category of ${matches.count} saved transaction${matches.count === 1 ? "" : "s"} with the same description, type and counterparty (now ${matches.category ?? "mixed"}), and of future ones.`}
              </p>
            )}
            {error && (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            )}
            <div className="flex flex-wrap justify-end gap-2">
              <Button
                type="button"
                variant="ghost"
                disabled={busy}
                onClick={clear}
              >
                Clear
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => setOpen(false)}
              >
                Close
              </Button>
              <Button type="submit" disabled={busy || !ready}>
                {busy ? "Saving…" : "Save transaction"}
              </Button>
            </div>
          </form>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
