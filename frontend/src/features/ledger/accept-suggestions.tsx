import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"
import { errorMessage } from "@/lib/api"
import {
  acceptLedgerSuggestions,
  ledgerAcceptPreview,
  undoLedgerReview,
  type LedgerAcceptPreview,
} from "@/lib/ledger-api"

/**
 * Confirms the AI tags of one import that nobody has reviewed yet. The server
 * only accepts the exact set the user was shown, saves it as one Undo-able
 * batch, and leaves Unknown or mixed groups for a person.
 */
export function AcceptSuggestions({
  importId,
  refreshToken,
  label = "Accept all",
  onChanged,
}: {
  importId: string
  refreshToken: number
  label?: string
  onChanged: () => void
}) {
  const [result, setResult] = useState<{
    key: string
    preview?: LedgerAcceptPreview
    error?: string
  }>()
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState("")
  const [error, setError] = useState("")
  const [batch, setBatch] = useState<string>()
  const key = JSON.stringify([importId, refreshToken])
  const preview = result?.key === key ? result.preview : undefined

  useEffect(() => {
    let current = true
    ledgerAcceptPreview(importId)
      .then((value) => {
        if (current) setResult({ key, preview: value })
      })
      .catch((reason: unknown) => {
        if (current) setResult({ key, error: errorMessage(reason) })
      })
    return () => {
      current = false
    }
  }, [importId, key])

  async function confirm() {
    if (!preview || busy) return
    setBusy(true)
    setError("")
    try {
      const saved = await acceptLedgerSuggestions(importId, preview)
      setBatch(saved.batch_id)
      setMessage(
        `Accepted ${saved.saved} groups. They are now saved as your decisions.`
      )
      setConfirming(false)
      onChanged()
    } catch (reason) {
      setError(`${errorMessage(reason)} Nothing was accepted.`)
    } finally {
      setBusy(false)
    }
  }
  async function undo() {
    if (!batch || busy) return
    setBusy(true)
    setError("")
    try {
      await undoLedgerReview(batch)
      setBatch(undefined)
      setMessage("Undone. Those tags are unconfirmed again.")
      onChanged()
    } catch (reason) {
      setError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  const acceptable = preview && preview.groups > 0
  if (!acceptable && !message && !error) return null
  return (
    <div className="space-y-3">
      {acceptable && !confirming && (
        <Button
          variant="outline"
          disabled={busy}
          onClick={() => {
            setMessage("")
            setBatch(undefined)
            setConfirming(true)
          }}
        >
          {label} ({preview.groups} groups)
        </Button>
      )}
      {acceptable && confirming && (
        <section
          aria-label="Confirm AI tags"
          className="space-y-3 rounded-lg border bg-background p-4 text-sm"
        >
          <p className="font-medium">
            Save {preview.groups} AI-tagged groups ({preview.transactions}{" "}
            transactions) as your decisions?
          </p>
          <ul className="space-y-1 text-muted-foreground">
            {preview.categories.map((item) => (
              <li key={item.category}>
                <strong className="text-foreground">{item.category}</strong>:{" "}
                {item.groups} groups · {item.transactions} transactions
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted-foreground">
            Saved tags apply to future imports too.
            {preview.left_for_review > 0 &&
              ` ${preview.left_for_review} Unknown or mixed groups stay for review.`}{" "}
            You can undo this right after.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy} onClick={() => void confirm()}>
              {busy ? "Saving…" : "Confirm and save"}
            </Button>
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => setConfirming(false)}
            >
              Cancel
            </Button>
          </div>
        </section>
      )}
      {message && (
        <p role="status" className="flex flex-wrap items-center gap-3 text-sm">
          {message}
          {batch && (
            <Button
              size="sm"
              variant="outline"
              disabled={busy}
              onClick={() => void undo()}
            >
              Undo
            </Button>
          )}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  )
}
