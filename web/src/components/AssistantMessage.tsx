import { useState } from "react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"
import {
  AlertTriangle,
  ChevronDown,
  CircleAlert,
  CloudSun,
  Square,
  Volume2,
  Wrench,
} from "lucide-react"
import { RankingTable } from "@/components/RankingTable"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { GROUP_LABELS, type ChatResponse } from "@/lib/api"
import { speechOutputSupported } from "@/lib/speech"
import { cn } from "@/lib/utils"

const TOOL_LABELS: Record<string, string> = {
  find_hubs: "Find hubs",
  rank_hubs: "Rank hubs",
  get_hub_risk: "Hub risk scores",
  get_hazard_history: "Hazard history",
  get_events: "Event records",
  get_weather_stats: "Weather statistics",
  query_live_weather: "Live weather (Open-Meteo)",
}

interface Props {
  id: string
  response: ChatResponse
  onFollowUp: (question: string) => void
  onExplain: () => void
  followUpsDisabled: boolean
  speaking: boolean
  onSpeak: () => void
  onStopSpeaking: () => void
}

export function AssistantMessage({
  response,
  onFollowUp,
  onExplain,
  followUpsDisabled,
  speaking,
  onSpeak,
  onStopSpeaking,
}: Props) {
  const { answer, tool_calls: toolCalls } = response
  // One table per ranking; the model sometimes repeats the same call
  const rankings = [
    ...new Map(toolCalls.flatMap((c) => (c.ranking ? [[JSON.stringify(c.ranking), c.ranking] as const] : []))).values(),
  ]
  const [toolsOpen, setToolsOpen] = useState(false)

  return (
    <div className="flex gap-3">
      <div className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-sky-600 text-white shadow-sm">
        <CloudSun className="size-4" />
      </div>

      <div className="min-w-0 flex-1 space-y-4">
        {(answer.hubs.length > 0 || answer.hazard_groups.length > 0) && (
          <div className="flex flex-wrap gap-1.5">
            {answer.hazard_groups.map((g) => (
              <Badge key={g} variant="secondary" className="font-normal">
                {GROUP_LABELS[g] ?? g}
              </Badge>
            ))}
          </div>
        )}

        <div className="markdown prose prose-sm prose-neutral max-w-none">
          <Markdown remarkPlugins={[remarkGfm]}>{answer.answer}</Markdown>
        </div>

        {rankings.length > 0 && <RankingTable rankings={rankings} onExplain={onExplain} />}

        {answer.key_figures.length > 0 && (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {answer.key_figures.map((f, i) => (
              <div key={i} className="rounded-lg border bg-card px-3 py-2.5 shadow-xs">
                <div className="text-[11px] font-medium leading-tight text-muted-foreground">{f.label}</div>
                <div className="mt-1 text-base font-semibold tracking-tight text-foreground">{f.value}</div>
              </div>
            ))}
          </div>
        )}

        {answer.caveats.length > 0 && (
          <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-3.5 py-3 text-sm text-amber-950">
            <div className="mb-1.5 flex items-center gap-1.5 font-medium">
              <AlertTriangle className="size-3.5 text-amber-600" />
              Assumptions and uncertainty
            </div>
            <ul className="list-disc space-y-1 pl-5 text-[13px] leading-snug text-amber-900">
              {answer.caveats.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </div>
        )}

        {answer.follow_up_questions.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {answer.follow_up_questions.map((q, i) => (
              <Button
                key={i}
                variant="outline"
                size="sm"
                className="h-auto max-w-full justify-start whitespace-normal py-1.5 text-left font-normal"
                disabled={followUpsDisabled}
                onClick={() => onFollowUp(q)}
              >
                {q}
              </Button>
            ))}
          </div>
        )}

        <Collapsible open={toolsOpen} onOpenChange={setToolsOpen}>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t pt-2.5 text-xs text-muted-foreground">
            <CollapsibleTrigger asChild>
              <button className="inline-flex items-center gap-1 rounded-md px-1 py-0.5 hover:bg-muted hover:text-foreground">
                <Wrench className="size-3.5" />
                {toolCalls.length} tool {toolCalls.length === 1 ? "call" : "calls"}
                <ChevronDown className={cn("size-3.5 transition-transform", toolsOpen && "rotate-180")} />
              </button>
            </CollapsibleTrigger>

            {speechOutputSupported() && (
              <button
                className="inline-flex items-center gap-1 rounded-md px-1 py-0.5 hover:bg-muted hover:text-foreground"
                onClick={speaking ? onStopSpeaking : onSpeak}
              >
                {speaking ? <Square className="size-3.5 fill-current" /> : <Volume2 className="size-3.5" />}
                {speaking ? "Stop reading" : "Read aloud"}
              </button>
            )}

            <span>Data through {response.data_through}</span>
            {response.answer_format !== "json" && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <span className="inline-flex items-center gap-1 text-amber-700">
                    <CircleAlert className="size-3.5" /> Unstructured answer
                  </span>
                </TooltipTrigger>
                <TooltipContent>
                  The model did not return the structured format ({response.answer_format}); key figures may be
                  missing.
                </TooltipContent>
              </Tooltip>
            )}
            <span className="ml-auto hidden sm:inline">{response.model}</span>
          </div>

          <CollapsibleContent>
            <ol className="mt-2 space-y-2">
              {toolCalls.map((c, i) => (
                <li key={i} className="rounded-md border bg-muted/40 px-3 py-2">
                  <div className="flex items-center gap-2 text-xs">
                    <span className="font-medium text-foreground">{TOOL_LABELS[c.name] ?? c.name}</span>
                    <code className="text-muted-foreground">{c.name}</code>
                    {c.is_error && (
                      <Badge variant="destructive" className="h-4 px-1.5 text-[10px]">
                        error, retried
                      </Badge>
                    )}
                  </div>
                  <pre className="mt-1 overflow-x-auto text-[11px] leading-relaxed text-muted-foreground">
                    {JSON.stringify(c.input, null, 1).replace(/\n\s*/g, " ")}
                  </pre>
                </li>
              ))}
              {toolCalls.length === 0 && <li className="text-xs text-muted-foreground">No tools were called.</li>}
            </ol>
          </CollapsibleContent>
        </Collapsible>
      </div>
    </div>
  )
}
