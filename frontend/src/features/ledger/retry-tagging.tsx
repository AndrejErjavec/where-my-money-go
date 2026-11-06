import { useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { errorMessage } from "@/lib/api"
import {
  classifyLedgerReview,
  type LedgerReviewGroup,
  type parseReviewTagging,
} from "@/lib/ledger-api"

type TaggingResult = ReturnType<typeof parseReviewTagging>
interface Activity {
  id: number
  message: string
  failed: boolean
  result?: TaggingResult
}

export function RetryTagging({
  groups,
  taxonomyVersion,
  disabled,
  onBusyChange,
  onChanged,
  selected,
}: {
  groups: LedgerReviewGroup[]
  taxonomyVersion?: string
  disabled: boolean
  onBusyChange: (value: boolean) => void
  onChanged: () => void
  selected: boolean
}) {
  const [activity, setActivity] = useState<Activity[]>([])
  const [running, setRunning] = useState(false)
  const inFlight = useRef(false)
  const targets = groups
    .filter((group) => group.untagged_count > 0)
    .slice(0, 100)
  const count = targets.reduce((sum, group) => sum + group.untagged_count, 0)
  function record(item: Omit<Activity, "id">) {
    setActivity((previous) =>
      [{ ...item, id: (previous[0]?.id ?? 0) + 1 }, ...previous].slice(0, 10)
    )
  }
  async function retry() {
    if (inFlight.current || disabled || !taxonomyVersion || !targets.length)
      return
    inFlight.current = true
    setRunning(true)
    onBusyChange(true)
    try {
      const result = await classifyLedgerReview(
        taxonomyVersion,
        targets.map((group) => group.id)
      )
      const classification = result.classification
      const failed = ["failed", "conflict", "taxonomy_changed"].includes(
        classification.status
      )
      record({
        failed,
        message: failed
          ? `Tagging error: ${classification.error ?? classification.status} Your unsaved edits have been kept.`
          : `Tagging ${classification.status === "partial" ? "partially completed" : "succeeded"}: ${classification.api_calls} API calls; ${result.pending_count} still untagged in these groups.`,
        result,
      })
      onChanged()
    } catch (reason: unknown) {
      record({
        failed: true,
        message: `Tagging error: ${errorMessage(reason)} Your unsaved edits have been kept. Saved tags may have changed; refresh before retrying.`,
      })
      onChanged()
    } finally {
      inFlight.current = false
      setRunning(false)
      onBusyChange(false)
    }
  }
  return (
    <section
      aria-label="AI tagging"
      className="space-y-3 rounded-lg border p-3 text-sm"
    >
      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="outline"
          disabled={disabled || running || !count || !taxonomyVersion}
          onClick={retry}
        >
          {running ? "Tagging…" : `Try AI tagging (${count} untagged)`}
        </Button>
        <p className="text-muted-foreground">
          {selected ? "Selected groups" : "Groups on this page"}. Uses saved
          tags first, then OpenAI for missing tags. Up to 4 API calls per
          attempt; provider charges may apply.
        </p>
      </div>
      {running && (
        <p role="status">
          Tagging untagged transactions. Your unsaved edits are kept.
        </p>
      )}
      {activity.length > 0 && (
        <ol aria-label="Tagging activity" className="space-y-3">
          {activity.map((item) => (
            <li key={item.id} className="space-y-2">
              <p
                role={item.failed ? "alert" : "status"}
                className={item.failed ? "text-destructive" : undefined}
              >
                {item.message}
              </p>
              {item.result && (
                <details>
                  <summary className="cursor-pointer">
                    OpenAI response and tagging details · attempt {item.id}
                  </summary>
                  <pre className="max-h-80 overflow-auto rounded-md bg-muted p-3 text-xs break-all whitespace-pre-wrap">
                    {JSON.stringify(item.result, null, 2)}
                  </pre>
                </details>
              )}
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
