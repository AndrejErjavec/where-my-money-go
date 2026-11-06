import assert from "node:assert/strict"
import test from "node:test"
import {
  parseAcceptPreview,
  parseLedgerReview,
  saveLedgerReview,
  ledgerReviewGroups,
  ledgerCategoryContext,
} from "../src/lib/ledger-api.ts"

const response = {
  entries: [
    {
      id: "group",
      namen: "Synthetic",
      direction: "expense",
      counterparty: null,
      category: null,
      transfer: null,
      reviewed: false,
      needs_review: true,
      accepted_from_ai: false,
      count: 2,
      revision: "revision",
    },
  ],
  total: 1,
  limit: 50,
  offset: 0,
  categories: ["Unknown"],
  taxonomy_version: "version",
  accounts: [],
}
test("transaction category context returns a validated complete matching group", async (t) => {
  t.mock.method(globalThis, "fetch", async (url: string) => {
    assert.equal(
      url,
      "/api/ledger/transactions/transaction%2Fid/category-context"
    )
    return new Response(
      JSON.stringify({
        group: response.entries[0],
        categories: response.categories,
        taxonomy_version: response.taxonomy_version,
      })
    )
  })
  const context = await ledgerCategoryContext("transaction/id")
  assert.equal(context.group.count, 2)
  assert.equal(context.group.revision, "revision")
  assert.equal(context.taxonomy_version, "version")
  assert.deepEqual(context.categories, ["Unknown"])
})
test("ledger review keeps mixed states separate and validates external fields", () => {
  const group = parseLedgerReview(response).entries[0]
  assert.equal(group.transfer, null)
  assert.equal(group.category, null)
  for (const invalid of [
    { transfer: "true" },
    { count: -1 },
    { category: 123 },
    { direction: "transfer" },
  ]) {
    assert.throws(() =>
      parseLedgerReview({
        ...response,
        entries: [{ ...response.entries[0], ...invalid }],
      })
    )
  }
})
test("review saves reusable category and explicit transfer changes with scope tokens", async (t) => {
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    assert.equal(url, "/api/ledger/review/changes")
    assert.equal(init.method, "POST")
    assert.equal(
      init.body,
      JSON.stringify({
        taxonomy_version: "version",
        edits: [
          {
            id: "group",
            revision: "revision",
            category: "Unknown",
            transfer: true,
          },
        ],
      })
    )
    return new Response(JSON.stringify({ batch_id: "batch", saved: 1 }))
  })
  assert.equal(
    (
      await saveLedgerReview("version", [
        {
          id: "group",
          revision: "revision",
          category: "Unknown",
          transfer: true,
        },
      ])
    ).saved,
    1
  )
})
test("review filters are server-side and failures are surfaced", async (t) => {
  t.mock.method(globalThis, "fetch", async (url: string) => {
    const q = new URL(url, "http://local.invalid").searchParams
    assert.equal(q.get("search"), "Živila")
    assert.equal(q.get("date_from"), "2026-04-01")
    assert.equal(q.get("account_id"), "default")
    assert.equal(q.get("offset"), "50")
    return new Response(JSON.stringify({ detail: "Synthetic conflict" }), {
      status: 409,
    })
  })
  await assert.rejects(
    ledgerReviewGroups({
      search: "Živila",
      date_from: "2026-04-01",
      account_id: "default",
      offset: 50,
    }),
    /Synthetic conflict/
  )
})

test("accept preview validates counts and the server digest", () => {
  const preview = {
    groups: 1,
    transactions: 3,
    left_for_review: 0,
    digest: "a".repeat(64),
    taxonomy_version: "v1",
    categories: [{ category: "Bank fees", groups: 1, transactions: 3 }],
  }
  assert.equal(parseAcceptPreview(preview).categories[0].category, "Bank fees")
  for (const change of [
    { groups: -1 },
    { digest: 7 },
    { categories: [{ category: "Bank fees", groups: "1", transactions: 3 }] },
  ]) {
    assert.throws(() => parseAcceptPreview({ ...preview, ...change }))
  }
})

test("review tagging carries explicit scope and validates provider diagnostics", async (t) => {
  const { classifyLedgerReview, parseReviewTagging } =
    await import("../src/lib/ledger-api.ts")
  const payload = {
    selected_count: 2,
    pending_count: 0,
    classification: {
      status: "completed",
      api_calls: 1,
      input_tokens: 10,
      output_tokens: 5,
      descriptions_sent: 1,
      estimated_cost_usd: "0.00",
      error: null,
      provider_responses: [
        {
          status: "success",
          model: "synthetic-model",
          response_id: "resp_test",
          request_id: "req_test",
          http_status: null,
          error_type: null,
          error: null,
          items: [{ id: "0", namen: "Synthetic", category: "Food" }],
        },
      ],
    },
  }
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    assert.equal(url, "/api/ledger/review/classify")
    assert.equal(init.method, "POST")
    assert.deepEqual(JSON.parse(String(init.body)), {
      taxonomy_version: "version",
      group_ids: ["group"],
      max_batches: 4,
    })
    return new Response(JSON.stringify(payload))
  })
  const result = await classifyLedgerReview("version", ["group"])
  assert.equal(
    result.classification.provider_responses[0].request_id,
    "req_test"
  )
  assert.equal(
    result.classification.provider_responses[0].items[0].category,
    "Food"
  )
  for (const change of [
    { status: "invalid" },
    { items: [{ id: "0", namen: "Synthetic", category: 7 }] },
  ]) {
    assert.throws(() =>
      parseReviewTagging({
        ...payload,
        classification: {
          ...payload.classification,
          provider_responses: [
            { ...payload.classification.provider_responses[0], ...change },
          ],
        },
      })
    )
  }
  assert.throws(() => parseReviewTagging({ ...payload, classification: null }))
  assert.throws(() => parseReviewTagging({ ...payload, pending_count: -1 }))
})
