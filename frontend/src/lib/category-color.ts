// Presentation only: stable category colors never influence financial matching.
const palette = [
  "#5b3df5",
  "#22a06b",
  "#ff6b4a",
  "#f5b32e",
  "#e64b9a",
  "#3b9eff",
  "#14b8a6",
  "#6b6584",
]
const named: Record<string, string> = {
  Housing: "#5b3df5",
  Groceries: "#22a06b",
  Restaurants: "#ff6b4a",
  "Car / fuel": "#f5b32e",
  "Subscriptions / digital": "#e64b9a",
  "Phone / internet": "#3b9eff",
  Income: "#14b8a6",
  "Reimbursements / refunds": "#3b9eff",
  "Gifts / interest": "#f5b32e",
  Unknown: "#6b6584",
  Transfers: "#6b6584",
  Untagged: "#8e88a6",
}
export function categoryColor(name: string): string {
  if (Object.hasOwn(named, name)) return named[name]
  let hash = 0
  for (const char of name) hash = (hash * 31 + (char.codePointAt(0) ?? 0)) >>> 0
  return palette[hash % palette.length]
}
