import type { KeyboardEvent, RefObject } from "react"
import { PlusIcon, WarningIcon, LockSimpleIcon } from "@phosphor-icons/react"
import { Button } from "@/components/ui/button"
import { ColorDot } from "@/components/ui/color-dot"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { SelectField } from "@/components/ui/select-field"
import {
  isBlankNew,
  isProtected,
  type CategoryRow,
  type RowSort,
  type RowStatus,
} from "./category-draft"

const statusLabel: Record<RowStatus, string> = {
  unchanged: "",
  new: "new",
  edited: "edited",
  deleted: "deleting",
}

// Compact, searchable list: many categories fit on screen at once.
export function CategoryList({
  rows,
  total,
  selectedKey,
  statusOf,
  errors,
  sharedColors,
  query,
  sort,
  busy,
  searchRef,
  onSelect,
  onQuery,
  onSort,
  onAdd,
}: {
  rows: readonly CategoryRow[]
  total: number
  selectedKey: string | null
  statusOf: (row: CategoryRow) => RowStatus
  errors: ReadonlyMap<string, string>
  sharedColors: ReadonlySet<string>
  query: string
  sort: RowSort
  busy: boolean
  searchRef: RefObject<HTMLInputElement | null>
  onSelect: (key: string) => void
  onQuery: (value: string) => void
  onSort: (value: RowSort) => void
  onAdd: () => void
}) {
  // Arrow keys move through the list; Enter/Space already select via the button.
  function move(event: KeyboardEvent<HTMLUListElement>) {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return
    const buttons = [
      ...event.currentTarget.querySelectorAll<HTMLButtonElement>("button"),
    ]
    const index = buttons.indexOf(document.activeElement as HTMLButtonElement)
    const next = buttons[index + (event.key === "ArrowDown" ? 1 : -1)]
    if (!next) return
    event.preventDefault()
    next.focus()
    next.click()
  }
  return (
    <div className="space-y-3">
      <div className="space-y-2">
        <Label htmlFor="category-search">Search categories</Label>
        <Input
          id="category-search"
          ref={searchRef}
          type="search"
          placeholder="Search…  (press / )"
          value={query}
          onChange={(event) => onQuery(event.target.value)}
        />
      </div>
      <div className="flex items-end gap-2">
        <div className="min-w-0 flex-1 space-y-2">
          <Label htmlFor="category-sort">Sort</Label>
          <SelectField
            id="category-sort"
            className="w-full"
            value={sort}
            onValueChange={(value) => {
              if (value === "name" || value === "count") onSort(value)
            }}
            options={[
              { value: "name", label: "A–Z" },
              { value: "count", label: "Most transactions" },
            ]}
          />
        </div>
        <Button variant="outline" disabled={busy} onClick={onAdd}>
          <PlusIcon aria-hidden="true" />
          Add category
        </Button>
      </div>
      <p className="text-xs text-muted-foreground" role="status">
        {rows.length === total
          ? `${total} categories`
          : `${rows.length} of ${total} categories`}
      </p>
      <ul
        aria-label="Categories"
        className="max-h-[calc(100dvh-22rem)] min-h-40 divide-y overflow-y-auto rounded-lg border bg-card"
        onKeyDown={move}
      >
        {rows.map((row) => {
          const status = statusOf(row)
          const error = errors.get(row.key)
          const name = row.name.trim() || "Untitled category"
          return (
            <li key={row.key}>
              <button
                type="button"
                aria-current={row.key === selectedKey ? "true" : undefined}
                className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-sm outline-none hover:bg-accent focus-visible:bg-accent focus-visible:ring-2 focus-visible:ring-ring/40 aria-[current=true]:bg-accent"
                onClick={() => onSelect(row.key)}
              >
                <ColorDot
                  color={row.color}
                  className={
                    sharedColors.has(row.key)
                      ? "ring-2 ring-muted-foreground/40 ring-offset-1"
                      : undefined
                  }
                />
                <span
                  className={`min-w-0 flex-1 truncate font-medium ${status === "deleted" ? "text-muted-foreground line-through" : ""}`}
                >
                  {name}
                </span>
                {isProtected(row) && (
                  <LockSimpleIcon
                    aria-label="Required category"
                    className="size-3.5 text-muted-foreground"
                  />
                )}
                {status !== "unchanged" && !isBlankNew(row) && (
                  <span className="state-chip">{statusLabel[status]}</span>
                )}
                {error && (
                  <WarningIcon
                    aria-label={`Problem: ${error}`}
                    className="size-4 text-destructive"
                  />
                )}
                <span className="w-8 text-right text-xs text-muted-foreground tabular-nums">
                  {row.transactionCount}
                </span>
              </button>
            </li>
          )
        })}
        {rows.length === 0 && (
          <li className="px-3 py-6 text-center text-sm text-muted-foreground">
            No category matches “{query}”.
          </li>
        )}
      </ul>
    </div>
  )
}
