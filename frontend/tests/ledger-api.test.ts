import assert from "node:assert/strict"
import test from "node:test"
import {
  classifyLedgerImport,
  ledgerHistory,
  ledgerCandidates,
  parseHistory,
  parseUpload,
  uploadLedger,
  renameLedgerTransaction,
} from "../src/lib/ledger-api.ts"

const conflict = {
  imported: {
    status: "needs_review",
    import_id: null,
    row_count: 2,
    inserted_count: 0,
    reused_count: 0,
    already_imported: false,
    account_id: "default",
    account_created: false,
    conflicts: [{ row_number: 2, transaction_ids: ["existing"] }],
  },
  status: null,
  classification: null,
}
const row = {
  id: "transaction",
  account_id: "default",
  account_number: "TEST-ACCOUNT",
  transaction_date: "2026-04-24",
  booking_date: null,
  direction: "expense",
  amount: "123456789012345.67",
  currency: "EUR",
  namen: "Synthetic purchase",
  counterparty: null,
  tag_stale: true,
  tag: null,
}

test("transaction names are additive and rename requests carry revisions and explicit reset", async (t) => {
  const legacy = { entries: [row], total: 1, limit: 50, offset: 0 }
  assert.equal(parseHistory(legacy).entries[0].display_name, null)
  assert.equal(parseHistory(legacy).entries[0].name_revision, 0)
  const renamed = { ...row, display_name: "Weekly groceries", name_revision: 3 }
  assert.equal(
    parseHistory({ ...legacy, entries: [renamed] }).entries[0].display_name,
    "Weekly groceries"
  )
  for (const invalid of [
    { display_name: 1 },
    { name_revision: -1 },
    { name_revision: "3" },
  ]) {
    assert.throws(() =>
      parseHistory({ ...legacy, entries: [{ ...renamed, ...invalid }] })
    )
  }
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    assert.equal(url, "/api/ledger/transactions/transaction%2Fid/name")
    assert.equal(init.method, "PUT")
    assert.equal(typeof init.body, "string")
    const payload: unknown = JSON.parse(String(init.body))
    assert.deepEqual(payload, { display_name: null, expected_revision: 3 })
    return new Response(
      JSON.stringify({
        transaction_id: "transaction/id",
        display_name: null,
        name_revision: 4,
      })
    )
  })
  assert.deepEqual(await renameLedgerTransaction("transaction/id", null, 3), {
    transaction_id: "transaction/id",
    display_name: null,
    name_revision: 4,
  })
})

test("history preserves decimal strings and rejects numeric amounts or unknown domain states", () => {
  const response = { entries: [row], total: 1, limit: 50, offset: 0 }
  assert.equal(parseHistory(response).entries[0].amount, "123456789012345.67")
  assert.equal(
    parseHistory({ ...response, entries: [{ ...row, amount: "-0.29" }] })
      .entries[0].amount,
    "-0.29"
  )
  assert.throws(() =>
    parseHistory({ ...response, entries: [{ ...row, amount: 1.25 }] })
  )
  assert.throws(() =>
    parseHistory({ ...response, entries: [{ ...row, direction: "transfer" }] })
  )
  assert.throws(() => parseHistory({ ...response, total: -1 }))
  assert.throws(() =>
    parseUpload({
      ...conflict,
      imported: {
        ...conflict.imported,
        conflicts: [{ row_number: "2", transaction_ids: ["existing"] }],
      },
    })
  )
})

test("duplicate review is returned as data and explicit decisions travel with the retained file", async (t) => {
  const file = new File(["synthetic CSV"], "synthetic.csv", {
    type: "text/csv",
  })
  let attempts = 0
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    attempts += 1
    assert.equal(url, "/api/ledger/imports")
    assert.equal(init.method, "POST")
    assert.ok(init.body instanceof FormData)
    const uploaded = init.body.get("file")
    assert.ok(uploaded instanceof File)
    assert.equal(uploaded.name, "synthetic.csv")
    assert.equal(init.headers, undefined) // Browser supplies the multipart boundary.
    if (attempts === 2) {
      assert.equal(
        init.body.get("decisions"),
        '[{"row_number":2,"transaction_id":null}]'
      )
      assert.equal(init.body.get("classify"), "false")
    }
    return new Response(JSON.stringify(conflict), { status: 409 })
  })
  const result = await uploadLedger(file)
  assert.equal(result.imported.status, "needs_review")
  assert.equal(result.imported.conflicts[0].transaction_ids[0], "existing")
  await uploadLedger(file, {
    decisions: [{ row_number: 2, transaction_id: null }],
    classify: false,
  })
  assert.equal(attempts, 2)
})

test("failed saves report server errors and retry uses the stored import ID without uploading again", async (t) => {
  const requests: { url: string; init?: RequestInit }[] = []
  t.mock.method(
    globalThis,
    "fetch",
    async (url: string, init?: RequestInit) => {
      requests.push({ url, init })
      return new Response(JSON.stringify({ detail: "Storage unavailable" }), {
        status: 503,
      })
    }
  )
  await assert.rejects(
    classifyLedgerImport("import/id", { max_batches: 1, classify: false }),
    /Storage unavailable/
  )
  assert.equal(requests[0].url, "/api/ledger/imports/import%2Fid/classify")
  assert.equal(requests[0].init?.body, '{"max_batches":1,"classify":false}')
  await assert.rejects(
    ledgerHistory({
      date_from: "2026-04-01",
      limit: 10,
      offset: 20,
      direction: "expense",
    }),
    /Storage unavailable/
  )
  assert.match(
    requests[1].url,
    /date_from=2026-04-01&limit=10&offset=20&direction=expense/
  )
  assert.equal(requests.length, 2)
})

test("candidate lookup deduplicates IDs and uses bounded owner-scoped history pages", async (t) => {
  const requests: URL[] = []
  t.mock.method(globalThis, "fetch", async (url: string) => {
    const parsed = new URL(url, "http://local.invalid")
    requests.push(parsed)
    const ids = parsed.searchParams.getAll("transaction_id")
    return new Response(
      JSON.stringify({
        entries: ids.map((id) => ({ ...row, id })),
        total: ids.length,
        limit: 100,
        offset: 0,
      })
    )
  })
  const ids = Array.from({ length: 101 }, (_, index) => `id-${index}`)
  const entries = await ledgerCandidates([...ids, ids[0]])
  assert.equal(entries.length, 101)
  assert.deepEqual(
    requests.map((url) => url.searchParams.getAll("transaction_id").length),
    [100, 1]
  )
  assert.equal(requests[0].searchParams.get("limit"), "100")
  assert.deepEqual(
    entries.map((entry) => entry.id),
    ids
  )
})

test("history filters and group member search/sort travel to the server", async (t) => {
  const { ledgerHistory, ledgerReviewMembers } =
    await import("../src/lib/ledger-api.ts")
  const urls: URL[] = []
  t.mock.method(globalThis, "fetch", async (url: string) => {
    urls.push(new URL(url, "http://local.invalid"))
    return new Response(
      JSON.stringify({ entries: [], total: 0, limit: 25, offset: 0 })
    )
  })
  await ledgerHistory({
    search: "Živila 100%_",
    sort: "amount_asc",
    direction: "expense",
    offset: 25,
  })
  assert.equal(urls[0].pathname, "/api/ledger/transactions")
  assert.equal(urls[0].searchParams.get("search"), "Živila 100%_")
  assert.equal(urls[0].searchParams.get("sort"), "amount_asc")
  assert.equal(urls[0].searchParams.get("direction"), "expense")
  assert.equal(urls[0].searchParams.get("offset"), "25")
  await ledgerReviewMembers("group/id", 0, {
    search: "Weekly",
    sort: "date_asc",
  })
  assert.equal(
    urls[1].pathname,
    "/api/ledger/review/groups/group%2Fid/transactions"
  )
  assert.equal(urls[1].searchParams.get("search"), "Weekly")
  assert.equal(urls[1].searchParams.get("sort"), "date_asc")
  assert.equal(urls[1].searchParams.has("direction"), false)
})

test("returns are additive: older responses count in full and new amounts stay decimal strings", () => {
  const legacy = { entries: [row], total: 1, limit: 50, offset: 0 }
  const before = parseHistory(legacy).entries[0]
  assert.equal(before.returned_amount, "0.00")
  assert.equal(before.net_amount, row.amount)
  assert.equal(before.returns_revision, 0)
  const returned = {
    ...row,
    returned_amount: "0.67",
    net_amount: "123456789012345.00",
    returns_revision: 1,
  }
  assert.equal(
    parseHistory({ ...legacy, entries: [returned] }).entries[0].net_amount,
    "123456789012345.00"
  )
  for (const invalid of [
    { returned_amount: "-1.00" },
    { net_amount: 70 },
    { returns_revision: -1 },
  ]) {
    assert.throws(() =>
      parseHistory({ ...legacy, entries: [{ ...returned, ...invalid }] })
    )
  }
})
