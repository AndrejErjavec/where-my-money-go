import { useEffect, useRef, useState } from "react"
import { errorMessage } from "@/lib/api"
import {
  classifyLedgerImport,
  ledgerCandidates,
  ledgerContext,
  ledgerImportStatus,
  uploadLedger,
  type DuplicateDecision,
  type LedgerClassification,
  type LedgerContext,
  type LedgerImportStatus,
  type LedgerTransaction,
  type LedgerUpload,
} from "@/lib/ledger-api"

interface SavedImport {
  status: LedgerImportStatus
  classification: LedgerClassification | null
  filename: string
}
export function useLedgerUpload(onSaved: () => void) {
  const [context, setContext] = useState<LedgerContext>()
  const [contextError, setContextError] = useState("")
  const [contextVersion, setContextVersion] = useState(0)
  const [file, setFile] = useState<File>()
  const [accountId, setAccountId] = useState("")
  const [classify, setClassify] = useState(true)
  const [busy, setBusy] = useState(false)
  const inFlight = useRef(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [conflicts, setConflicts] = useState<
    LedgerUpload["imported"]["conflicts"]
  >([])
  const [decisions, setDecisions] = useState<Record<number, string | null>>({})
  const [candidates, setCandidates] = useState<LedgerTransaction[]>([])
  const [candidateError, setCandidateError] = useState("")
  const [saved, setSaved] = useState<SavedImport>()

  useEffect(() => {
    let active = true
    ledgerContext()
      .then((result) => {
        if (active) {
          setContext(result)
          setContextError("")
        }
      })
      .catch((reason: unknown) => {
        if (active) setContextError(errorMessage(reason))
      })
    return () => {
      active = false
    }
  }, [contextVersion])

  function selectFile(next: File | undefined) {
    setFile(next)
    setConflicts([])
    setDecisions({})
    setCandidates([])
    setCandidateError("")
    setError("")
    setNotice("")
  }
  function selectAccount(id: string) {
    setAccountId(id)
    setConflicts([])
    setDecisions({})
    setCandidates([])
  }
  async function loadCandidates(ids: string[]) {
    setCandidateError("")
    try {
      setCandidates(await ledgerCandidates(ids))
    } catch (reason) {
      setCandidateError(errorMessage(reason))
    }
  }
  const ready = conflicts.every((item) =>
    Object.hasOwn(decisions, item.row_number)
  )
  async function submit() {
    if (!file || !context || inFlight.current || !ready) return
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setError("Choose a CSV file.")
      return
    }
    if (file.size > 10 * 1024 * 1024) {
      setError("CSV may not exceed 10 MB.")
      return
    }
    inFlight.current = true
    setBusy(true)
    setError("")
    setNotice("")
    const links: DuplicateDecision[] = conflicts.map((item) => ({
      row_number: item.row_number,
      transaction_id: decisions[item.row_number],
    }))
    try {
      const result = await uploadLedger(file, {
        ...(accountId ? { account_id: accountId } : { detect_account: true }),
        taxonomy_id: context.default_taxonomy_id,
        classify,
        max_batches: 4,
        decisions: links,
      })
      if (result.imported.status === "needs_review") {
        setConflicts(result.imported.conflicts)
        // Preserve still-valid choices if another import changed the candidate set.
        setDecisions((previous) =>
          Object.fromEntries(
            result.imported.conflicts.flatMap((item) => {
              const value = previous[item.row_number]
              return value === null || item.transaction_ids.includes(value)
                ? [[item.row_number, value]]
                : []
            })
          )
        )
        await loadCandidates(
          result.imported.conflicts.flatMap((item) => item.transaction_ids)
        )
        setNotice(
          "Possible duplicates need your choice. No new transactions have been saved."
        )
      } else if (result.status) {
        setSaved({
          status: result.status,
          classification: result.classification,
          filename: file.name,
        })
        setConflicts([])
        setDecisions({})
        setNotice(
          (result.imported.already_imported
            ? "This CSV was already imported. No duplicate transactions were added."
            : `Saved ${result.imported.inserted_count} new transactions; linked ${result.imported.reused_count} existing transactions.` +
                (result.imported.skipped_deleted_count > 0
                  ? ` Left out ${result.imported.skipped_deleted_count} you deleted earlier.`
                  : "")) +
            (result.imported.account_created
              ? " A new account was created from the file's account number."
              : "")
        )
        if (result.imported.account_created) setContextVersion((n) => n + 1)
        onSaved()
      } else {
        throw new Error(
          "The upload returned no saved import status. Keep the CSV and retry."
        )
      }
    } catch (reason) {
      setError(
        `${errorMessage(reason)} Your file and duplicate choices have been kept. If the connection failed, retry the same CSV to check whether it was saved.`
      )
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }
  async function refreshImport(useAI: boolean | null) {
    if (!saved || inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setError("")
    setNotice("")
    try {
      if (useAI === null) {
        const status = await ledgerImportStatus(
          saved.status.id,
          saved.status.taxonomy_id
        )
        setSaved({ ...saved, status })
      } else {
        const result = await classifyLedgerImport(saved.status.id, {
          taxonomy_id: saved.status.taxonomy_id,
          classify: useAI,
          max_batches: 4,
        })
        setSaved({ ...saved, ...result })
        onSaved()
      }
    } catch (reason) {
      setError(`${errorMessage(reason)} The saved import can be retried.`)
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }
  return {
    context,
    contextError,
    reloadContext: () => setContextVersion((n) => n + 1),
    file,
    selectFile,
    accountId,
    selectAccount,
    classify,
    setClassify,
    busy,
    error,
    notice,
    conflicts,
    decisions,
    setDecisions,
    candidates,
    candidateError,
    loadCandidates,
    ready,
    saved,
    submit,
    refreshImport,
  }
}
