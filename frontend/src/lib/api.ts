export interface Group {
  id: string
  namen: string
  type: string
  recipient: string
  category: string
  revision: number
  reviewed: boolean
  needs_review: boolean
  inconsistent: boolean
  count: number
  source: string
  examples: {
    filename: string
    row_index: number
    namen: string
    imported_tag: string
  }[]
}
export interface ReviewState {
  entries: Group[]
  categories: string[]
  imports: { id: string; filename: string; row_count: number }[]
  needs_review_count: number
  inconsistent_count: number
  unresolved_transactions: number
}
export interface Draft {
  id: string
  category: string
  revision: number
  reviewed: boolean
  count: number
  namen: string
}
export async function checked(response: Response) {
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw new Error(
      typeof error?.detail === "string"
        ? error.detail
        : `Request failed (${response.status}).`
    )
  }
  return response
}
export async function api<T>(url: string, init?: RequestInit): Promise<T> {
  return (await checked(await fetch(url, init))).json()
}
export function post(body?: unknown): RequestInit {
  return {
    method: "POST",
    ...(body === undefined
      ? {}
      : {
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }),
  }
}
export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong."
}
export async function download(response: Response, fallback: string) {
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement("a")
  link.href = url
  link.download =
    response.headers
      .get("content-disposition")
      ?.match(/filename="([^"]+)"/)?.[1] ?? fallback
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
