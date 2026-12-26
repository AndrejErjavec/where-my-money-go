import { useEffect, useMemo, useState } from "react"
import {
  SquaresFourIcon,
  ChartBarIcon,
  UploadSimpleIcon,
  ListChecksIcon,
  ClockIcon,
  TagIcon,
  ShieldCheckIcon,
  SparkleIcon,
} from "@phosphor-icons/react"
import { LedgerHistoryPanel } from "@/features/ledger/history"
import {
  Sidebar,
  SidebarContent,
  SidebarHeader,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarTrigger,
  useSidebar,
} from "@/components/ui/sidebar"
import { TooltipProvider } from "@/components/ui/tooltip"
import { Label } from "@/components/ui/label"
import { SelectField } from "@/components/ui/select-field"
import { useTheme } from "@/components/theme-provider"
import { ReviewPanel, type ReviewScope } from "@/components/review-panel"
import { LedgerPanel } from "@/features/ledger/ledger-panel"
import { DashboardPanel } from "@/features/dashboard/dashboard"
import { InsightsPanel } from "@/features/insights/insights"
import { RenameTransaction } from "@/features/ledger/rename-transaction"
import type { TransactionAction } from "@/features/ledger/transaction-details"
import { ReassignCategory } from "@/features/ledger/reassign-category"
import { AddTransaction } from "@/features/ledger/add-transaction"
import { DeleteTransaction } from "@/features/ledger/delete-transaction"
import { ManageReturns } from "@/features/ledger/manage-returns"
import { MarkRefund } from "@/features/ledger/mark-refund"
import { CategoriesPage } from "@/features/categories/categories-page"
import { CategoryColorsProvider } from "@/features/categories/category-colors"

import { TransactionList } from "@/features/dashboard/transaction-list"
import type { DashboardScope } from "@/features/dashboard/use-dashboard-query"
import { Button } from "@/components/ui/button"

const views = [
  {
    id: "dashboard",
    label: "Dashboard",
    icon: SquaresFourIcon,
    color: "#b7a8ff",
    subtitle:
      "Income and expenses from saved transactions. Own-account transfers stay out of totals.",
  },
  {
    id: "insights",
    label: "Insights",
    icon: ChartBarIcon,
    color: "#c5e79a",
    subtitle:
      "How your money changes over time. Own-account transfers stay out of totals.",
  },
  {
    id: "import",
    label: "Import",
    icon: UploadSimpleIcon,
    color: "#7fe0d3",
    subtitle:
      "Bring in your bank transactions. Keep your history and decisions together.",
  },
  {
    id: "review",
    label: "Review",
    icon: ListChecksIcon,
    color: "#ffb5a3",
    subtitle:
      "A little clarity for every transaction. Your decisions always come first.",
  },
  {
    id: "categories",
    label: "Categories",
    icon: TagIcon,
    color: "#a8d8ff",
    subtitle:
      "Rename, add or delete categories and choose the color each one wears everywhere.",
  },
  {
    id: "history",
    label: "History",
    icon: ClockIcon,
    color: "#ffd98a",
    subtitle:
      "Every saved transaction, with its category and the decision behind it.",
  },
] as const

type View = (typeof views)[number]["id"]

export default function App() {
  return (
    <TooltipProvider>
      <CategoryColorsProvider>
        <SidebarProvider
          style={{ "--sidebar-width": "264px" } as React.CSSProperties}
        >
          <Dashboard />
        </SidebarProvider>
      </CategoryColorsProvider>
    </TooltipProvider>
  )
}

function Dashboard() {
  const { theme, setTheme } = useTheme()
  const { setOpenMobile } = useSidebar()
  const [params, setParams] = useState(
    () => new URLSearchParams(location.search)
  )
  const requestedPage = params.get("page")
  const view =
    views.find((item) => item.id === requestedPage)?.id ??
    (requestedPage === "transactions" ? "transactions" : "import")
  function navigate(next: URLSearchParams) {
    const url = new URL(location.href)
    url.search = next.toString()
    history.pushState(null, "", url)
    setParams(next)
    setOpenMobile(false)
  }
  function setView(next: View) {
    const query = new URLSearchParams(params)
    query.set("page", next)
    navigate(query)
  }
  useEffect(() => {
    const restore = () => setParams(new URLSearchParams(location.search))
    window.addEventListener("popstate", restore)
    return () => window.removeEventListener("popstate", restore)
  }, [])
  const scope = useMemo<DashboardScope>(() => {
    const direction = params.get("direction")
    return {
      direction:
        direction === "income" || direction === "expense"
          ? direction
          : undefined,
      category_id: params.get("category_id") || undefined,
      untagged: params.get("untagged") === "true",
      date_from: params.get("date_from") || undefined,
      date_to: params.get("date_to") || undefined,
      counterparty: params.get("counterparty") || undefined,
    }
  }, [params])
  const [refreshToken, setRefreshToken] = useState(0)
  const [reviewScope, setReviewScope] = useState<ReviewScope | null>(null)
  const [transactionAction, setTransactionAction] =
    useState<TransactionAction | null>(null)
  const refresh = () => setRefreshToken((value) => value + 1)
  const origin = params.get("from") === "insights" ? "insights" : "dashboard"
  function openTransactions(
    scope: DashboardScope,
    name: string,
    from: "dashboard" | "insights"
  ) {
    const query = new URLSearchParams({
      page: "transactions",
      category_name: name,
      from,
    })
    for (const [key, value] of Object.entries(scope)) {
      if (value !== undefined && value !== false) query.set(key, String(value))
    }
    navigate(query)
  }
  return (
    <>
      <Sidebar aria-label="Dashboard sidebar">
        <SidebarHeader className="px-5 py-6">
          <div className="flex items-center gap-3">
            <span className="brand-mark" aria-hidden="true">
              <span />
              <span />
              <span />
              <span />
            </span>
            <span className="font-heading text-base leading-tight font-bold text-white">
              Transaction Categorizer
            </span>
          </div>
        </SidebarHeader>
        <SidebarContent>
          <SidebarGroup>
            <SidebarGroupLabel>Workspace</SidebarGroupLabel>
            <SidebarGroupContent>
              <nav aria-label="Dashboard views">
                <SidebarMenu>
                  {views.map((item) => (
                    <SidebarMenuItem key={item.id}>
                      <SidebarMenuButton
                        id={`nav-${item.id}`}
                        isActive={view === item.id}
                        aria-current={view === item.id ? "page" : undefined}
                        aria-controls={`view-${item.id}`}
                        onClick={() => {
                          setView(item.id)
                          setOpenMobile(false)
                        }}
                      >
                        <span
                          className="nav-tile"
                          style={{ backgroundColor: item.color }}
                          aria-hidden="true"
                        >
                          <item.icon weight="regular" />
                        </span>
                        <span>{item.label}</span>
                      </SidebarMenuButton>
                    </SidebarMenuItem>
                  ))}
                </SidebarMenu>
              </nav>
            </SidebarGroupContent>
          </SidebarGroup>
          <div className="sidebar-note">
            <strong>
              <SparkleIcon aria-hidden="true" className="text-[#ffd98a]" />
              Your decisions win
            </strong>
            Saved human decisions always take priority over AI suggestions.
          </div>
          <div className="sidebar-note">
            <strong>
              <ShieldCheckIcon aria-hidden="true" className="text-[#7fe0d3]" />
              What AI sees
            </strong>
            Only description text (NAMEN) and category guidance. Dates, amounts,
            counterparties and accounts stay on this server. Descriptions can
            still contain personal details.
          </div>
        </SidebarContent>
        <SidebarFooter className="px-5 py-5">
          <span className="text-[11px] font-bold tracking-widest text-[#afa5cc] uppercase">
            Appearance
          </span>
          <div
            className="flex gap-1 rounded-lg bg-sidebar-accent p-1"
            aria-label="Appearance shortcuts"
          >
            {(["light", "dark", "system"] as const).map((value) => (
              <button
                key={value}
                aria-label={`${value} appearance`}
                aria-pressed={theme === value}
                onClick={() => setTheme(value)}
                className={`min-h-9 flex-1 rounded-md text-xs font-semibold capitalize ${theme === value ? "bg-white text-[#1a1433]" : "text-[#d1c9ec]"}`}
              >
                {value}
              </button>
            ))}
          </div>
        </SidebarFooter>
      </Sidebar>
      <SidebarInset className="min-w-0 bg-background">
        <header>
          <div className="app-toolbar">
            <div className="flex items-center gap-3">
              <SidebarTrigger />
              <div>
                <h1 id={`heading-${view}`} className="page-heading">
                  {views.find((item) => item.id === view)?.label ??
                    "Transactions"}
                </h1>
                <p className="page-subtitle">
                  {views.find((item) => item.id === view)?.subtitle ??
                    "Explore the transactions behind this category."}
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <AddTransaction onAdded={refresh} />
              <div className="flex items-center gap-2">
                <Label htmlFor="theme">Theme</Label>
                <SelectField
                  id="theme"
                  value={theme}
                  onValueChange={(value) => {
                    if (
                      value === "light" ||
                      value === "dark" ||
                      value === "system"
                    ) {
                      setTheme(value)
                    }
                  }}
                  options={[
                    { value: "light", label: "Light" },
                    { value: "dark", label: "Dark" },
                    { value: "system", label: "System" },
                  ]}
                />
              </div>
            </div>
          </div>
        </header>
        <div className="app-content flex-1 space-y-6">
          {/* Keep panels mounted so switching views preserves files and unsaved drafts. */}
          {views.map((item) => (
            <section
              key={item.id}
              id={`view-${item.id}`}
              aria-labelledby={`heading-${item.id}`}
              hidden={view !== item.id}
            >
              <div className="space-y-6">
                {item.id === "import" && (
                  <LedgerPanel
                    refreshToken={refreshToken}
                    onComplete={refresh}
                    onNavigate={setView}
                    onReviewImport={(scope) => {
                      setReviewScope(scope)
                      setView("review")
                    }}
                  />
                )}
                {item.id === "dashboard" && (
                  <DashboardPanel
                    refreshToken={refreshToken}
                    active={view === "dashboard"}
                    onAction={setTransactionAction}
                    onReview={() => {
                      setReviewScope(null)
                      setView("review")
                    }}
                    onCategory={(scope, name) =>
                      openTransactions(scope, name, "dashboard")
                    }
                  />
                )}
                {item.id === "insights" && (
                  <InsightsPanel
                    refreshToken={refreshToken}
                    active={view === "insights"}
                    onAction={setTransactionAction}
                    onOpen={(scope, name) =>
                      openTransactions(scope, name, "insights")
                    }
                    onReview={() => {
                      setReviewScope(null)
                      setView("review")
                    }}
                  />
                )}
                {item.id === "history" && (
                  <LedgerHistoryPanel
                    refreshToken={refreshToken}
                    active={view === "history"}
                    onAction={setTransactionAction}
                  />
                )}
                {item.id === "categories" && (
                  <CategoriesPage
                    active={view === "categories"}
                    onChanged={refresh}
                  />
                )}
                {item.id === "review" && (
                  <ReviewPanel
                    refreshToken={refreshToken}
                    active={view === "review"}
                    onChanged={refresh}
                    scope={reviewScope}
                    onClearScope={() => setReviewScope(null)}
                  />
                )}
              </div>
            </section>
          ))}
          <section
            hidden={view !== "transactions"}
            aria-label="Category transactions"
          >
            <div className="space-y-4">
              <h2 className="text-2xl font-semibold">
                {scope.direction === "income"
                  ? "Income"
                  : scope.direction === "expense"
                    ? "Expenses"
                    : "Transactions"}
                : {params.get("category_name") ?? "Selected category"}
              </h2>
              <Button variant="outline" onClick={() => setView(origin)}>
                Back to {origin}
              </Button>
              {view === "transactions" && (
                <TransactionList
                  scope={scope}
                  active={view === "transactions"}
                  refreshToken={refreshToken}
                  reload={0}
                  onAction={setTransactionAction}
                />
              )}
            </div>
          </section>
          <footer className="pb-4 text-xs text-muted-foreground">
            Your saved decisions take priority over AI suggestions. Ledger
            history stays saved on this server.
          </footer>
        </div>
      </SidebarInset>
      {transactionAction?.kind === "rename" && (
        <RenameTransaction
          key={transactionAction.entry.id}
          entry={transactionAction.entry}
          returnFocus={transactionAction.trigger}
          onClose={() => setTransactionAction(null)}
          onChanged={refresh}
        />
      )}
      {transactionAction?.kind === "returns" &&
        transactionAction.entry.direction === "income" && (
          <MarkRefund
            key={transactionAction.entry.id}
            entry={transactionAction.entry}
            returnFocus={transactionAction.trigger}
            onClose={() => setTransactionAction(null)}
            onChanged={refresh}
          />
        )}
      {transactionAction?.kind === "returns" &&
        transactionAction.entry.direction === "expense" && (
          <ManageReturns
            key={transactionAction.entry.id}
            entry={transactionAction.entry}
            returnFocus={transactionAction.trigger}
            onClose={() => setTransactionAction(null)}
            onChanged={refresh}
          />
        )}
      {transactionAction?.kind === "delete" && (
        <DeleteTransaction
          key={transactionAction.entry.id}
          entry={transactionAction.entry}
          returnFocus={transactionAction.trigger}
          onClose={() => setTransactionAction(null)}
          onChanged={refresh}
        />
      )}
      {transactionAction?.kind === "category" && (
        <ReassignCategory
          key={transactionAction.entry.id}
          entry={transactionAction.entry}
          returnFocus={transactionAction.trigger}
          onClose={() => setTransactionAction(null)}
          onChanged={refresh}
        />
      )}
    </>
  )
}
