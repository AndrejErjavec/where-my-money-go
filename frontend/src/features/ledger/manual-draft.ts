export interface ManualDraft {
  id: string
  accountId: string
  date: string
  direction: "income" | "expense"
  amount: string
  namen: string
  counterparty: string
  categoryId: string
  transfer: boolean
}

// randomUUID needs a secure context; this also works over plain HTTP.
function newId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0")
  ).join("")
}

export function emptyDraft(): ManualDraft {
  return {
    id: newId(),
    accountId: "",
    date: "",
    direction: "expense",
    amount: "",
    namen: "",
    counterparty: "",
    categoryId: "",
    transfer: false,
  }
}

/** A positive decimal string, accepting a decimal comma; null when invalid. */
export function normalizeAmount(value: string): string | null {
  const amount = value.trim().replace(",", ".")
  return /^\d{1,13}(\.\d{1,2})?$/.test(amount) && /[1-9]/.test(amount)
    ? amount
    : null
}
