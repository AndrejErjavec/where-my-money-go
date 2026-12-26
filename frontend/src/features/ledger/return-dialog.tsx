import { useId, useState, type ReactNode } from "react"
import { Dialog } from "@base-ui/react/dialog"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { formatDate } from "@/lib/format-date"
import type { LedgerTransaction } from "@/lib/ledger-api"

export const cents = (amount: string) => BigInt(amount.replace(".", ""))

export const describe = (item: {
  namen: string
  display_name: string | null
  transaction_date: string | null
}) =>
  `${item.display_name ?? item.namen} · ${
    item.transaction_date
      ? formatDate(item.transaction_date)
      : "Date unavailable"
  }`

export function ReturnDialog({
  title,
  entry,
  busy,
  onClose,
  returnFocus,
  children,
}: {
  title: string
  entry: LedgerTransaction
  busy: boolean
  onClose: () => void
  returnFocus?: HTMLButtonElement | null
  children: ReactNode
}) {
  const [open, setOpen] = useState(true)
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        if (!busy) setOpen(next)
      }}
      onOpenChangeComplete={(next) => {
        if (!next) onClose()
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
          className="fixed top-1/2 left-1/2 z-50 max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 space-y-4 overflow-y-auto rounded-lg border bg-popover p-6 text-popover-foreground shadow-xl"
        >
          <Dialog.Title className="text-lg font-semibold">{title}</Dialog.Title>
          <p className="text-sm break-words">
            {entry.display_name ?? entry.namen} ·{" "}
            {entry.transaction_date && formatDate(entry.transaction_date)} ·{" "}
            {entry.amount} {entry.currency}
          </p>
          {children}
          <div className="flex justify-end">
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => setOpen(false)}
            >
              Close
            </Button>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

export function RecordedList({
  label,
  noun,
  items,
  busy,
  onRemove,
}: {
  label: string
  noun: string
  items: { id: string; amount: string; description: string }[]
  busy: boolean
  onRemove: (id: string) => void
}) {
  if (!items.length) return null
  return (
    <ul aria-label={label} className="space-y-2">
      {items.map((item) => (
        <li
          key={item.id}
          className="flex items-center justify-between gap-3 border-t pt-2 text-sm"
        >
          <span className="min-w-0 break-words">
            <span className="font-medium tabular-nums">{item.amount}</span>
            <span className="block text-xs text-muted-foreground">
              {item.description}
            </span>
          </span>
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            aria-label={`Remove ${noun} of ${item.amount}`}
            onClick={() => onRemove(item.id)}
          >
            Remove
          </Button>
        </li>
      ))}
    </ul>
  )
}

export interface Match {
  id: string
  title: string
  detail: string
}

export function MatchPicker({
  label,
  empty,
  search,
  onSearch,
  page,
  onOffset,
  selected,
  onSelect,
  disabled,
}: {
  label: string
  empty: string
  search: string
  onSearch: (search: string) => void
  page?: { entries: Match[]; total: number; limit: number; offset: number }
  onOffset: (offset: number) => void
  selected: Match | null
  onSelect: (id: string) => void
  disabled: boolean
}) {
  const id = useId()
  return (
    <div className="space-y-2">
      <Label htmlFor={`${id}-search`}>{label}</Label>
      <Input
        id={`${id}-search`}
        value={search}
        maxLength={200}
        disabled={disabled}
        onChange={(event) => onSearch(event.target.value)}
      />
      {page?.total === 0 && (
        <p className="text-sm text-muted-foreground">{empty}</p>
      )}
      {page?.entries.map((match) => (
        <label key={match.id} className="flex items-start gap-2 text-sm">
          <input
            type="radio"
            name={`${id}-match`}
            className="mt-1"
            checked={selected?.id === match.id}
            disabled={disabled}
            onChange={() => onSelect(match.id)}
          />
          <span className="min-w-0 break-words">
            {match.title}
            <span className="block text-xs text-muted-foreground tabular-nums">
              {match.detail}
            </span>
          </span>
        </label>
      ))}
      {selected && <p className="text-xs">Selected: {selected.title}</p>}
      {page && page.total > page.limit && (
        <div className="flex gap-2">
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={disabled || page.offset === 0}
            onClick={() => onOffset(Math.max(0, page.offset - page.limit))}
          >
            Previous matches
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={disabled || page.offset + page.limit >= page.total}
            onClick={() => onOffset(page.offset + page.limit)}
          >
            Next matches
          </Button>
        </div>
      )}
    </div>
  )
}
