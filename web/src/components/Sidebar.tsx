import { useState } from "react"
import { CloudSun, MessageSquare, Plus, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import type { Health } from "@/lib/api"
import type { Conversation } from "@/lib/conversations"
import { cn } from "@/lib/utils"

interface Props {
  conversations: Conversation[]
  activeId: string | null
  pendingId: string | null
  health: Health | null
  healthError: boolean
  onSelect: (id: string) => void
  onNew: () => void
  onDelete: (id: string) => void
  onClearAll: () => void
}

function when(ts: number) {
  const d = new Date(ts)
  const today = new Date()
  if (d.toDateString() === today.toDateString())
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
  return d.toLocaleDateString([], { month: "short", day: "numeric" })
}

export function Sidebar(p: Props) {
  const [toDelete, setToDelete] = useState<Conversation | "all" | null>(null)

  return (
    <aside className="flex h-full w-72 shrink-0 flex-col border-r bg-muted/30">
      <div className="flex items-center gap-2.5 px-4 pb-3 pt-4">
        <div className="flex size-9 items-center justify-center rounded-xl bg-sky-600 text-white shadow-sm">
          <CloudSun className="size-5" />
        </div>
        <div className="leading-tight">
          <div className="text-sm font-semibold">Weather Risk Agent</div>
          <div className="text-xs text-muted-foreground">Distribution hub exposure</div>
        </div>
      </div>

      <div className="px-3 pb-3">
        <Button variant="outline" className="w-full justify-start bg-background" onClick={p.onNew}>
          <Plus /> New conversation
        </Button>
      </div>

      <div className="px-4 pb-1.5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
        Conversations
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-2">
        {p.conversations.length === 0 && (
          <p className="px-2 py-3 text-xs text-muted-foreground">
            No conversations yet. They are saved in this browser only.
          </p>
        )}
        <ul className="space-y-0.5 pb-2">
          {p.conversations.map((c) => (
            <li key={c.id}>
              <div
                className={cn(
                  "group flex cursor-pointer items-center gap-2 rounded-lg px-2 py-2 text-sm hover:bg-muted",
                  c.id === p.activeId && "bg-background shadow-xs ring-1 ring-border hover:bg-background",
                )}
                onClick={() => p.onSelect(c.id)}
              >
                <MessageSquare className="size-3.5 shrink-0 text-muted-foreground" />
                <div className="min-w-0 flex-1">
                  <div className="truncate">{c.title}</div>
                  <div className="text-[11px] text-muted-foreground">
                    {c.id === p.pendingId ? "Analyzing…" : `${when(c.updatedAt)} · ${c.messages.length} messages`}
                  </div>
                </div>
                <button
                  className="rounded p-1 text-muted-foreground opacity-0 hover:bg-red-50 hover:text-red-600 focus:opacity-100 group-hover:opacity-100"
                  aria-label={`Delete ${c.title}`}
                  onClick={(e) => {
                    e.stopPropagation()
                    setToDelete(c)
                  }}
                >
                  <Trash2 className="size-3.5" />
                </button>
              </div>
            </li>
          ))}
        </ul>
      </div>

      <div className="space-y-2 border-t px-4 py-3 text-xs text-muted-foreground">
        <div className="flex items-center gap-2">
          <span className={cn("size-2 rounded-full", p.healthError ? "bg-red-500" : p.health ? "bg-emerald-500" : "bg-amber-400")} />
          {p.healthError ? "API not reachable" : p.health ? `${p.health.hubs} hubs · API connected` : "Connecting…"}
        </div>
        <div>Data 1996 – {p.health?.data_through ?? "…"}</div>
        {p.conversations.length > 0 && (
          <button className="underline-offset-2 hover:text-red-600 hover:underline" onClick={() => setToDelete("all")}>
            Delete all conversations
          </button>
        )}
      </div>

      <Dialog open={toDelete !== null} onOpenChange={(open) => !open && setToDelete(null)}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>{toDelete === "all" ? "Delete all conversations?" : "Delete this conversation?"}</DialogTitle>
            <DialogDescription>
              {toDelete === "all"
                ? `All ${p.conversations.length} conversations will be removed from this browser.`
                : `"${toDelete?.title ?? ""}" will be removed from this browser.`}{" "}
              This can't be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose asChild>
              <Button variant="outline">Cancel</Button>
            </DialogClose>
            <Button
              variant="destructive"
              onClick={() => {
                if (toDelete === "all") p.onClearAll()
                else if (toDelete) p.onDelete(toDelete.id)
                setToDelete(null)
              }}
            >
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </aside>
  )
}
