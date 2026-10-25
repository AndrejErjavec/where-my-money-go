import { useState } from "react"
import { Badge } from "@/components/ui/badge"
import {
  Sidebar,
  SidebarContent,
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
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { useTheme } from "@/components/theme-provider"
import { ReviewPanel } from "@/components/review-panel"
import { LedgerPanel } from "@/features/ledger/ledger-panel"
import { LedgerHistoryPanel } from "@/features/ledger/history"
import { UploadPanel } from "@/components/upload-panel"

const views = [
  {
    id: "import",
    label: "Import",
    description: "Import a bank CSV to save transactions and tags.",
  },
  {
    id: "review",
    label: "Review",
    description:
      "Review saved CSV observations and confirm category decisions.",
  },
  {
    id: "view",
    label: "View",
    description: "Browse and filter your saved transaction history.",
  },
] as const

type View = (typeof views)[number]["id"]

export default function App() {
  return (
    <TooltipProvider>
      <SidebarProvider>
        <Dashboard />
      </SidebarProvider>
    </TooltipProvider>
  )
}

function Dashboard() {
  const { theme, setTheme } = useTheme()
  const { setOpenMobile } = useSidebar()
  const [view, setView] = useState<View>("import")
  const [refreshToken, setRefreshToken] = useState(0)
  const refresh = () => setRefreshToken((value) => value + 1)
  return (
    <>
      <Sidebar aria-label="Dashboard sidebar">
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
                        <span>{item.label}</span>
                      </SidebarMenuButton>
                    </SidebarMenuItem>
                  ))}
                </SidebarMenu>
              </nav>
            </SidebarGroupContent>
          </SidebarGroup>
        </SidebarContent>
      </Sidebar>
      <SidebarInset className="min-w-0 bg-muted/30">
        <header className="border-b bg-background">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-8">
            <div className="flex items-center gap-3">
              <SidebarTrigger />
              <span className="font-semibold tracking-tight">
                Transaction Categorizer
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <Badge variant="secondary">Transaction workspace</Badge>
              <div className="flex items-center gap-2">
                <Label htmlFor="theme">Theme</Label>
                <NativeSelect
                  id="theme"
                  value={theme}
                  onChange={(event) => {
                    const value = event.target.value
                    if (
                      value === "light" ||
                      value === "dark" ||
                      value === "system"
                    ) {
                      setTheme(value)
                    }
                  }}
                >
                  <NativeSelectOption value="light">Light</NativeSelectOption>
                  <NativeSelectOption value="dark">Dark</NativeSelectOption>
                  <NativeSelectOption value="system">System</NativeSelectOption>
                </NativeSelect>
              </div>
            </div>
          </div>
        </header>
        <div className="mx-auto w-full max-w-7xl min-w-0 flex-1 space-y-7 px-4 py-8 sm:px-8 sm:py-12">
          <div className="space-y-3">
            <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">
              Transaction dashboard
            </h1>
            <p className="max-w-2xl text-muted-foreground">
              Import bank transactions, review category decisions, and explore
              your history.
            </p>
          </div>
          <div className="rounded-lg border border-primary/20 bg-primary/5 px-4 py-3 text-sm text-muted-foreground">
            Only <strong className="text-foreground">NAMEN descriptions</strong>{" "}
            and your category taxonomy are sent to the AI service. Other
            transaction fields remain on this server.
          </div>
          {/* Keep panels mounted so switching views preserves files and unsaved drafts. */}
          {views.map((item) => (
            <section
              key={item.id}
              id={`view-${item.id}`}
              aria-labelledby={`heading-${item.id}`}
              hidden={view !== item.id}
            >
              <div className="space-y-6">
                <div className="space-y-2">
                  <h2
                    id={`heading-${item.id}`}
                    className="text-2xl font-semibold"
                  >
                    {item.label}
                  </h2>
                  <p className="text-sm text-muted-foreground">
                    {item.description}
                  </p>
                </div>
                {item.id === "import" && <LedgerPanel onComplete={refresh} />}
                {item.id === "review" && (
                  <>
                    <p className="text-sm text-muted-foreground">
                      These tools review prior CSV observations. Ledger tag
                      editing is not yet available.
                    </p>
                    <ReviewPanel refreshToken={refreshToken} />
                    <UploadPanel mode="confirm" onComplete={refresh} />
                  </>
                )}
                {item.id === "view" && (
                  <LedgerHistoryPanel refreshToken={refreshToken} />
                )}
              </div>
            </section>
          ))}
          <footer className="pb-4 text-xs text-muted-foreground">
            Your saved decisions take priority over AI suggestions. Ledger
            history stays saved on this server.
          </footer>
        </div>
      </SidebarInset>
    </>
  )
}
