import { useEffect, useId, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { errorMessage } from "@/lib/api"
import {
  ledgerTaxonomy,
  saveLedgerTaxonomy,
  type LedgerTaxonomy,
  type LedgerTaxonomyEdit,
} from "@/lib/ledger-api"
import {
  baseByKey,
  changeCount,
  deletions,
  filterRows,
  newRow,
  rowStatus,
  rowsFromTaxonomy,
  sharedColorKeys,
  sortRows,
  toPayload,
  validateRows,
  type CategoryRow,
  type RowSort,
} from "./category-draft"
import { CategoryEditor } from "./category-editor"
import { CategoryList } from "./category-list"
import { useCategoryColors } from "./category-colors"
import { RetagOffer } from "./retag-offer"

export function CategoriesPage({
  active,
  onChanged,
}: {
  active: boolean
  onChanged: () => void
}) {
  const { reload } = useCategoryColors()
  const [taxonomy, setTaxonomy] = useState<LedgerTaxonomy>()
  const [base, setBase] = useState<CategoryRow[]>([])
  const [rows, setRows] = useState<CategoryRow[]>([])
  const [loadError, setLoadError] = useState("")
  const [saveError, setSaveError] = useState("")
  const [stale, setStale] = useState(false)
  const [busy, setBusy] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [result, setResult] = useState<LedgerTaxonomyEdit>()
  const [selected, setSelected] = useState<string | null>(null)
  // Below the md breakpoint only one pane shows; this picks the editor.
  const [editing, setEditing] = useState(false)
  const [query, setQuery] = useState("")
  const [sort, setSort] = useState<RowSort>("name")
  const confirmId = useId()
  const searchRef = useRef<HTMLInputElement>(null)

  // Load on first visit; edits live in this component, so it stays mounted.
  const [started, setStarted] = useState(false)
  const [tick, setTick] = useState(0)
  if (active && !started) setStarted(true)
  const load = () => {
    setLoadError("")
    setTick((value) => value + 1)
  }
  useEffect(() => {
    if (!started) return
    let current = true
    ledgerTaxonomy()
      .then((value) => {
        if (!current) return
        const next = rowsFromTaxonomy(value)
        setTaxonomy(value)
        setBase(next)
        setRows(next)
        setSelected((key) => key ?? sortRows(next, "name")[0]?.key ?? null)
        setStale(false)
        setSaveError("")
      })
      .catch((reason: unknown) => {
        if (current) setLoadError(errorMessage(reason))
      })
    return () => {
      current = false
    }
  }, [started, tick])

  const lookup = baseByKey(base)
  const statusOf = (row: CategoryRow) => rowStatus(row, lookup)
  const errors = validateRows(rows)
  const changes = changeCount(rows, base)
  const dirty = changes > 0
  const removed = deletions(rows)
  const affected = removed.reduce((sum, row) => sum + row.transactionCount, 0)
  const shared = sharedColorKeys(rows)
  const shown = sortRows(filterRows(rows, query), sort)
  const current = rows.find((row) => row.key === selected) ?? null
  useEffect(() => {
    if (!dirty) return
    const handler = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener("beforeunload", handler)
    return () => window.removeEventListener("beforeunload", handler)
  }, [dirty])
  // "/" jumps to search, as long as the user is not already typing.
  useEffect(() => {
    if (!active) return
    const handler = (event: KeyboardEvent) => {
      const target = event.target
      const typing =
        target instanceof HTMLElement &&
        (target.isContentEditable ||
          ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))
      if (event.key === "/" && !typing) {
        event.preventDefault()
        searchRef.current?.focus()
      }
    }
    window.addEventListener("keydown", handler)
    return () => window.removeEventListener("keydown", handler)
  }, [active])

  function update(key: string, change: Partial<CategoryRow>) {
    setRows((value) =>
      value.map((row) => (row.key === key ? { ...row, ...change } : row))
    )
  }
  function choose(key: string) {
    setSelected(key)
    setEditing(true)
  }
  function add() {
    const row = newRow()
    setRows((value) => [...value, row])
    setQuery("")
    choose(row.key)
  }
  function remove(row: CategoryRow) {
    setConfirmDelete(false)
    if (row.id !== null) return update(row.key, { deleted: true })
    // A never-saved row simply disappears; select a neighbor.
    const order = shown.map((item) => item.key)
    const neighbor =
      order[order.indexOf(row.key) + 1] ?? order[order.indexOf(row.key) - 1]
    setRows((value) => value.filter((item) => item.key !== row.key))
    setSelected(neighbor ?? null)
    setEditing(false)
  }

  async function save() {
    if (!taxonomy || busy || errors.size) return
    setBusy(true)
    setSaveError("")
    try {
      const payload = toPayload(rows)
      const saved = await saveLedgerTaxonomy(taxonomy.revision, payload)
      // New rows get server IDs; keep the same category selected by name.
      const name = current?.name.trim().toLowerCase()
      const next = rowsFromTaxonomy(saved.taxonomy)
      setTaxonomy(saved.taxonomy)
      setBase(next)
      setRows(next)
      setSelected(
        next.find((row) => row.name.toLowerCase() === name)?.key ??
          sortRows(next, "name")[0]?.key ??
          null
      )
      setConfirmDelete(false)
      setResult(saved)
      reload()
      onChanged()
    } catch (reason: unknown) {
      // Drafts stay exactly as typed; the server decides what was saved.
      setSaveError(errorMessage(reason))
      if (/changed|refresh/i.test(errorMessage(reason))) setStale(true)
    } finally {
      setBusy(false)
    }
  }

  if (loadError)
    return (
      <div className="space-y-3">
        <p role="alert" className="text-sm text-destructive">
          {loadError}
        </p>
        <Button variant="outline" onClick={load}>
          Try again
        </Button>
      </div>
    )
  if (!taxonomy) return <p role="status">Loading categories…</p>

  return (
    <div className="space-y-4">
      {result && (
        <RetagOffer
          result={result}
          version={taxonomy.version_id}
          onDone={() => {
            setResult(undefined)
            onChanged()
          }}
        />
      )}
      <div className="grid gap-4 md:grid-cols-[minmax(16rem,22rem)_minmax(0,1fr)]">
        <div className={editing ? "hidden md:block" : undefined}>
          <CategoryList
            rows={shown}
            total={rows.length}
            selectedKey={selected}
            statusOf={statusOf}
            errors={errors}
            sharedColors={shared}
            query={query}
            sort={sort}
            busy={busy}
            searchRef={searchRef}
            onSelect={choose}
            onQuery={setQuery}
            onSort={setSort}
            onAdd={add}
          />
        </div>
        <div className={editing ? undefined : "hidden md:block"}>
          {current ? (
            <CategoryEditor
              key={current.key}
              row={current}
              error={errors.get(current.key)}
              sharedColor={shared.has(current.key)}
              busy={busy}
              onChange={(change) => update(current.key, change)}
              onDelete={() => remove(current)}
              onKeep={() => update(current.key, { deleted: false })}
              onBack={() => setEditing(false)}
            />
          ) : (
            <p className="rounded-lg border bg-card p-6 text-sm text-muted-foreground">
              Choose a category to edit it, or add a new one.
            </p>
          )}
        </div>
      </div>
      <div
        role="region"
        aria-label="Save changes"
        className="sticky bottom-0 z-10 space-y-2 rounded-lg border bg-card p-3 shadow-lg"
      >
        {removed.length > 0 && (
          <div className="flex items-start gap-2 text-sm">
            <input
              id={confirmId}
              type="checkbox"
              className="mt-1"
              checked={confirmDelete}
              onChange={(event) => setConfirmDelete(event.target.checked)}
            />
            <Label htmlFor={confirmId} className="font-normal">
              Delete {removed.map((row) => row.name).join(", ")}: {affected}{" "}
              transactions become Unknown and their saved decisions for{" "}
              {removed.length === 1
                ? "this category are"
                : "these categories are"}{" "}
              cleared. You can re-tag them afterwards.
            </Label>
          </div>
        )}
        {saveError && (
          <div className="space-y-2">
            <p role="alert" className="text-sm text-destructive">
              {saveError}
            </p>
            {stale && (
              <Button variant="outline" size="sm" onClick={load}>
                Reload latest categories (discards your edits)
              </Button>
            )}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <p className="mr-auto text-sm" role="status">
            {changes === 0
              ? "No unsaved changes"
              : `${changes} unsaved ${changes === 1 ? "change" : "changes"}`}
            {errors.size > 0 &&
              ` · fix ${errors.size} ${errors.size === 1 ? "problem" : "problems"} to save`}
          </p>
          <Button
            variant="outline"
            disabled={!dirty || busy}
            onClick={() => {
              setRows(base)
              setSaveError("")
              setConfirmDelete(false)
            }}
          >
            Discard changes
          </Button>
          <Button
            disabled={
              !dirty ||
              busy ||
              errors.size > 0 ||
              (removed.length > 0 && !confirmDelete)
            }
            onClick={() => void save()}
          >
            {busy ? "Saving…" : "Save categories"}
          </Button>
        </div>
      </div>
    </div>
  )
}
