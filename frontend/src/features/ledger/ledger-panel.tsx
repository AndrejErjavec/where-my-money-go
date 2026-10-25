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
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { DuplicateReview } from "./duplicate-review"
import { useLedgerUpload } from "./use-ledger-upload"

export function LedgerPanel({ onComplete }: { onComplete: () => void }) {
  const upload = useLedgerUpload(onComplete)
  const saved = upload.saved
  const categories =
    upload.context?.taxonomies.find(
      (item) => item.taxonomy_id === upload.context?.default_taxonomy_id
    )?.categories ?? []
  return (
    <section aria-label="Transaction ledger" className="min-w-0 space-y-6">
      <Card className="min-w-0">
        <CardHeader>
          <CardTitle>Import transactions</CardTitle>
          <CardDescription>
            Upload a bank CSV to save transactions and tags. Your history stays
            on this server.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          {upload.contextError ? (
            <div className="space-y-2">
              <p role="alert" className="text-sm text-destructive">
                Could not load upload settings: {upload.contextError}
              </p>
              <Button variant="outline" onClick={upload.reloadContext}>
                Reload upload settings
              </Button>
            </div>
          ) : (
            !upload.context && <p role="status">Loading upload settings…</p>
          )}
          <form
            onSubmit={(event) => {
              event.preventDefault()
              void upload.submit()
            }}
            className="space-y-4"
            aria-busy={upload.busy}
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="min-w-0 space-y-2">
                <Label htmlFor="ledger-csv">CSV to import</Label>
                <Input
                  id="ledger-csv"
                  type="file"
                  accept=".csv,text/csv"
                  disabled={upload.busy}
                  onChange={(event) =>
                    upload.selectFile(event.target.files?.[0])
                  }
                  aria-describedby="ledger-file-hint"
                />
                <p
                  id="ledger-file-hint"
                  className="text-xs text-muted-foreground"
                >
                  Bank export with RAČUN, DATUM VALUTE, DOBRO/BREME, VALUTA,
                  NAMEN and UDELEŽENEC - NAZIV. Maximum 10 MB.
                </p>
              </div>
              <div className="min-w-0 space-y-2">
                <Label htmlFor="ledger-account">Import account</Label>
                <NativeSelect
                  id="ledger-account"
                  value={upload.accountId}
                  disabled={upload.busy || !upload.context}
                  onChange={(event) => upload.selectAccount(event.target.value)}
                  className="w-full"
                >
                  {upload.context?.accounts.map((account) => (
                    <NativeSelectOption key={account.id} value={account.id}>
                      {account.name}
                      {account.account_number
                        ? ` · ${account.account_number}`
                        : ""}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
                <p className="text-xs text-muted-foreground">
                  The CSV must belong to this account.
                </p>
              </div>
            </div>
            <div className="space-y-2">
              <Label htmlFor="ledger-ai" className="flex items-center gap-2">
                <Checkbox
                  id="ledger-ai"
                  checked={upload.classify}
                  onCheckedChange={upload.setClassify}
                  disabled={upload.busy}
                />
                Use AI for descriptions without a saved tag
              </Label>
              <p className="text-xs text-muted-foreground">
                Turn this off to use saved tags only. AI tagging uses up to 4
                requests per import or retry; your provider may charge for them.
              </p>
            </div>
            {categories.length > 0 && (
              <details className="rounded-md border p-3 text-sm">
                <summary className="cursor-pointer font-medium">
                  Tag categories ({categories.length})
                </summary>
                <ul className="mt-3 space-y-2 text-muted-foreground">
                  {categories.map((item) => (
                    <li key={item.id}>
                      <strong className="text-foreground">
                        {item.definition.name}
                      </strong>{" "}
                      — {item.definition.description}
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {upload.conflicts.length > 0 && (
              <DuplicateReview
                conflicts={upload.conflicts}
                decisions={upload.decisions}
                onDecision={(row, id) =>
                  upload.setDecisions((previous) => ({
                    ...previous,
                    [row]: id,
                  }))
                }
                candidates={upload.candidates}
                error={upload.candidateError}
                reload={() => {
                  void upload.loadCandidates(
                    upload.conflicts.flatMap((item) => item.transaction_ids)
                  )
                }}
                busy={upload.busy}
              />
            )}
            <Button
              type="submit"
              disabled={
                !upload.context || !upload.file || upload.busy || !upload.ready
              }
            >
              {upload.busy
                ? "Processing transactions…"
                : upload.conflicts.length
                  ? "Import with these choices"
                  : "Import CSV"}
            </Button>
          </form>
          {upload.notice && (
            <p role="status" className="text-sm">
              {upload.notice}
            </p>
          )}
          {upload.error && (
            <p role="alert" className="text-sm text-destructive">
              {upload.error}
            </p>
          )}
          {saved && (
            <section
              aria-labelledby="saved-import-heading"
              className="space-y-3 rounded-lg border bg-muted/30 p-4"
            >
              <h3 id="saved-import-heading" className="font-semibold">
                Latest saved import
              </h3>
              <p className="text-sm break-all">{saved.filename}</p>
              <p role="status" className="text-sm">
                {saved.status.row_count} transactions saved ·{" "}
                {saved.status.covered_count} tagged ·{" "}
                {saved.status.pending_count} awaiting tagging
              </p>
              <p className="text-xs text-muted-foreground">
                {saved.status.reviewed_count} reviewed ·{" "}
                {saved.status.unknown_count} Unknown or untagged. AI suggestions
                still need human review.
              </p>
              {saved.classification?.error && (
                <p role="alert" className="text-sm">
                  {saved.classification.error}
                </p>
              )}
              {saved.status.pending_count > 0 && (
                <p className="text-sm">
                  Your transactions are saved. You can continue tagging without
                  uploading again.
                </p>
              )}
              {saved.classification && (
                <p className="text-xs text-muted-foreground">
                  Last tagging attempt: {saved.classification.api_calls} AI
                  calls · {saved.classification.descriptions_sent} descriptions
                  sent · {saved.classification.input_tokens} input tokens ·{" "}
                  {saved.classification.output_tokens} output tokens · Estimated
                  cost:{" "}
                  {saved.classification.estimated_cost_usd === null
                    ? "unavailable"
                    : `$${saved.classification.estimated_cost_usd}`}
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  disabled={upload.busy}
                  onClick={() => {
                    void upload.refreshImport(null)
                  }}
                >
                  Check import status
                </Button>
                <Button
                  variant="outline"
                  disabled={upload.busy}
                  onClick={() => {
                    void upload.refreshImport(false)
                  }}
                >
                  Apply saved tags
                </Button>
                {saved.status.pending_count > 0 && (
                  <Button
                    disabled={upload.busy}
                    onClick={() => {
                      void upload.refreshImport(true)
                    }}
                  >
                    Continue AI tagging
                  </Button>
                )}
              </div>
            </section>
          )}
        </CardContent>
      </Card>
    </section>
  )
}
