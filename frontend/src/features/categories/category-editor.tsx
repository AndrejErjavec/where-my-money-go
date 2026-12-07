import { useId } from "react"
import {
  ArrowCounterClockwiseIcon,
  ArrowLeftIcon,
  TrashIcon,
} from "@phosphor-icons/react"
import { Button } from "@/components/ui/button"
import { ColorDot } from "@/components/ui/color-dot"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { isProtected, type CategoryRow } from "./category-draft"

const swatches = [
  "#5b3df5",
  "#22a06b",
  "#ff6b4a",
  "#f5b32e",
  "#e64b9a",
  "#3b9eff",
  "#14b8a6",
  "#6b6584",
]

// Edits one category. Drafts for all categories live in the page, so switching
// between categories never loses typed text.
export function CategoryEditor({
  row,
  error,
  sharedColor,
  busy,
  onChange,
  onDelete,
  onKeep,
  onBack,
}: {
  row: CategoryRow
  error: string | undefined
  sharedColor: boolean
  busy: boolean
  onChange: (change: Partial<CategoryRow>) => void
  onDelete: () => void
  onKeep: () => void
  onBack: () => void
}) {
  const locked = isProtected(row)
  return (
    <section
      aria-label={`Edit ${row.name || "new category"}`}
      className="space-y-4 rounded-lg border bg-card p-4"
    >
      <Button variant="ghost" size="sm" className="md:hidden" onClick={onBack}>
        <ArrowLeftIcon aria-hidden="true" />
        All categories
      </Button>
      {row.deleted ? (
        <div className="space-y-3">
          <p className="text-sm">
            <span className="font-semibold line-through">{row.name}</span> will
            be deleted when you save. {row.transactionCount} transactions become
            Unknown and their saved decisions for it are cleared.
          </p>
          <Button variant="outline" size="sm" onClick={onKeep}>
            <ArrowCounterClockwiseIcon aria-hidden="true" />
            Keep {row.name}
          </Button>
        </div>
      ) : (
        <>
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <ColorDot color={row.color} className="size-3.5" />
            {row.name.trim() || "New category"}
          </h2>
          <div className="space-y-2">
            <Label htmlFor={`name-${row.key}`}>Name</Label>
            <Input
              id={`name-${row.key}`}
              value={row.name}
              disabled={busy || locked}
              aria-invalid={error ? true : undefined}
              onChange={(event) => onChange({ name: event.target.value })}
            />
          </div>
          <ColorPicker
            row={row}
            disabled={busy}
            onChange={(color) => onChange({ color })}
          />
          {sharedColor && (
            <p className="text-xs text-muted-foreground" role="status">
              Another category uses this color. That works, but they will look
              alike in charts.
            </p>
          )}
          <div className="space-y-2">
            <Label htmlFor={`desc-${row.key}`}>Description</Label>
            <Textarea
              id={`desc-${row.key}`}
              value={row.description}
              disabled={busy || locked}
              rows={3}
              onChange={(event) =>
                onChange({ description: event.target.value })
              }
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor={`examples-${row.key}`}>
              Examples (comma separated)
            </Label>
            <Input
              id={`examples-${row.key}`}
              value={row.examples}
              disabled={busy || locked}
              onChange={(event) => onChange({ examples: event.target.value })}
            />
          </div>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">
              {row.id === null
                ? "New category"
                : `${row.transactionCount} transactions`}
              {locked && " · Required; cannot be renamed or deleted"}
            </p>
            {!locked && (
              <Button
                variant="outline"
                size="sm"
                disabled={busy}
                onClick={onDelete}
              >
                <TrashIcon aria-hidden="true" />
                Delete {row.name || "category"}
              </Button>
            )}
          </div>
        </>
      )}
    </section>
  )
}

function ColorPicker({
  row,
  disabled,
  onChange,
}: {
  row: CategoryRow
  disabled: boolean
  onChange: (color: string) => void
}) {
  const id = useId()
  return (
    <fieldset className="space-y-2" disabled={disabled}>
      <legend className="text-sm font-medium">Color</legend>
      <div className="flex flex-wrap items-center gap-1.5">
        {swatches.map((color) => (
          <button
            key={color}
            type="button"
            aria-label={`Use ${color} for ${row.name || "new category"}`}
            aria-pressed={row.color === color}
            className="grid size-7 place-items-center rounded-full border focus-visible:ring-3 focus-visible:ring-ring/30 aria-pressed:ring-2 aria-pressed:ring-foreground"
            onClick={() => onChange(color)}
          >
            <ColorDot color={color} />
          </button>
        ))}
        <Label htmlFor={id} className="sr-only">
          Custom color for {row.name || "new category"}
        </Label>
        <input
          id={id}
          type="color"
          value={row.color ?? "#6b6584"}
          className="size-7 cursor-pointer rounded border bg-transparent p-0"
          onChange={(event) => onChange(event.target.value.toLowerCase())}
        />
        {row.color === null && (
          <span className="text-xs text-muted-foreground">
            Auto-assigned on save
          </span>
        )}
      </div>
    </fieldset>
  )
}
