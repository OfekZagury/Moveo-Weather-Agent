import { ArrowUpRight, CloudSnow, Droplets, HelpCircle, Snowflake } from "lucide-react"

const STARTERS = [
  { icon: Snowflake, text: "Which hubs in the Midwest are most exposed to winter disruption?" },
  { icon: Droplets, text: "Compare Miami and Houston in terms of hurricane and flood exposure." },
  { icon: CloudSnow, text: "What percentage of days in Denver last year had snowfall?" },
  { icon: HelpCircle, text: "Why is the Dallas hub's weather disruption risk high?" },
]

export function EmptyState({ onAsk, disabled }: { onAsk: (q: string) => void; disabled: boolean }) {
  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col items-center px-4 pt-[12vh] text-center">
      <h1 className="text-2xl font-semibold tracking-tight">Which hubs should we protect first?</h1>
      <p className="mt-2 max-w-lg text-sm text-muted-foreground">
        Ask about weather disruption risk at the 15 distribution hubs. Answers come from 30 years of weather and NOAA
        storm records (1996–2025), with the numbers behind them. Type or use the mic.
      </p>
      <div className="mt-8 grid w-full gap-2.5 sm:grid-cols-2">
        {STARTERS.map(({ icon: Icon, text }) => (
          <button
            key={text}
            disabled={disabled}
            onClick={() => onAsk(text)}
            className="group flex items-start gap-3 rounded-xl border bg-card p-3.5 text-left text-sm shadow-xs transition hover:border-sky-300 hover:shadow-sm disabled:opacity-50"
          >
            <Icon className="mt-0.5 size-4 shrink-0 text-sky-600" />
            <span className="flex-1">{text}</span>
            <ArrowUpRight className="size-4 shrink-0 text-muted-foreground opacity-0 transition group-hover:opacity-100" />
          </button>
        ))}
      </div>
    </div>
  )
}
