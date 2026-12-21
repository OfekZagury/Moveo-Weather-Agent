import { useCallback, useEffect, useRef, useState } from "react"
import { BookOpen, MessageCircle, RotateCcw, TriangleAlert } from "lucide-react"
import { AnalyzingIndicator } from "@/components/AnalyzingIndicator"
import { AssistantMessage } from "@/components/AssistantMessage"
import { Composer } from "@/components/Composer"
import { EmptyState } from "@/components/EmptyState"
import { HowItWorks } from "@/components/HowItWorks"
import { Sidebar } from "@/components/Sidebar"
import { Button } from "@/components/ui/button"
import { TooltipProvider } from "@/components/ui/tooltip"
import { ApiError, getHealth, sendChat, type Health } from "@/lib/api"
import { newId, toApiMessages, useConversations, type ChatMessage } from "@/lib/conversations"
import { useSpeechSynthesis } from "@/lib/speech"
import { cn } from "@/lib/utils"

interface Pending {
  conversationId: string
  startedAt: number
}

interface ChatError {
  conversationId: string
  message: string
  retryable: boolean
  viaVoice: boolean
}

export default function App() {
  const store = useConversations()
  const { active, conversations } = store
  const [tab, setTab] = useState<"chat" | "how">("chat")
  const [pending, setPending] = useState<Pending | null>(null)
  const [error, setError] = useState<ChatError | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [healthError, setHealthError] = useState(false)
  const speech = useSpeechSynthesis()
  const bottomRef = useRef<HTMLDivElement>(null)
  const conversationsRef = useRef(conversations)
  const healthRef = useRef<Health | null>(null)
  useEffect(() => {
    conversationsRef.current = conversations
  }, [conversations])

  const checkHealth = useCallback(
    () =>
      getHealth()
        .then((h) => {
          healthRef.current = h
          setHealth(h)
          setHealthError(false)
        })
        .catch(() => {
          healthRef.current = null
          setHealth(null)
          setHealthError(true)
        }),
    [],
  )
  useEffect(() => {
    void checkHealth()
  }, [checkHealth])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" })
  }, [active?.messages.length, pending, error])

  /** Send the conversation's history (ending with a user message) and store the answer. */
  const runChat = useCallback(
    async (conversationId: string, history: ChatMessage[], viaVoice: boolean) => {
      setError(null)
      setPending({ conversationId, startedAt: Date.now() })
      try {
        const res = await sendChat(conversationId, toApiMessages(history))
        if (!conversationsRef.current.some((c) => c.id === conversationId)) return // deleted while waiting
        const id = newId()
        store.addMessage(
          conversationId,
          { id, role: "assistant", content: res.answer.answer, createdAt: Date.now(), response: res },
          false,
        )
        if (viaVoice) speech.speak(id, res.answer.answer)
        if (healthRef.current === null) void checkHealth() // API came back after being down
      } catch (e) {
        const err = e instanceof ApiError ? e : new ApiError("Something went wrong. Try again.", 0, true)
        setError({ conversationId, message: err.message, retryable: err.retryable, viaVoice })
        void checkHealth()
      } finally {
        setPending(null)
      }
    },
    [store, speech, checkHealth],
  )

  const ask = useCallback(
    (text: string, viaVoice = false) => {
      if (pending) return
      speech.stop()
      setTab("chat")
      const message: ChatMessage = { id: newId(), role: "user", content: text, createdAt: Date.now(), viaVoice }
      const history = [...(active?.messages ?? []), message]
      const conversationId = store.addMessage(active?.id ?? null, message)
      void runChat(conversationId, history, viaVoice)
    },
    [pending, active, store, runChat, speech],
  )

  const retry = () => {
    if (!active || pending) return
    void runChat(active.id, active.messages, error?.conversationId === active.id ? error.viaVoice : false)
  }

  const viewingPending = pending && active && pending.conversationId === active.id
  const viewingError = error && active && error.conversationId === active.id
  const lastIsUser = active?.messages.at(-1)?.role === "user"
  // e.g. the page was reloaded while waiting, or after an error: the question has no answer yet
  const unanswered = lastIsUser && !viewingPending && !viewingError

  return (
    <TooltipProvider delayDuration={300}>
      <div className="flex h-dvh bg-background text-foreground">
        <Sidebar
          conversations={conversations}
          activeId={store.activeId}
          pendingId={pending?.conversationId ?? null}
          health={health}
          healthError={healthError}
          onSelect={(id) => {
            store.setActiveId(id)
            setTab("chat")
          }}
          onNew={() => {
            store.startNew()
            setTab("chat")
          }}
          onDelete={(id) => {
            store.remove(id)
            if (error?.conversationId === id) setError(null)
          }}
          onClearAll={() => {
            store.clearAll()
            setError(null)
          }}
        />

        <main className="flex min-w-0 flex-1 flex-col">
          <header className="flex h-14 shrink-0 items-center gap-3 border-b px-5">
            <div className="min-w-0 flex-1 truncate text-sm font-medium">
              {tab === "how" ? "How it works" : (active?.title ?? "New conversation")}
            </div>
            <div className="flex gap-1 rounded-lg bg-muted p-1">
              {(
                [
                  ["chat", "Chat", MessageCircle],
                  ["how", "How it works", BookOpen],
                ] as const
              ).map(([key, label, Icon]) => (
                <button
                  key={key}
                  onClick={() => setTab(key)}
                  className={cn(
                    "flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium text-muted-foreground transition-colors",
                    tab === key && "bg-background text-foreground shadow-xs",
                  )}
                >
                  <Icon className="size-3.5" /> {label}
                </button>
              ))}
            </div>
            <span className="hidden rounded-full border bg-muted/40 px-2.5 py-1 text-[11px] text-muted-foreground md:inline">
              Data through {health?.data_through ?? "…"}
            </span>
          </header>

          {healthError && (
            <div className="flex items-center gap-2 border-b border-red-200 bg-red-50 px-5 py-2 text-xs text-red-800">
              <TriangleAlert className="size-3.5" />
              The API is not reachable. Start it with <code className="font-mono">uvicorn agent.api:app</code> and
              reload the page.
            </div>
          )}

          {tab === "how" ? (
            <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
              <div className="mx-auto max-w-4xl">
                <HowItWorks />
              </div>
            </div>
          ) : (
            <>
              <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
                {!active ? (
                  <EmptyState onAsk={(q) => ask(q)} disabled={!!pending} />
                ) : (
                  <div className="mx-auto max-w-3xl space-y-7 px-5 py-8">
                    {active.messages.map((m) =>
                      m.role === "user" ? (
                        <div key={m.id} className="flex justify-end">
                          <div className="max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-sky-600 px-4 py-2.5 text-sm text-white shadow-sm">
                            {m.content}
                          </div>
                        </div>
                      ) : m.response ? (
                        <AssistantMessage
                          key={m.id}
                          id={m.id}
                          response={m.response}
                          onFollowUp={(q) => ask(q)}
                          onExplain={() => setTab("how")}
                          followUpsDisabled={!!pending}
                          speaking={speech.speakingId === m.id}
                          onSpeak={() => speech.speak(m.id, m.content)}
                          onStopSpeaking={speech.stop}
                        />
                      ) : null,
                    )}

                    {viewingPending && <AnalyzingIndicator startedAt={pending.startedAt} />}

                    {viewingError && (
                      <div className="flex gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900">
                        <TriangleAlert className="mt-0.5 size-4 shrink-0 text-red-600" />
                        <div className="flex-1">
                          <div className="font-medium">The answer could not be loaded</div>
                          <p className="mt-1 text-red-800">{error.message}</p>
                          {error.retryable && lastIsUser && (
                            <Button variant="outline" size="sm" className="mt-3 bg-white" onClick={retry}>
                              <RotateCcw /> Try again
                            </Button>
                          )}
                        </div>
                      </div>
                    )}
                    {unanswered && (
                      <div className="flex items-center gap-3 rounded-xl border border-dashed p-3 text-sm text-muted-foreground">
                        This question has no answer yet.
                        <Button variant="outline" size="sm" disabled={!!pending} onClick={retry}>
                          <RotateCcw /> Ask again
                        </Button>
                      </div>
                    )}
                    <div ref={bottomRef} />
                  </div>
                )}
              </div>

              <div className="shrink-0 px-5 pb-5 pt-2">
                <div className="mx-auto max-w-3xl">
                  {pending && !viewingPending && (
                    <p className="mb-2 text-xs text-muted-foreground">
                      Another conversation is still being analyzed. You can ask once it finishes.
                    </p>
                  )}
                  <Composer disabled={!!pending} onSend={ask} />
                  <p className="mt-2 text-center text-[11px] text-muted-foreground">
                    Based on historical data (1996–{health?.data_through?.slice(0, 4) ?? "2025"}) and stated
                    assumptions. Not a forecast.
                  </p>
                </div>
              </div>
            </>
          )}
        </main>
      </div>
    </TooltipProvider>
  )
}
