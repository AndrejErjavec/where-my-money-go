import { useEffect, useState } from "react"
import { errorMessage } from "@/lib/api"
import {
  ledgerDashboard,
  type DashboardOptions,
  type LedgerDashboard,
} from "@/lib/ledger-api"

export type DashboardScope = Pick<
  DashboardOptions,
  | "date_from"
  | "date_to"
  | "category_id"
  | "untagged"
  | "direction"
  | "counterparty"
>

export function useDashboardQuery(
  filters: DashboardOptions,
  active: boolean,
  refreshToken: number,
  reload: number
) {
  const [result, setResult] = useState<{
    key: string
    data?: LedgerDashboard
    error?: string
  }>()
  const key = JSON.stringify([filters, refreshToken, reload])
  const invalidDates = Boolean(
    filters.date_from && filters.date_to && filters.date_from > filters.date_to
  )
  const loading = !invalidDates && result?.key !== key
  useEffect(() => {
    if (!active || invalidDates || result?.key === key) return
    let current = true
    const timer = setTimeout(() => {
      ledgerDashboard(filters)
        .then((data) => {
          if (current) setResult({ key, data })
        })
        .catch((reason: unknown) => {
          if (current)
            setResult((previous) => ({
              key,
              data: previous?.data,
              error: errorMessage(reason),
            }))
        })
    }, 200)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [active, filters, key, invalidDates, result?.key])
  return {
    data: result?.data,
    error: result?.key === key ? result.error : undefined,
    invalidDates,
    loading,
  }
}
