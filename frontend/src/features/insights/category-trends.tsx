import { useState } from "react"
import { Button } from "@/components/ui/button"
import { useCategoryColors } from "@/features/categories/category-colors"
import type { LedgerInsights } from "@/lib/ledger-api"
import type { OpenTransactions } from "./drill-down"
import { Section } from "./section"
import { cents, fromCents, monthLabel, monthRange } from "./values"

const SHOWN = 6

export function CategoryTrends({
  months,
  categories,
  onOpen,
}: {
  months: LedgerInsights["months"]
  categories: LedgerInsights["categories"]
  onOpen: OpenTransactions
}) {
  const { colorOf } = useCategoryColors()
  const [all, setAll] = useState(false)
  if (!categories.length) return null
  return (
    <Section
      title="Category trends"
      description="Monthly spending per category, largest first. Each chart has its own scale."
    >
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {(all ? categories : categories.slice(0, SHOWN)).map((category) => {
          const peak = category.amounts.reduce(
            (most, amount) => (cents(amount) > most ? cents(amount) : most),
            0n
          )
          const untagged = category.category_id === null
          return (
            <div
              key={category.category_id ?? "untagged"}
              className="min-w-0 rounded-lg border p-3"
              role="group"
              aria-label={`${category.category_name} trend`}
            >
              <div className="flex items-center gap-2 text-[13px] font-semibold">
                <span
                  aria-hidden="true"
                  className={`size-2.5 shrink-0 rounded-full ${untagged ? "category-hatch" : ""}`}
                  style={{
                    backgroundColor: untagged
                      ? undefined
                      : colorOf(category.category_name),
                  }}
                />
                <span className="min-w-0 flex-1 break-words">
                  {category.category_name}
                </span>
                <span className="tabular-nums">{category.total} EUR</span>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                Highest month {fromCents(peak)} EUR
              </p>
              <div className="insight-mini">
                {category.amounts.map((amount, index) => {
                  const month = months[index]
                  const label = `${category.category_name}, ${monthLabel(month.month)}: ${amount} EUR${month.partial ? " (partial month)" : ""}`
                  return (
                    <button
                      key={month.month}
                      type="button"
                      className="insight-column"
                      data-partial={month.partial}
                      aria-label={label}
                      title={label}
                      onClick={() =>
                        onOpen(
                          {
                            ...monthRange(month.month),
                            direction: "expense",
                            category_id: category.category_id ?? undefined,
                            untagged,
                          },
                          `${category.category_name}, ${monthLabel(month.month)}`
                        )
                      }
                    >
                      <span
                        className={`insight-bar ${untagged ? "category-hatch" : ""}`}
                        style={{
                          bottom: 0,
                          height: `${peak ? Number((cents(amount) * 1000n) / peak) / 10 : 0}%`,
                          backgroundColor: untagged
                            ? undefined
                            : colorOf(category.category_name),
                        }}
                      />
                    </button>
                  )
                })}
              </div>
              <div
                aria-hidden="true"
                className="flex justify-between text-[11px] text-muted-foreground"
              >
                <span>{monthLabel(months[0].month, true)}</span>
                {months.length > 1 && (
                  <span>
                    {monthLabel(months[months.length - 1].month, true)}
                  </span>
                )}
              </div>
            </div>
          )
        })}
      </div>
      {categories.length > SHOWN && (
        <Button variant="outline" onClick={() => setAll(!all)}>
          {all
            ? "Show fewer categories"
            : `Show all ${categories.length} categories`}
        </Button>
      )}
    </Section>
  )
}
