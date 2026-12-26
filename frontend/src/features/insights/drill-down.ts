import type { DashboardScope } from "@/features/dashboard/use-dashboard-query"

/** Opens the transactions behind a figure. `title` names the selection. */
export type OpenTransactions = (scope: DashboardScope, title: string) => void
