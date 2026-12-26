import { useEffect, useRef } from "react"
import type { LedgerInsights } from "@/lib/ledger-api"
import type { OpenTransactions } from "./drill-down"
import { Section } from "./section"
import { axisTicks, monthLabel, monthRange, tickLabel } from "./values"

type Month = LedgerInsights["months"][number]

function note(month: Month) {
  if (!month.has_data) return " (nothing imported)"
  return month.partial ? " (partial month)" : ""
}

export function CashFlow({
  months,
  onOpen,
}: {
  months: Month[]
  onOpen: OpenTransactions
}) {
  // Narrow screens scroll the chart; start at the newest month.
  const scroller = useRef<HTMLDivElement>(null)
  const latest = months.at(-1)?.month
  useEffect(() => {
    const node = scroller.current
    if (node) node.scrollLeft = node.scrollWidth
  }, [latest, months.length])
  const values = months.flatMap((item) => [
    Number(item.income),
    Number(item.expenses),
    Number(item.net),
  ])
  const ticks = axisTicks(Math.min(...values), Math.max(...values))
  const low = ticks[0]
  const span = ticks[ticks.length - 1] - low
  const position = (value: number) => ((value - low) / span) * 100
  // The net line breaks over months with nothing imported.
  const lines: string[][] = [[]]
  months.forEach((item, index) => {
    if (!item.has_data) lines.push([])
    else
      lines[lines.length - 1].push(
        `${index + 0.5},${100 - position(Number(item.net))}`
      )
  })
  return (
    <Section
      title="Cash flow"
      description="Income, expenses and what was left each month. Select a bar to see its transactions."
    >
      <ul className="insight-legend" aria-label="Chart key">
        <li>
          <span className="insight-key" data-series="income" /> Income
        </li>
        <li>
          <span className="insight-key" data-series="expense" /> Expenses
        </li>
        <li>
          <span className="insight-key" data-series="net" /> Net
        </li>
        <li>
          <span className="insight-key" data-series="partial" /> Faded: partial
          month
        </li>
      </ul>
      <div className="insight-chart">
        <div className="insight-axis" aria-hidden="true">
          {ticks.map((tick) => (
            <span key={tick} style={{ bottom: `${position(tick)}%` }}>
              {tickLabel(tick)}
            </span>
          ))}
        </div>
        <div className="insight-scroll" ref={scroller}>
          <div style={{ minWidth: `${months.length * 44}px` }}>
            <div className="insight-plot">
              {ticks.map((tick) => (
                <span
                  key={tick}
                  className="insight-gridline"
                  data-zero={tick === 0}
                  style={{ bottom: `${position(tick)}%` }}
                />
              ))}
              {months.map((item, index) => (
                <div
                  key={item.month}
                  className="insight-slot"
                  data-partial={item.partial}
                >
                  {(["income", "expense"] as const).map((direction) => {
                    const amount =
                      direction === "income" ? item.income : item.expenses
                    return (
                      <button
                        key={direction}
                        type="button"
                        className="insight-column"
                        aria-label={`${direction === "income" ? "Income" : "Expenses"} in ${monthLabel(item.month)}: ${amount} EUR${note(item)}`}
                        onClick={() =>
                          onOpen(
                            { ...monthRange(item.month), direction },
                            monthLabel(item.month)
                          )
                        }
                      >
                        <span
                          className="insight-bar"
                          data-series={direction}
                          style={{
                            bottom: `${position(0)}%`,
                            height: `${position(Number(amount)) - position(0)}%`,
                          }}
                        />
                      </button>
                    )
                  })}
                  <span
                    className="insight-tooltip"
                    data-edge={
                      index < 2
                        ? "start"
                        : index > months.length - 3
                          ? "end"
                          : undefined
                    }
                    aria-hidden="true"
                  >
                    <strong>
                      {monthLabel(item.month)}
                      {note(item)}
                    </strong>
                    <span>Income {item.income} EUR</span>
                    <span>Expenses {item.expenses} EUR</span>
                    <span>Net {item.net} EUR</span>
                  </span>
                </div>
              ))}
              <svg
                className="insight-line"
                viewBox={`0 0 ${months.length} 100`}
                preserveAspectRatio="none"
                aria-hidden="true"
              >
                {lines.map((points, index) => (
                  <polyline key={index} points={points.join(" ")} />
                ))}
              </svg>
              {months.map(
                (item, index) =>
                  item.has_data && (
                    <span
                      key={item.month}
                      aria-hidden="true"
                      className="insight-dot"
                      style={{
                        left: `${((index + 0.5) / months.length) * 100}%`,
                        bottom: `${position(Number(item.net))}%`,
                      }}
                    />
                  )
              )}
            </div>
            <div className="insight-months" aria-hidden="true">
              {months.map((item) => (
                <span key={item.month}>{monthLabel(item.month, true)}</span>
              ))}
            </div>
          </div>
        </div>
      </div>
      <details>
        <summary className="insight-summary">Show cash flow as a table</summary>
        <div className="overflow-x-auto">
          <table className="insight-table" aria-label="Cash flow by month">
            <thead>
              <tr>
                <th scope="col">Month</th>
                <th scope="col">Income (EUR)</th>
                <th scope="col">Expenses (EUR)</th>
                <th scope="col">Net (EUR)</th>
              </tr>
            </thead>
            <tbody>
              {months.map((item) => (
                <tr key={item.month}>
                  <th scope="row">
                    {monthLabel(item.month)}
                    {note(item)}
                  </th>
                  <td>{item.income}</td>
                  <td>{item.expenses}</td>
                  <td>{item.net}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </Section>
  )
}
