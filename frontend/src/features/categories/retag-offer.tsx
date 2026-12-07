import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { errorMessage } from "@/lib/api"
import {
  ledgerRetagPreview,
  runLedgerRetag,
  type LedgerTaxonomyEdit,
  type RetagScope,
} from "@/lib/ledger-api"

type Preview = Awaited<ReturnType<typeof ledgerRetagPreview>>
type Outcome = Awaited<ReturnType<typeof runLedgerRetag>>

const scopes: { value: RetagScope; label: string; hint: string }[] = [
  {
    value: "all",
    label: "All transactions",
    hint: "Ask the AI again for every transaction without a saved decision of yours. Your decisions are never changed.",
  },
  {
    value: "unknown",
    label: "Only transactions without a category",
    hint: "Cheaper. Leaves current AI suggestions as they are.",
  },
]

// After a category edit, offers an explicit, paid re-tagging step. Saving never calls the AI.
export function RetagOffer({
  result,
  version,
  onDone,
}: {
  result: LedgerTaxonomyEdit
  version: string
  onDone: () => void
}) {
  const [scope, setScope] = useState<RetagScope>("all")
  const [preview, setPreview] = useState<Preview>()
  const [outcome, setOutcome] = useState<Outcome>()
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  const [tick, setTick] = useState(0)
  useEffect(() => {
    let current = true
    ledgerRetagPreview(scope)
      .then((value) => {
        if (current) setPreview(value)
      })
      .catch((reason: unknown) => {
        if (current) setError(errorMessage(reason))
      })
    return () => {
      current = false
    }
  }, [scope, tick])

  async function run() {
    if (busy) return
    setBusy(true)
    setError("")
    try {
      setOutcome(await runLedgerRetag(version, scope))
      setTick((value) => value + 1)
    } catch (reason: unknown) {
      setError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  const removedCount = result.removed.reduce(
    (sum, item) => sum + item.transaction_count,
    0
  )
  const summary = [
    result.changed ? "Categories saved." : "Colors saved.",
    result.added.length ? `${result.added.length} added.` : "",
    result.removed.length
      ? `${result.removed.length} deleted; ${removedCount} transactions became Unknown.`
      : "",
  ]
    .filter(Boolean)
    .join(" ")
  const pending = outcome?.pending_count ?? preview?.transactions ?? 0
  const offer =
    result.changed && preview !== undefined && preview.transactions > 0

  return (
    <section
      aria-label="Categories saved"
      className="space-y-4 rounded-lg border bg-card p-4"
    >
      <p role="status" className="text-sm font-semibold">
        {summary}
      </p>
      {offer && (
        <div className="space-y-3">
          <fieldset className="space-y-2" disabled={busy}>
            <legend className="text-sm font-medium">
              Re-tag transactions with the new categories?
            </legend>
            {scopes.map((item) => (
              <div key={item.value} className="flex items-start gap-2">
                <input
                  id={`retag-${item.value}`}
                  type="radio"
                  name="retag-scope"
                  className="mt-1"
                  checked={scope === item.value}
                  onChange={() => {
                    setScope(item.value)
                    setOutcome(undefined)
                  }}
                />
                <Label htmlFor={`retag-${item.value}`} className="font-normal">
                  <span className="font-medium">{item.label}</span>
                  <span className="block text-xs text-muted-foreground">
                    {item.hint}
                  </span>
                </Label>
              </div>
            ))}
          </fieldset>
          <p className="text-sm text-muted-foreground">
            {preview.transactions} transactions · {preview.descriptions}{" "}
            distinct descriptions · about {preview.estimated_api_calls} AI
            calls. Only descriptions and category names are sent, and your AI
            provider may charge for this.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              disabled={busy || preview.transactions === 0}
              onClick={() => void run()}
            >
              {busy
                ? "Re-tagging…"
                : outcome && pending > 0
                  ? "Continue re-tagging"
                  : "Re-tag with AI"}
            </Button>
            <Button variant="outline" disabled={busy} onClick={onDone}>
              Not now
            </Button>
          </div>
        </div>
      )}
      {outcome && (
        <p role="status" className="text-sm">
          {outcome.classification.status === "failed"
            ? "Re-tagging failed; your existing tags are unchanged."
            : `Asked about ${outcome.classification.descriptions_sent} descriptions. ${pending} transactions still to re-tag.`}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      {!offer && (
        <Button variant="outline" onClick={onDone}>
          Done
        </Button>
      )}
      {outcome && pending === 0 && <Button onClick={onDone}>Done</Button>}
    </section>
  )
}
