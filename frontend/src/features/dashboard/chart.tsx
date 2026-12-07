import { CaretDownIcon } from "@phosphor-icons/react"
import type { LedgerDashboard } from "@/lib/ledger-api"
import { useCategoryColors } from "@/features/categories/category-colors"

export type Category = LedgerDashboard["categories"][number]
function cents(amount: string) {
  return BigInt(amount.replace(".", ""))
}

export function CategoryChart({
  title,
  categories,
  amount,
  currency,
  onSelect,
}: {
  title: string
  categories: Category[]
  amount: string
  currency: string
  onSelect: (category: Category) => void
}) {
  const { colorOf } = useCategoryColors()
  const ordered = [...categories].sort((left, right) => {
    const a = cents(left.amount)
    const b = cents(right.amount)
    return a === b
      ? left.category_name.localeCompare(right.category_name, "en")
      : a > b
        ? -1
        : 1
  })
  const top = ordered.slice(0, 6)
  const others = ordered.slice(6)
  const total = categories.reduce(
    (sum, category) => sum + cents(category.amount),
    0n
  )
  const direction = title === "Income" ? "income" : "expense"
  const count = categories.reduce((sum, category) => sum + category.count, 0)
  // Only dimensionless drawing ratios become numbers; financial values remain exact.
  const share = (value: string) =>
    total === 0n ? 0 : Number((cents(value) * 10000n) / total) / 100
  function categoryContent(category: Category) {
    return (
      <>
        <span
          aria-hidden="true"
          className={`size-2.5 rounded-full ${category.category_id === null ? "category-hatch" : ""}`}
          style={{
            backgroundColor:
              category.category_id === null
                ? undefined
                : colorOf(category.category_name),
          }}
        />
        <span className="min-w-0 text-[13px] font-semibold break-words">
          {category.category_name}
          <span aria-hidden="true" className="category-mini-track">
            <span
              style={{
                width: `${share(category.amount)}%`,
                backgroundColor: colorOf(category.category_name),
              }}
            />
          </span>
        </span>
        <span className="text-right text-[13px] font-semibold tabular-nums">
          {category.amount} EUR{" "}
          <span className="block text-xs font-normal text-muted-foreground">
            {category.count} transactions
          </span>
        </span>
      </>
    )
  }
  return (
    <section
      className="min-w-0 space-y-5 p-6"
      aria-label={`${title} by category`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="direction-chip" data-direction={direction}>
          <span aria-hidden="true">{direction === "income" ? "↙" : "↗"}</span>{" "}
          Total {title.toLowerCase()}
        </span>
        <span className="text-xs text-muted-foreground">
          {count} transactions · {categories.length} categories
        </span>
      </div>
      <p className="hero-amount" aria-label={`Total ${title.toLowerCase()}`}>
        {amount}{" "}
        <span className="text-base font-semibold text-muted-foreground">
          {currency}
        </span>
      </p>
      {total === 0n ? (
        <div className="rounded-lg border border-dashed p-5 text-sm text-muted-foreground">
          No {title.toLowerCase()} in this selection.
        </div>
      ) : (
        <div
          className="category-band"
          role="group"
          aria-label={`${title} category band`}
        >
          {ordered.map((category) => (
            <button
              key={category.category_id ?? "untagged"}
              className={
                category.category_id === null ? "category-hatch" : undefined
              }
              style={{
                flexGrow: share(category.amount),
                flexBasis: 0,
                backgroundColor:
                  category.category_id === null
                    ? undefined
                    : colorOf(category.category_name),
              }}
              aria-label={`${title}: ${category.category_name}, ${category.amount} EUR`}
              onClick={() => onSelect(category)}
              title={`${category.category_name}: ${category.amount} EUR`}
            />
          ))}
        </div>
      )}
      <ul className="space-y-1" aria-label={`${title} category amounts`}>
        {top.map((category) => (
          <li key={category.category_id ?? "untagged"}>
            <button
              className="category-row"
              onClick={() => onSelect(category)}
              aria-label={`Filter by ${category.category_name} from ${title.toLowerCase()}`}
            >
              {categoryContent(category)}
            </button>
          </li>
        ))}
      </ul>
      {others.length > 0 && (
        <details className="group border-t pt-3">
          <summary
            className="flex min-h-10 cursor-pointer items-center justify-between gap-2 text-[13px] font-semibold text-muted-foreground"
            aria-label={`Other ${title.toLowerCase()} categories (${others.length})`}
          >
            Other categories ({others.length})
            <CaretDownIcon
              aria-hidden="true"
              className="size-4 transition-transform group-open:rotate-180"
            />
          </summary>
          <ul
            className="mt-2 space-y-1"
            aria-label={`Other ${title.toLowerCase()} categories`}
          >
            {others.map((category) => (
              <li key={category.category_id ?? "untagged"}>
                <button
                  className="category-row"
                  aria-label={`Filter by ${category.category_name} from ${title.toLowerCase()}`}
                  onClick={() => onSelect(category)}
                >
                  {categoryContent(category)}
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}
