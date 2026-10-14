function key(value: string) {
  return value
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .trim()
    .replace(/\s+/g, " ")
    .replace(/\s*\/\s*/g, "/")
    .toLocaleLowerCase("en-US")
}
export function canonicalCategory(value: string, categories: string[]) {
  const matches = categories.filter((category) => key(category) === key(value))
  return matches.length === 1 ? matches[0] : null
}
export function validateDrafts<T extends { category: string }>(
  drafts: Iterable<T>,
  categories: string[]
) {
  const updates: T[] = [],
    invalid: T[] = []
  for (const draft of drafts) {
    const category = canonicalCategory(draft.category, categories)
    if (category === null) invalid.push(draft)
    else updates.push({ ...draft, category })
  }
  return { updates, invalid }
}
