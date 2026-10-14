import { useState, type FormEvent } from "react"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { checked, download, errorMessage } from "@/lib/api"
import { defaultTaxonomy } from "@/lib/taxonomy"

type Mode = "categorize" | "recategorize" | "confirm"
const settings = {
  categorize: {
    title: "Categorize a bank export",
    description:
      "Upload a CSV and use your taxonomy to categorize descriptions that have no saved mapping.",
    label: "Bank CSV",
    button: "Categorize and download",
    endpoint: "/api/categorize",
  },
  recategorize: {
    title: "Recategorize using the current cache",
    description:
      "Apply saved mappings to a bank export or a previously categorized CSV. Missing mappings become Unknown. No AI request is made.",
    label: "CSV to recategorize",
    button: "Recategorize and download",
    endpoint: "/api/recategorize/cache",
  },
  confirm: {
    title: "Confirm reviewed categories",
    description:
      "Save reviewed tags for each exact NAMEN + type + recipient combination. Files with only NAMEN and category create broader description mappings.",
    label: "Reviewed CSV",
    button: "Save confirmed mappings",
    endpoint: "/api/cache/confirm",
  },
}
const metrics = [
  ["Model", "X-OpenAI-Model"],
  ["API calls", "X-OpenAI-API-Calls"],
  ["Total tokens", "X-OpenAI-Total-Tokens"],
  ["Estimated cost", "X-Estimated-Cost-USD"],
  ["Input tokens", "X-OpenAI-Input-Tokens"],
  ["Cached input", "X-OpenAI-Cached-Input-Tokens"],
  ["Cache writes", "X-OpenAI-Cache-Write-Tokens"],
  ["Output tokens", "X-OpenAI-Output-Tokens"],
  ["Reasoning tokens", "X-OpenAI-Reasoning-Tokens"],
  ["Local cache hits", "X-Application-Cache-Hits"],
  ["Descriptions sent", "X-Descriptions-Sent"],
]
export function UploadPanel({
  mode,
  onComplete,
}: {
  mode: Mode
  onComplete: () => void
}) {
  const config = settings[mode]
  const [file, setFile] = useState<File>()
  const [taxonomy, setTaxonomy] = useState(defaultTaxonomy)
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState("")
  const [usage, setUsage] = useState<Record<string, string>>()
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || busy) return
    if (file.size > 10 * 1024 * 1024) {
      setStatus("CSV may not exceed 10 MB.")
      return
    }
    setBusy(true)
    setStatus(mode === "categorize" ? "Categorizing…" : "Processing…")
    setUsage(undefined)
    const body = new FormData()
    body.append("file", file)
    if (mode === "categorize") {
      const categories = taxonomy
        .split("\n")
        .map((line) => {
          const [name = "", description = "", examples = ""] = line
            .split("|")
            .map((value) => value.trim())
          return {
            name,
            description,
            examples: examples
              .split(",")
              .map((value) => value.trim())
              .filter(Boolean),
          }
        })
        .filter((category) => category.name)
      body.append("categories", JSON.stringify(categories))
    }
    try {
      const response = await checked(
        await fetch(config.endpoint, { method: "POST", body })
      )
      if (mode === "confirm") {
        const result = await response.json()
        setStatus(`Saved ${result.confirmed} confirmed mappings.`)
      } else {
        if (mode === "categorize")
          setUsage(
            Object.fromEntries(
              metrics.map(([label, header]) => {
                const raw = response.headers.get(header)
                const value =
                  label === "Model"
                    ? (raw ?? "—")
                    : label === "Estimated cost"
                      ? raw && raw !== "unavailable"
                        ? new Intl.NumberFormat("en-US", {
                            style: "currency",
                            currency: "USD",
                            minimumFractionDigits: 6,
                            maximumFractionDigits: 8,
                          }).format(Number(raw))
                        : "Unavailable"
                      : new Intl.NumberFormat("en-US").format(Number(raw ?? 0))
                return [label, value]
              })
            )
          )
        await download(response, `${mode}.csv`)
        setStatus(
          mode === "categorize"
            ? "Done. Your categorized CSV was downloaded."
            : `Downloaded. ${response.headers.get("X-Changed-Rows") ?? 0} rows changed; ${response.headers.get("X-Unresolved-Rows") ?? 0} rows remain Unknown. No AI request was made.`
        )
      }
      onComplete()
    } catch (error) {
      setStatus(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card className="h-fit">
      <CardHeader>
        <CardTitle role="heading" aria-level={2}>
          {config.title}
        </CardTitle>
        <CardDescription>{config.description}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <form onSubmit={submit} className="space-y-5">
          <div className="space-y-2">
            <Label htmlFor={`${mode}-file`}>{config.label}</Label>
            <Input
              id={`${mode}-file`}
              type="file"
              accept=".csv,text/csv"
              required
              disabled={busy}
              onChange={(event) => setFile(event.target.files?.[0])}
            />
            <p className="text-xs text-muted-foreground">
              Semicolon-delimited CSV · up to 10 MB
            </p>
          </div>
          {mode === "categorize" && (
            <details className="rounded-lg border p-4">
              <summary className="cursor-pointer text-sm font-medium">
                Category taxonomy
              </summary>
              <div className="mt-4 space-y-2">
                <Label htmlFor="taxonomy">
                  Categories, definitions and examples
                </Label>
                <Textarea
                  id="taxonomy"
                  className="min-h-72 text-xs"
                  spellCheck={false}
                  value={taxonomy}
                  disabled={busy}
                  onChange={(event) => setTaxonomy(event.target.value)}
                />
                <p className="text-xs text-muted-foreground">
                  One category per line: name | definition | comma-separated
                  examples
                </p>
              </div>
            </details>
          )}
          <Button type="submit" disabled={busy || !file}>
            {busy ? "Processing…" : config.button}
          </Button>
          <p role="status" className="text-sm text-muted-foreground">
            {status}
          </p>
        </form>
        {usage && (
          <section
            className="space-y-4 border-t pt-5"
            aria-label="OpenAI usage for this upload"
          >
            <h3 className="text-sm font-semibold">
              OpenAI usage for this upload
            </h3>
            <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
              {Object.entries(usage).map(([label, value]) => (
                <div key={label}>
                  <dt className="text-xs text-muted-foreground">{label}</dt>
                  <dd className="mt-1 text-sm font-semibold">{value}</dd>
                </div>
              ))}
            </dl>
            <p className="text-xs text-muted-foreground">
              Cost is estimated from configured token rates. Reasoning tokens
              are included in output tokens. OpenAI billing remains
              authoritative.
            </p>
          </section>
        )}
      </CardContent>
    </Card>
  )
}
