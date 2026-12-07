import { useId, type ReactNode } from "react"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { SelectField } from "@/components/ui/select-field"
import type { TransactionSort } from "@/lib/ledger-api"

export const transactionSortOptions = [
  { value: "date_desc", label: "Date: newest first" },
  { value: "date_asc", label: "Date: oldest first" },
  { value: "amount_desc", label: "Amount: highest first" },
  { value: "amount_asc", label: "Amount: lowest first" },
] as const satisfies readonly { value: TransactionSort; label: string }[]

export function TransactionFilters<S extends string>({
  search,
  sort,
  sortOptions,
  direction,
  hideType = false,
  extra,
  onSearch,
  onSort,
  onDirection,
}: {
  search: string
  sort: S
  sortOptions: readonly { value: S; label: string }[]
  direction?: "income" | "expense"
  hideType?: boolean
  // Additional control rendered after the type selector, in the same row.
  extra?: ReactNode
  onSearch: (value: string) => void
  onSort: (value: S) => void
  onDirection?: (value: "income" | "expense" | undefined) => void
}) {
  const id = useId()
  return (
    <div
      className={`grid min-w-0 gap-3 ${hideType ? "sm:grid-cols-2" : extra ? "sm:grid-cols-2 lg:grid-cols-4" : "sm:grid-cols-3"}`}
    >
      <div className="min-w-0 space-y-2">
        <Label htmlFor={`${id}-search`}>Search transactions</Label>
        <Input
          id={`${id}-search`}
          type="search"
          maxLength={200}
          placeholder="Name, description or counterparty"
          value={search}
          onChange={(event) => onSearch(event.target.value)}
        />
      </div>
      <div className="min-w-0 space-y-2">
        <Label htmlFor={`${id}-sort`}>Sort transactions</Label>
        <SelectField
          id={`${id}-sort`}
          className="w-full"
          value={sort}
          options={sortOptions}
          onValueChange={(value) => {
            const selected = sortOptions.find(
              (option) => option.value === value
            )
            if (selected) onSort(selected.value)
          }}
        />
      </div>
      {!hideType && (
        <div className="min-w-0 space-y-2">
          <Label htmlFor={`${id}-type`}>Transaction type</Label>
          <SelectField
            id={`${id}-type`}
            className="w-full"
            value={direction ?? ""}
            options={[
              { value: "", label: "All types" },
              { value: "expense", label: "Expense" },
              { value: "income", label: "Income" },
            ]}
            onValueChange={(value) =>
              onDirection?.(
                value === "income" || value === "expense" ? value : undefined
              )
            }
          />
        </div>
      )}
      {extra}
    </div>
  )
}
