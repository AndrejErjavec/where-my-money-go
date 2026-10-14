import { useCallback, useEffect, useRef, useState } from "react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import {
  api,
  errorMessage,
  post,
  type Draft,
  type Group,
  type ReviewState,
} from "@/lib/api"
import { canonicalCategory, validateDrafts } from "@/lib/tag-validation"

const pageSize = 50
export function ReviewPanel({ refreshToken }: { refreshToken: number }) {
  const [state, setState] = useState<ReviewState>()
  const [importId, setImportId] = useState<string | null>(null)
  const [view, setView] = useState("review")
  const [search, setSearch] = useState("")
  const [type, setType] = useState("")
  const [tag, setTag] = useState("")
  const [page, setPage] = useState(0)
  const [drafts, setDrafts] = useState<Map<string, Draft>>(new Map())
  const [selection, setSelection] = useState<Set<string>>(new Set())
  const [skipped, setSkipped] = useState<Set<string>>(new Set())
  const [bulkTag, setBulkTag] = useState("")
  const [lastBatch, setLastBatch] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [status, setStatus] = useState("")
  const [reload, setReload] = useState(0)
  const [focusId, setFocusId] = useState<string | null>(null)
  const requestNumber = useRef(0)
  const categories = state?.categories ?? []
  const entries = state?.entries ?? []

  useEffect(() => {
    const request = ++requestNumber.current
    let active = true
    api<ReviewState>(
      `/api/review/groups${importId ? `?import_id=${encodeURIComponent(importId)}` : ""}`
    )
      .then((result) => {
        if (!active || request !== requestNumber.current) return
        if (importId === null && result.imports.length) {
          setImportId(result.imports[0].id)
          return
        }
        setState(result)
        setLoading(false)
      })
      .catch((error) => {
        if (active) {
          setStatus(errorMessage(error))
          setLoading(false)
        }
      })
    return () => {
      active = false
    }
  }, [importId, refreshToken, reload])

  useEffect(() => {
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ""
    }
    if (drafts.size) window.addEventListener("beforeunload", handler)
    return () => window.removeEventListener("beforeunload", handler)
  }, [drafts.size])

  useEffect(() => {
    if (!focusId || loading) return
    const field = document.getElementById(`tag-${focusId}`)
    if (field) {
      field.focus()
      field.scrollIntoView({ block: "center" })
    }
  }, [focusId, loading, state, page])

  const effective = (entry: Group) =>
    drafts.get(entry.id)?.category ?? entry.category
  const visible = entries.filter(
    (entry) =>
      (view === "all" ||
        (view === "inconsistent" ? entry.inconsistent : entry.needs_review)) &&
      (!skipped.has(entry.id) || view === "all") &&
      (!type || entry.type === type) &&
      (!tag || effective(entry) === tag) &&
      (!search.trim() ||
        `${entry.namen} ${entry.recipient}`
          .toLocaleLowerCase()
          .includes(search.trim().toLocaleLowerCase()))
  )
  const pages = Math.max(1, Math.ceil(visible.length / pageSize))
  const currentPage = Math.min(page, pages - 1)
  const shown = loading
    ? []
    : visible.slice(currentPage * pageSize, (currentPage + 1) * pageSize)
  const invalidCount = validateDrafts(drafts.values(), categories).invalid
    .length
  const transactionCount = [...drafts.values()].reduce(
    (sum, draft) => sum + draft.count,
    0
  )

  const stage = useCallback(
    (entry: Group, value: string, reviewed = true) => {
      if (busy || loading) return
      const category =
        canonicalCategory(value, state?.categories ?? []) ?? value
      setDrafts((previous) => {
        const next = new Map(previous)
        if (category === entry.category && reviewed === entry.reviewed)
          next.delete(entry.id)
        else
          next.set(entry.id, {
            id: entry.id,
            category,
            reviewed,
            revision: previous.get(entry.id)?.revision ?? entry.revision,
            count: entry.count,
            namen: entry.namen,
          })
        return next
      })
    },
    [busy, loading, state]
  )
  function select(id: string, checked: boolean) {
    setSelection((previous) => {
      const next = new Set(previous)
      if (checked) next.add(id)
      else next.delete(id)
      return next
    })
  }
  async function save() {
    const validation = validateDrafts(drafts.values(), categories)
    if (validation.invalid.length) {
      const problem = validation.invalid[0]
      let allEntries = entries
      if (!entries.some((entry) => entry.id === problem.id)) {
        try {
          const all = await api<ReviewState>("/api/review/groups")
          allEntries = all.entries
          setState(all)
          setImportId("")
        } catch (error) {
          setStatus(errorMessage(error))
          return
        }
      }
      setView("all")
      setSearch("")
      setType("")
      setTag("")
      setSkipped((previous) => {
        const next = new Set(previous)
        next.delete(problem.id)
        return next
      })
      setPage(
        Math.max(
          0,
          Math.floor(
            allEntries.findIndex((entry) => entry.id === problem.id) / pageSize
          )
        )
      )
      setFocusId(problem.id)
      setStatus(
        `Choose a complete category for “${problem.namen}”. All ${drafts.size} unsaved edits have been kept.`
      )
      return
    }
    setBusy(true)
    setStatus("Saving changes…")
    try {
      const updates = validation.updates.map(
        ({ id, category, reviewed, revision }) => ({
          id,
          category,
          reviewed,
          revision,
        })
      )
      const result = await api<{ batch_id: string; saved: number }>(
        "/api/review/changes",
        post({ updates })
      )
      setLastBatch(result.batch_id)
      setDrafts(new Map())
      setSelection(new Set())
      setFocusId(null)
      setStatus(
        `Saved ${result.saved} groups. Recategorize a CSV below to apply the updated rules.`
      )
      setLoading(true)
      setReload((value) => value + 1)
    } catch (error) {
      setStatus(`${errorMessage(error)} Your unsaved edits have been kept.`)
    } finally {
      setBusy(false)
    }
  }
  async function undo() {
    setBusy(true)
    try {
      const result = await api<{ undone: number }>(
        `/api/review/changes/${encodeURIComponent(lastBatch!)}/undo`,
        post()
      )
      setLastBatch(null)
      setStatus(`Restored ${result.undone} previous group decisions.`)
      setLoading(true)
      setReload((value) => value + 1)
    } catch (error) {
      setStatus(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card>
      <CardHeader className="gap-4 sm:flex sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-2">
          <CardTitle role="heading" aria-level={2}>
            Review transaction tags
          </CardTitle>
          <CardDescription>
            {state
              ? `${state.needs_review_count} groups need review · ${state.unresolved_transactions} transactions · ${entries.length} exact groups`
              : "Loading saved mappings…"}
          </CardDescription>
        </div>
        <Button
          variant="outline"
          disabled={busy || loading}
          onClick={() => {
            setSkipped(new Set())
            setLoading(true)
            setReload((value) => value + 1)
          }}
        >
          Refresh mappings
        </Button>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="flex flex-wrap gap-2" aria-label="Review views">
          {[
            ["review", "Needs review"],
            [
              "inconsistent",
              `Inconsistent tags (${state?.inconsistent_count ?? 0})`,
            ],
            ["all", "All tagged"],
          ].map(([value, label]) => (
            <Button
              key={value}
              variant={view === value ? "default" : "outline"}
              aria-pressed={view === value}
              onClick={() => {
                setView(value)
                setPage(0)
              }}
            >
              {label}
            </Button>
          ))}
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-2">
            <Label htmlFor="review-import">File</Label>
            <NativeSelect
              id="review-import"
              className="w-full"
              value={importId ?? ""}
              disabled={busy || loading}
              onChange={(event) => {
                setImportId(event.target.value)
                setSelection(new Set())
                setPage(0)
                setLoading(true)
              }}
            >
              <NativeSelectOption value="">
                All imports (may overlap)
              </NativeSelectOption>
              {state?.imports.map((item) => (
                <NativeSelectOption key={item.id} value={item.id}>
                  {item.filename} ({item.row_count} rows)
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
          <div className="space-y-2">
            <Label htmlFor="review-search">Search</Label>
            <Input
              id="review-search"
              type="search"
              value={search}
              placeholder="Description or recipient"
              onChange={(event) => {
                setSearch(event.target.value)
                setPage(0)
              }}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="review-type">Type</Label>
            <NativeSelect
              id="review-type"
              className="w-full"
              value={type}
              onChange={(event) => {
                setType(event.target.value)
                setPage(0)
              }}
            >
              <NativeSelectOption value="">All types</NativeSelectOption>
              <NativeSelectOption value="expense">Expense</NativeSelectOption>
              <NativeSelectOption value="income">Income</NativeSelectOption>
            </NativeSelect>
          </div>
          <div className="space-y-2">
            <Label htmlFor="review-tag">Tag</Label>
            <NativeSelect
              id="review-tag"
              className="w-full"
              value={tag}
              onChange={(event) => {
                setTag(event.target.value)
                setPage(0)
              }}
            >
              <NativeSelectOption value="">All tags</NativeSelectOption>
              {categories.map((category) => (
                <NativeSelectOption key={category}>
                  {category}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
        </div>
        <p className="text-sm text-muted-foreground">
          Each row is one description, type and recipient combination. Saved
          tags apply to matching future transactions. For income, Recipient is
          the sender. Repeated uploads of the same file are counted once.
        </p>
        <div className="flex flex-wrap items-center gap-3 rounded-lg bg-muted/60 p-3">
          <span className="text-sm">{selection.size} groups selected</span>
          <Input
            className="w-full sm:w-64"
            list="category-options"
            value={bulkTag}
            onChange={(event) => setBulkTag(event.target.value)}
            aria-label="Tag for selected groups"
            placeholder="Search categories…"
            disabled={busy || loading}
          />
          <Button
            variant="secondary"
            disabled={busy || !selection.size}
            onClick={() => {
              const category = canonicalCategory(bulkTag, categories)
              if (!category) {
                setStatus("Choose a listed category before applying it.")
                return
              }
              entries
                .filter((entry) => selection.has(entry.id))
                .forEach((entry) => stage(entry, category))
              setStatus(
                `Staged ${category} for selected groups. Review and save below.`
              )
            }}
          >
            Apply to selected
          </Button>
          <Button
            variant="ghost"
            disabled={busy || !selection.size}
            onClick={() => setSelection(new Set())}
          >
            Clear selection
          </Button>
        </div>
        <datalist id="category-options">
          {categories.map((category) => (
            <option key={category} value={category} />
          ))}
        </datalist>
        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-10">
                  <Checkbox
                    aria-label="Select this page"
                    disabled={busy || !shown.length}
                    checked={
                      shown.length > 0 &&
                      shown.every((entry) => selection.has(entry.id))
                    }
                    indeterminate={
                      shown.some((entry) => selection.has(entry.id)) &&
                      !shown.every((entry) => selection.has(entry.id))
                    }
                    onCheckedChange={(checked) =>
                      shown.forEach((entry) =>
                        select(entry.id, checked === true)
                      )
                    }
                  />
                </TableHead>
                <TableHead>NAMEN</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>Recipient</TableHead>
                <TableHead>Select tag</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((entry) => {
                const draft = drafts.get(entry.id)
                const invalid =
                  !!draft &&
                  canonicalCategory(draft.category, categories) === null
                return (
                  <TableRow
                    key={entry.id}
                    className={draft ? "bg-primary/5" : ""}
                  >
                    <TableCell className="align-top">
                      <Checkbox
                        aria-label={`Select ${entry.namen}`}
                        disabled={busy || loading}
                        checked={selection.has(entry.id)}
                        onCheckedChange={(checked) =>
                          select(entry.id, checked === true)
                        }
                      />
                    </TableCell>
                    <TableCell className="max-w-96 min-w-60 align-top whitespace-normal">
                      <div className="font-medium break-words">
                        {entry.namen}
                      </div>
                      <div className="mt-2 flex flex-wrap gap-2">
                        <Badge variant="secondary">
                          {entry.count} transactions
                        </Badge>
                        {draft && <Badge variant="outline">Unsaved</Badge>}
                        {entry.inconsistent && (
                          <Badge variant="outline">
                            Different original tags
                          </Badge>
                        )}
                      </div>
                      <details className="mt-3 text-xs text-muted-foreground">
                        <summary className="cursor-pointer">
                          Details and original tags
                        </summary>
                        <p className="mt-2">
                          {entry.source}.{" "}
                          {entry.reviewed
                            ? "Reviewed."
                            : "Original tags are retained for comparison."}
                        </p>
                        <ul className="mt-2 space-y-1">
                          {entry.examples.map((example, index) => (
                            <li key={index}>
                              {example.filename}, row {example.row_index}:{" "}
                              {example.namen} —{" "}
                              {example.imported_tag || "No original tag"}
                            </li>
                          ))}
                          {!entry.examples.length && (
                            <li>
                              Imported before transaction counts were recorded.
                            </li>
                          )}
                        </ul>
                      </details>
                    </TableCell>
                    <TableCell className="align-top">
                      {entry.type || "—"}
                    </TableCell>
                    <TableCell className="max-w-56 align-top break-words whitespace-normal">
                      {entry.recipient || "—"}
                    </TableCell>
                    <TableCell className="min-w-72 align-top">
                      <NativeSelect
                        id={`tag-${entry.id}`}
                        className="w-full"
                        value={effective(entry)}
                        aria-label={`Tag for ${entry.namen}`}
                        aria-invalid={invalid}
                        aria-describedby={
                          invalid ? `error-${entry.id}` : undefined
                        }
                        disabled={busy || loading}
                        onChange={(event) => stage(entry, event.target.value)}
                      >
                        {categories.map((category) => (
                          <NativeSelectOption key={category} value={category}>
                            {category}
                          </NativeSelectOption>
                        ))}
                      </NativeSelect>
                      {invalid && (
                        <p
                          id={`error-${entry.id}`}
                          className="mt-1 text-xs text-destructive"
                        >
                          Choose a complete category from the suggestions.
                        </p>
                      )}
                      <p className="mt-2 text-xs text-muted-foreground">
                        Applies to this exact description, type and recipient.
                      </p>
                      <div className="mt-2 flex flex-wrap gap-1">
                        {entry.category === "Unknown" && !entry.reviewed && (
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busy || loading}
                            onClick={() => stage(entry, "Unknown", true)}
                          >
                            Leave Unknown / reviewed
                          </Button>
                        )}
                        {entry.needs_review && (
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={busy || loading}
                            onClick={() =>
                              setSkipped(
                                (previous) => new Set([...previous, entry.id])
                              )
                            }
                          >
                            Skip for now
                          </Button>
                        )}
                      </div>
                    </TableCell>
                  </TableRow>
                )
              })}
              {!shown.length && (
                <TableRow>
                  <TableCell
                    colSpan={5}
                    className="h-32 text-center text-muted-foreground"
                  >
                    {loading
                      ? "Loading transaction groups…"
                      : "No groups match this view. Try All tagged or change the filters."}
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
        <div className="flex items-center justify-between gap-3">
          <Button
            variant="outline"
            disabled={currentPage === 0}
            onClick={() => setPage(currentPage - 1)}
          >
            Previous
          </Button>
          <span className="text-sm text-muted-foreground">
            {visible.length} groups · Page {currentPage + 1} of {pages}
          </span>
          <Button
            variant="outline"
            disabled={currentPage >= pages - 1}
            onClick={() => setPage(currentPage + 1)}
          >
            Next
          </Button>
        </div>
        <div className="flex flex-wrap items-center gap-3 border-t pt-5">
          <Button disabled={busy || !drafts.size || loading} onClick={save}>
            {busy
              ? "Working…"
              : drafts.size
                ? `Save changes (${drafts.size} groups / ${transactionCount} transactions)`
                : "Save changes"}
          </Button>
          <Button
            variant="outline"
            disabled={busy || !drafts.size}
            onClick={() => {
              setDrafts(new Map())
              setStatus("Unsaved changes discarded.")
            }}
          >
            Discard changes
          </Button>
          {lastBatch && (
            <Button
              variant="outline"
              disabled={busy || drafts.size > 0}
              onClick={undo}
            >
              Undo last save
            </Button>
          )}
          <span className="text-sm text-muted-foreground">
            {invalidCount
              ? `${invalidCount} tags need a complete category. Save will show you where.`
              : drafts.size
                ? "Edits also apply to matching future transactions."
                : "No unsaved changes"}
          </span>
        </div>
        <p role="status" className="text-sm text-muted-foreground">
          {status}
        </p>
      </CardContent>
    </Card>
  )
}
