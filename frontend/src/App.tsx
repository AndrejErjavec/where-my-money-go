import { useState } from "react"
import { Badge } from "@/components/ui/badge"
import { ReviewPanel } from "@/components/review-panel"
import { UploadPanel } from "@/components/upload-panel"

export default function App() {
  const [refreshToken, setRefreshToken] = useState(0)
  const refresh = () => setRefreshToken((value) => value + 1)
  return (
    <div className="min-h-screen bg-muted/30">
      <header className="border-b bg-background">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-4 sm:px-8">
          <span className="font-semibold tracking-tight">
            Transaction Categorizer
          </span>
          <Badge variant="secondary">CSV workspace</Badge>
        </div>
      </header>
      <main className="mx-auto max-w-7xl space-y-7 px-4 py-8 sm:px-8 sm:py-12">
        <div className="space-y-3">
          <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">
            Make sense of your transactions
          </h1>
          <p className="max-w-2xl text-muted-foreground">
            Review your tags, build category memory, and download categorized
            bank exports.
          </p>
        </div>
        <div className="rounded-lg border border-primary/20 bg-primary/5 px-4 py-3 text-sm text-muted-foreground">
          Only <strong className="text-foreground">NAMEN descriptions</strong>{" "}
          and your category taxonomy are sent to the AI service. Other
          transaction fields remain on this server.
        </div>
        <ReviewPanel refreshToken={refreshToken} />
        <div className="grid items-start gap-6 lg:grid-cols-2">
          <UploadPanel mode="categorize" onComplete={refresh} />
          <div className="space-y-6">
            <UploadPanel mode="recategorize" onComplete={refresh} />
            <UploadPanel mode="confirm" onComplete={refresh} />
          </div>
        </div>
        <footer className="pb-4 text-xs text-muted-foreground">
          Your saved decisions take priority over AI suggestions. Re-upload the
          original CSV to download updated tags.
        </footer>
      </main>
    </div>
  )
}
