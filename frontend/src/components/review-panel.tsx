import { useEffect, useId, useMemo, useState } from "react"
import { Badge } from "@/components/ui/badge"
import {
  TransactionFilters,
  transactionSortOptions,
} from "@/features/ledger/transaction-filters"
import { RetryTagging } from "@/features/ledger/retry-tagging"
import { AcceptSuggestions } from "@/features/ledger/accept-suggestions"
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
import { SelectField } from "@/components/ui/select-field"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { TransactionDetails } from "@/features/ledger/transaction-details"
import { errorMessage } from "@/lib/api"
import { formatDate } from "@/lib/format-date"
import {
  ledgerReviewGroups,
  ledgerReviewMembers,
  saveLedgerReview,
  undoLedgerReview,
  type LedgerHistory,
  type ReviewSort,
  type TransactionSort,
  type LedgerReviewEdit,
  type LedgerReviewGroup,
  type LedgerReviewPage,
} from "@/lib/ledger-api"

interface Draft {
  group: LedgerReviewGroup
  version: string
  category?: string
  transfer?: boolean
  transfers: Record<string, boolean>
}

export interface ReviewScope {
  importId: string
  filename: string
}

export function ReviewPanel({
  refreshToken,
  active,
  onChanged,
  scope,
  onClearScope,
}: {
  refreshToken: number
  active: boolean
  onChanged: () => void
  /** Limits the table to unconfirmed groups from one import. */
  scope?: ReviewScope | null
  onClearScope?: () => void
}) {
  const [sort, setSort] = useState<ReviewSort>("group_size")
  const [filters, setFilters] = useState({
    search: "",
    direction: "",
    category: "",
    needs_review: true,
    offset: 0,
    account_id: "",
    date_from: "",
    date_to: "",
  })
  const [result, setResult] = useState<{
    key: string
    page?: LedgerReviewPage
    error?: string
  }>()
  const [reload, setReload] = useState(0)
  const [moreFilters, setMoreFilters] = useState(false)
  const activeFilters = [
    filters.category,
    filters.account_id,
    filters.date_from,
    filters.date_to,
  ].filter(Boolean).length
  const [drafts, setDrafts] = useState<Map<string, Draft>>(new Map())
  const [selection, setSelection] = useState<Map<string, LedgerReviewGroup>>(
    new Map()
  )
  const [skipped, setSkipped] = useState<Set<string>>(new Set())
  const [bulkTag, setBulkTag] = useState("")
  const [lastBatch, setLastBatch] = useState<string>()
  const [status, setStatus] = useState("")
  const [busy, setBusy] = useState(false)
  const [seenScope, setSeenScope] = useState(scope?.importId)
  if (seenScope !== scope?.importId) {
    // A different import starts from its first page; drafts are kept.
    setSeenScope(scope?.importId)
    setFilters((previous) => ({ ...previous, offset: 0 }))
  }
  const importId = scope?.importId
  const query = useMemo(
    () =>
      importId
        ? {
            ...filters,
            sort,
            needs_review: false,
            unreviewed: true,
            import_id: importId,
          }
        : { ...filters, sort },
    [filters, importId, sort]
  )
  const key = JSON.stringify([query, refreshToken, reload])
  const loading = result?.key !== key
  const page = result?.page
  const shown =
    page?.entries.filter(
      (entry) => !filters.needs_review || !skipped.has(entry.id)
    ) ?? []
  const categories = page?.categories ?? []
  const transactionCount = [...drafts.values()].reduce(
    (sum, draft) =>
      sum +
      (draft.category !== undefined || draft.transfer !== undefined
        ? draft.group.count
        : Object.keys(draft.transfers).length),
    0
  )

  useEffect(() => {
    if (!active) return
    let current = true
    const timer = setTimeout(() => {
      ledgerReviewGroups(query)
        .then((page) => {
          if (current) setResult({ key, page })
        })
        .catch((reason: unknown) => {
          if (current)
            setResult((previous) => ({
              key,
              page: previous?.page,
              error: errorMessage(reason),
            }))
        })
    }, 150)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [active, key, query])

  useEffect(() => {
    if (!drafts.size) return
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ""
    }
    window.addEventListener("beforeunload", handler)
    return () => window.removeEventListener("beforeunload", handler)
  }, [drafts.size])

  function filter(update: Partial<typeof filters>) {
    setFilters((previous) => ({ ...previous, ...update, offset: 0 }))
  }
  function stage(
    group: LedgerReviewGroup,
    update: Partial<Omit<Draft, "group" | "version">>
  ) {
    if (!page || busy || loading) return
    setDrafts((previous) => {
      const next = new Map(previous)
      const old = next.get(group.id) ?? {
        group,
        version: page.taxonomy_version,
        transfers: {},
      }
      next.set(group.id, { ...old, ...update })
      return next
    })
  }
  function select(group: LedgerReviewGroup, checked: boolean) {
    setSelection((previous) => {
      const next = new Map(previous)
      if (checked) next.set(group.id, group)
      else next.delete(group.id)
      return next
    })
  }
  function bulk(update: Partial<Omit<Draft, "group" | "version">>) {
    selection.forEach((group) => stage(group, update))
  }
  async function save() {
    if (!page || !drafts.size) return
    if (
      [...drafts.values()].some(
        (draft) => draft.version !== page.taxonomy_version
      )
    ) {
      setStatus(
        "The category list changed. Refresh and review your retained edits before saving."
      )
      return
    }
    setBusy(true)
    try {
      const edits: LedgerReviewEdit[] = [...drafts.values()].map((draft) => ({
        id: draft.group.id,
        revision: draft.group.revision,
        category: draft.category,
        transfer: draft.transfer,
        transfers: Object.entries(draft.transfers).map(
          ([transaction_id, value]) => ({ transaction_id, value })
        ),
      }))
      const result = await saveLedgerReview(page.taxonomy_version, edits)
      setLastBatch(result.batch_id)
      setDrafts(new Map())
      setSelection(new Map())
      setStatus(
        `Saved ${result.saved} groups. Category rules apply to matching saved and future transactions.`
      )
      setReload((n) => n + 1)
      onChanged()
    } catch (reason: unknown) {
      setStatus(`${errorMessage(reason)} Your unsaved edits have been kept.`)
    } finally {
      setBusy(false)
    }
  }
  async function undo() {
    if (!lastBatch) return
    setBusy(true)
    try {
      const result = await undoLedgerReview(lastBatch)
      setLastBatch(undefined)
      setStatus(`Restored ${result.saved} previous group decisions.`)
      setReload((n) => n + 1)
      onChanged()
    } catch (reason: unknown) {
      setStatus(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card
      className="min-w-0"
      aria-label="Review transaction tags"
      role="region"
    >
      <CardHeader className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-2">
          <CardTitle role="heading" aria-level={2}>
            Review transaction tags
          </CardTitle>
          <CardDescription>
            Review saved transactions by description, direction and
            counterparty. Category choices update reusable tag memory.
          </CardDescription>
        </div>
        <Button
          variant="outline"
          disabled={busy || loading}
          onClick={() => {
            setSkipped(new Set())
            setReload((n) => n + 1)
          }}
        >
          Refresh mappings
        </Button>
      </CardHeader>
      <CardContent className="min-w-0 space-y-5">
        {scope ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-primary/20 bg-primary/5 px-4 py-3 text-sm">
            <span>
              Showing unconfirmed tags from{" "}
              <strong className="break-all">{scope.filename}</strong>.
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <AcceptSuggestions
                importId={scope.importId}
                refreshToken={refreshToken}
                label="Accept remaining"
                onChanged={onChanged}
              />
              <Button size="sm" variant="outline" onClick={onClearScope}>
                Show all review groups
              </Button>
            </div>
          </div>
        ) : (
          <div
            className="review-views flex flex-wrap gap-2"
            aria-label="Review views"
          >
            <Button
              aria-pressed={filters.needs_review}
              variant={filters.needs_review ? "default" : "outline"}
              onClick={() => filter({ needs_review: true })}
            >
              Needs review
            </Button>
            <Button
              aria-pressed={!filters.needs_review}
              variant={!filters.needs_review ? "default" : "outline"}
              onClick={() => filter({ needs_review: false })}
            >
              All transactions
            </Button>
          </div>
        )}
        <RetryTagging
          groups={
            selection.size
              ? [...selection.values()].map(
                  (group) =>
                    page?.entries.find((entry) => entry.id === group.id) ??
                    group
                )
              : shown
          }
          taxonomyVersion={page?.taxonomy_version}
          disabled={busy || loading || !!result?.error}
          onBusyChange={setBusy}
          onChanged={() => {
            setReload((n) => n + 1)
            onChanged()
          }}
          selected={selection.size > 0}
        />
        <TransactionFilters
          search={filters.search}
          sort={sort}
          sortOptions={[
            { value: "group_size", label: "Groups: largest first" },
            ...transactionSortOptions,
          ]}
          direction={
            filters.direction === "income" || filters.direction === "expense"
              ? filters.direction
              : undefined
          }
          onSearch={(search) => filter({ search })}
          onSort={(value) => {
            setSort(value)
            filter({})
          }}
          onDirection={(direction) => filter({ direction: direction ?? "" })}
        />
        <p className="text-xs text-muted-foreground">
          Group date sorting uses the newest or oldest member date; amount
          sorting uses the highest or lowest signed member amount. Filters do
          not change the scope of a group edit.
        </p>
        <div>
          <Button
            variant="outline"
            aria-expanded={moreFilters}
            aria-controls="review-more-filters"
            onClick={() => setMoreFilters(!moreFilters)}
          >
            {activeFilters ? `More filters (${activeFilters})` : "More filters"}
          </Button>
        </div>
        <div
          id="review-more-filters"
          hidden={!moreFilters}
          className="grid gap-4 sm:grid-cols-3"
        >
          <div className="space-y-2">
            <Label htmlFor="review-tag">Tag</Label>
            <SelectField
              id="review-tag"
              value={filters.category}
              onValueChange={(value) => filter({ category: value })}
              options={[
                { value: "", label: "All tags" },
                ...categories.map((category) => ({
                  value: category,
                  label: category,
                })),
              ]}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="review-account">Account</Label>
            <SelectField
              id="review-account"
              value={filters.account_id}
              onValueChange={(value) => filter({ account_id: value })}
              options={[
                { value: "", label: "All accounts" },
                ...(page?.accounts ?? []).map((account) => ({
                  value: account.id,
                  label: account.name,
                })),
              ]}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="review-from">Review from date</Label>
            <Input
              id="review-from"
              type="date"
              value={filters.date_from}
              onChange={(event) => filter({ date_from: event.target.value })}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="review-to">Review to date</Label>
            <Input
              id="review-to"
              type="date"
              value={filters.date_to}
              onChange={(event) => filter({ date_to: event.target.value })}
            />
          </div>
        </div>
        <p className="text-sm text-muted-foreground">
          Filters find groups containing matching transactions; edits apply to
          the full group, including transactions outside those filters.
        </p>
        <p className="text-sm text-muted-foreground">
          Each row is an exact description, direction and counterparty group.
          Changes apply to the displayed transaction count. Category rules also
          apply to future matches. Transfer markers affect saved transactions
          only.
        </p>
        <div
          className={`flex flex-wrap items-center gap-3 rounded-lg p-3 ${selection.size ? "review-bulk" : "bg-muted/60"}`}
        >
          <label className="flex items-center gap-2 text-sm md:hidden">
            <Checkbox
              aria-label="Select this page"
              disabled={busy || loading || !shown.length}
              checked={
                shown.length > 0 &&
                shown.every((entry) => selection.has(entry.id))
              }
              indeterminate={
                shown.some((entry) => selection.has(entry.id)) &&
                !shown.every((entry) => selection.has(entry.id))
              }
              onCheckedChange={(checked) =>
                shown.forEach((entry) => select(entry, checked === true))
              }
            />
            Select this page
          </label>
          <span className="text-sm">
            {selection.size} groups selected
            {[...selection.keys()].some(
              (id) => !shown.some((entry) => entry.id === id)
            ) && " (includes hidden groups)"}
          </span>
          {selection.size > 0 && (
            <>
              <SelectField
                aria-label="Tag for selected groups"
                value={bulkTag}
                onValueChange={(value) => setBulkTag(value)}
                options={[
                  { value: "", label: "Choose category…" },
                  ...categories.map((category) => ({
                    value: category,
                    label: category,
                  })),
                ]}
              />
              <Button
                variant="secondary"
                disabled={busy || loading || !selection.size || !bulkTag}
                onClick={() => bulk({ category: bulkTag })}
              >
                Apply to selected
              </Button>
              <Button
                variant="secondary"
                disabled={busy || loading || !selection.size}
                onClick={() => bulk({ transfer: true, transfers: {} })}
              >
                Mark selected as own-account transfers
              </Button>
              <Button
                variant="outline"
                disabled={busy || loading || !selection.size}
                onClick={() => bulk({ transfer: false, transfers: {} })}
              >
                Remove selected transfer markers
              </Button>
              <Button
                variant="ghost"
                disabled={busy || !selection.size}
                onClick={() => setSelection(new Map())}
              >
                Clear selection
              </Button>
            </>
          )}
        </div>
        {loading && <p role="status">Loading transaction groups…</p>}
        {result?.error && (
          <p role="alert" className="text-destructive">
            {result.error}
            {page && " Showing previous results."}
          </p>
        )}
        <Table aria-label="Transaction tag groups" className="block md:table">
          <TableHeader className="hidden md:table-header-group">
            <TableRow>
              <TableHead>
                <Checkbox
                  aria-label="Select this page"
                  disabled={busy || loading || !shown.length}
                  checked={
                    shown.length > 0 &&
                    shown.every((entry) => selection.has(entry.id))
                  }
                  indeterminate={
                    shown.some((entry) => selection.has(entry.id)) &&
                    !shown.every((entry) => selection.has(entry.id))
                  }
                  onCheckedChange={(checked) =>
                    shown.forEach((entry) => select(entry, checked === true))
                  }
                />
              </TableHead>
              <TableHead>NAMEN</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Counterparty</TableHead>
              <TableHead>Select tag / transfer</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody className="block md:table-row-group">
            {shown.map((entry) => {
              const draft = drafts.get(entry.id)
              const transfer = draft?.transfer ?? entry.transfer
              return (
                <TableRow
                  key={entry.id}
                  className={`block py-4 md:table-row md:py-0 ${draft ? "review-draft" : ""}`}
                >
                  <TableCell className="block align-top md:table-cell">
                    <Checkbox
                      aria-label={`Select ${entry.namen}`}
                      checked={selection.has(entry.id)}
                      disabled={busy || loading}
                      onCheckedChange={(checked) =>
                        select(entry, checked === true)
                      }
                    />
                  </TableCell>
                  <TableCell className="block min-w-0 align-top break-words whitespace-normal md:table-cell md:min-w-52">
                    <span className="font-medium break-words whitespace-normal">
                      {entry.namen}
                    </span>
                    <div className="my-2 flex flex-wrap gap-2">
                      <Badge variant="secondary">
                        {entry.count} transactions
                      </Badge>
                      {entry.untagged_count > 0 && (
                        <Badge variant="outline">
                          {entry.untagged_count} untagged
                        </Badge>
                      )}
                      {entry.accepted_from_ai && (
                        <Badge variant="outline">Accepted from AI</Badge>
                      )}
                      {draft && <Badge>Unsaved</Badge>}
                    </div>
                    <GroupTransactions
                      group={entry}
                      refreshToken={refreshToken}
                      draft={draft}
                      disabled={busy || loading}
                      onTransfer={(id, value) =>
                        stage(entry, {
                          transfers: { ...draft?.transfers, [id]: value },
                        })
                      }
                    />
                  </TableCell>
                  <TableCell className="block align-top whitespace-normal md:table-cell">
                    <span className="text-muted-foreground md:hidden">
                      Type:{" "}
                    </span>
                    {entry.direction}
                  </TableCell>
                  <TableCell className="block align-top break-words whitespace-normal md:table-cell md:max-w-56">
                    <span className="text-muted-foreground md:hidden">
                      Counterparty:{" "}
                    </span>
                    <span className="break-words whitespace-normal">
                      {entry.counterparty ?? "—"}
                    </span>
                  </TableCell>
                  <TableCell className="block min-w-0 align-top whitespace-normal md:table-cell md:min-w-64">
                    <Label htmlFor={`tag-${entry.id}`} className="sr-only">
                      Tag for {entry.namen}
                    </Label>
                    <SelectField
                      id={`tag-${entry.id}`}
                      value={draft?.category ?? entry.category ?? ""}
                      disabled={busy || loading}
                      onValueChange={(value) =>
                        stage(entry, { category: value })
                      }
                      options={[
                        {
                          value: "",
                          label: "Mixed categories",
                          disabled: true,
                        },
                        ...categories.map((category) => ({
                          value: category,
                          label: category,
                        })),
                      ]}
                    />
                    <Label
                      htmlFor={`transfer-${entry.id}`}
                      className="mt-3 mb-1 block"
                    >
                      Between my own accounts
                    </Label>
                    <SelectField
                      id={`transfer-${entry.id}`}
                      aria-label={`Between my own accounts for ${entry.namen}`}
                      value={
                        Object.keys(draft?.transfers ?? {}).length
                          ? "individual"
                          : transfer === null
                            ? "mixed"
                            : transfer
                              ? "yes"
                              : "no"
                      }
                      disabled={busy || loading}
                      onValueChange={(value) =>
                        stage(entry, {
                          transfer: value === "yes",
                          transfers: {},
                        })
                      }
                      options={[
                        {
                          value: "individual",
                          label: "Individual choices staged",
                          disabled: true,
                        },
                        { value: "mixed", label: "Mixed", disabled: true },
                        { value: "no", label: "No" },
                        {
                          value: "yes",
                          label: "Yes — exclude from income/expenses",
                        },
                      ]}
                    />
                    <p className="mt-2 text-xs whitespace-normal text-muted-foreground">
                      Applies to {entry.count} matching saved transactions.
                      Expand to mark individual transfers.
                    </p>
                    {entry.category === "Unknown" && !entry.reviewed && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busy || loading}
                        onClick={() => stage(entry, { category: "Unknown" })}
                      >
                        Leave Unknown / reviewed
                      </Button>
                    )}
                    {entry.needs_review && (
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() =>
                          setSkipped(
                            (previous) => new Set([...previous, entry.id])
                          )
                        }
                      >
                        Skip for now
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              )
            })}
            {!shown.length && !loading && (
              <TableRow>
                <TableCell colSpan={5}>
                  No groups match this view. Try All transactions or change the
                  filters.
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Button
            variant="outline"
            disabled={loading || busy || !filters.offset}
            onClick={() =>
              setFilters((previous) => ({
                ...previous,
                offset: Math.max(0, previous.offset - 50),
              }))
            }
          >
            Previous
          </Button>
          <span className="text-sm">
            {page?.total ?? 0} groups · Page{" "}
            {Math.floor(filters.offset / 50) + 1}
          </span>
          <Button
            variant="outline"
            disabled={
              loading ||
              busy ||
              !page ||
              filters.offset + page.limit >= page.total
            }
            onClick={() =>
              setFilters((previous) => ({
                ...previous,
                offset: previous.offset + 50,
              }))
            }
          >
            Next
          </Button>
        </div>
        <div
          className="review-save flex flex-wrap items-center gap-3 border-t pt-5"
          data-unsaved={drafts.size > 0}
        >
          <Button
            disabled={busy || loading || !drafts.size}
            onClick={() => void save()}
          >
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
              disabled={busy || !!drafts.size}
              onClick={() => void undo()}
            >
              Undo last save
            </Button>
          )}
          <span className="text-sm text-muted-foreground">
            {drafts.size
              ? "Review the affected counts before saving."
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

function GroupTransactions({
  group,
  refreshToken,
  draft,
  disabled,
  onTransfer,
}: {
  group: LedgerReviewGroup
  refreshToken: number
  draft?: Draft
  disabled: boolean
  onTransfer: (id: string, value: boolean) => void
}) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const [filters, setFilters] = useState<{
    search: string
    sort: TransactionSort
    offset: number
  }>({ search: "", sort: "date_desc", offset: 0 })
  const { offset } = filters
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState<{
    key: string
    page?: LedgerHistory
    error?: string
  }>()
  const requestKey = JSON.stringify([
    open,
    group.id,
    group.revision,
    filters,
    refreshToken,
    retry,
  ])
  const page = result?.page
  const loading = open && result?.key !== requestKey
  const error = result?.key === requestKey ? result.error : undefined
  useEffect(() => {
    if (!open) return
    let current = true
    ledgerReviewMembers(group.id, offset, filters)
      .then((page) => {
        if (current) setResult({ key: requestKey, page })
      })
      .catch((reason: unknown) => {
        if (current)
          setResult((previous) => ({
            key: requestKey,
            page: previous?.page,
            error: errorMessage(reason),
          }))
      })
    return () => {
      current = false
    }
  }, [open, group.id, offset, filters, requestKey])
  return (
    <div className="mt-2">
      <Button
        size="sm"
        variant="ghost"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => {
          setOpen(!open)
        }}
      >
        Details and transactions
      </Button>
      {open && (
        <div
          id={id}
          role="region"
          aria-label={`Transactions for ${group.namen}`}
          className="space-y-3 whitespace-normal"
        >
          <TransactionFilters
            search={filters.search}
            sort={filters.sort}
            sortOptions={transactionSortOptions}
            hideType
            onSearch={(search) =>
              setFilters((previous) => ({ ...previous, search, offset: 0 }))
            }
            onSort={(sort) =>
              setFilters((previous) => ({ ...previous, sort, offset: 0 }))
            }
          />
          <p className="text-xs text-muted-foreground">
            {group.direction === "income" ? "Income" : "Expense"} transactions
            in this group. Amount sorting uses signed values.
          </p>
          {page && !loading && !page.entries.length && (
            <p>No transactions match these filters.</p>
          )}
          {loading && <p role="status">Loading transactions…</p>}
          {error && (
            <>
              <p role="alert">
                {error}
                {page && " Showing previous transactions."}
              </p>
              <Button
                size="sm"
                variant="outline"
                onClick={() => setRetry((n) => n + 1)}
              >
                Retry transaction details
              </Button>
            </>
          )}
          {page?.entries.map((entry) => (
            <div key={entry.id} className="space-y-2 border-t pt-2">
              <TransactionDetails entry={entry} />
              <p className="text-xs">
                Account: {entry.account_number ?? entry.account_id}
              </p>
              <label className="flex items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  disabled={disabled || loading || !!error}
                  checked={
                    draft?.transfers[entry.id] ??
                    draft?.transfer ??
                    entry.is_internal_transfer
                  }
                  onChange={(event) =>
                    onTransfer(entry.id, event.target.checked)
                  }
                />
                Between my own accounts:{" "}
                {entry.transaction_date
                  ? formatDate(entry.transaction_date)
                  : "Date unavailable"}{" "}
                · {entry.amount} {entry.currency}
              </label>
            </div>
          ))}
          {page && (
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={loading || !!error || offset === 0}
                onClick={() => {
                  setFilters((previous) => ({
                    ...previous,
                    offset: Math.max(0, offset - 25),
                  }))
                }}
              >
                Previous transactions
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={
                  loading || !!error || offset + page.limit >= page.total
                }
                onClick={() => {
                  setFilters((previous) => ({
                    ...previous,
                    offset: offset + 25,
                  }))
                }}
              >
                Next transactions
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
