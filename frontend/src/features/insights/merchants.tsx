import type { LedgerInsights } from "@/lib/ledger-api"
import type { OpenTransactions } from "./drill-down"
import { Section } from "./section"
import { cents, monthRange } from "./values"

export function Merchants({
  data,
  onOpen,
}: {
  data: LedgerInsights
  onOpen: OpenTransactions
}) {
  const { merchants, months } = data
  const most = merchants.length ? cents(merchants[0].amount) : 0n
  // The same days the ranking covers.
  const range = months.length
    ? {
        date_from: monthRange(months[0].month).date_from,
        date_to: monthRange(months[months.length - 1].month).date_to,
      }
    : {}
  return (
    <Section
      title="Top merchants"
      description="Who received the most in these months. Spellings that differ are listed separately."
    >
      {merchants.length === 0 && (
        <p className="text-sm text-muted-foreground">
          No named merchants in these months.
        </p>
      )}
      <ol className="space-y-1" aria-label="Merchants by amount">
        {merchants.map((merchant) => (
          <li key={merchant.name}>
            <button
              type="button"
              className="insight-merchant-row"
              aria-label={`Show payments to ${merchant.name}`}
              onClick={() =>
                onOpen(
                  {
                    ...range,
                    direction: "expense",
                    counterparty: merchant.name,
                  },
                  merchant.name
                )
              }
            >
              <span className="min-w-0 text-[13px] font-semibold break-words">
                {merchant.name}
                <span className="category-mini-track" aria-hidden="true">
                  <span
                    className="bg-primary"
                    style={{
                      width: `${most ? Number((cents(merchant.amount) * 1000n) / most) / 10 : 0}%`,
                    }}
                  />
                </span>
              </span>
              <span className="text-right text-[13px] font-semibold tabular-nums">
                {merchant.amount} EUR
                <span className="block text-xs font-normal text-muted-foreground">
                  {merchant.count} payment{merchant.count === 1 ? "" : "s"} ·
                  avg {merchant.average}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ol>
      {data.unattributed_count > 0 && (
        <p className="text-xs text-muted-foreground">
          Not ranked: {data.unattributed_amount} EUR in{" "}
          {data.unattributed_count} payment
          {data.unattributed_count === 1 ? "" : "s"} with no merchant name or
          only “POS terminal”.
        </p>
      )}
    </Section>
  )
}
