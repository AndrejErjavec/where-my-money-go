import { useEffect, useState } from "react"
import { errorMessage } from "@/lib/api"
import {
  ledgerInsights,
  type InsightPeriod,
  type LedgerInsights,
} from "@/lib/ledger-api"

export function useInsights(
  period: InsightPeriod,
  month: string | undefined,
  active: boolean,
  refreshToken: number
) {
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState<{
    key: string
    data?: LedgerInsights
    error?: string
  }>()
  const key = JSON.stringify([period, month, refreshToken, retry])
  useEffect(() => {
    if (!active || result?.key === key) return
    let current = true
    ledgerInsights(period, month)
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
    return () => {
      current = false
    }
  }, [active, period, month, key, result?.key])
  return {
    data: result?.data,
    error: result?.key === key ? result.error : undefined,
    loading: result?.key !== key,
    refresh: () => setRetry((value) => value + 1),
  }
}
