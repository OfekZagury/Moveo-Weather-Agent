import { useEffect, useState } from "react"
import { CloudSun, Loader2 } from "lucide-react"

// The API does not stream progress, so the steps follow typical timing of an answer (~10-20 s).
const STEPS = [
  { after: 0, text: "Reading the question" },
  { after: 2, text: "Looking up hub scores and event records" },
  { after: 7, text: "Checking the numbers against the data" },
  { after: 12, text: "Writing the answer" },
  { after: 30, text: "Still working: broad questions take longer" },
]

export function AnalyzingIndicator({ startedAt }: { startedAt: number }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 250)
    return () => clearInterval(t)
  }, [])
  const seconds = Math.max(0, (now - startedAt) / 1000)
  const current = STEPS.filter((s) => seconds >= s.after).length - 1
  const progress = Math.min(95, (seconds / 18) * 90)

  return (
    <div className="flex gap-3" role="status" aria-live="polite">
      <div className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-sky-600 text-white shadow-sm">
        <CloudSun className="size-4" />
      </div>
      <div className="w-full max-w-md rounded-xl border bg-card p-4 shadow-xs">
        <div className="flex items-center justify-between text-sm font-medium">
          <span className="flex items-center gap-2">
            <Loader2 className="size-4 animate-spin text-sky-600" />
            Analyzing
          </span>
          <span className="tabular-nums text-xs text-muted-foreground">{seconds.toFixed(0)} s</span>
        </div>
        <div className="mt-3 h-1 overflow-hidden rounded-full bg-muted">
          <div className="h-full rounded-full bg-sky-500 transition-[width] duration-300" style={{ width: `${progress}%` }} />
        </div>
        <ul className="mt-3 space-y-1.5 text-xs">
          {STEPS.slice(0, 4).map((s, i) => (
            <li
              key={s.text}
              className={
                i < current
                  ? "text-muted-foreground line-through decoration-muted-foreground/40"
                  : i === current
                    ? "font-medium text-foreground"
                    : "text-muted-foreground/60"
              }
            >
              {s.text}
            </li>
          ))}
          {current === 4 && <li className="font-medium text-amber-700">{STEPS[4].text}</li>}
        </ul>
        <p className="mt-3 text-[11px] text-muted-foreground">Answers usually take 10–20 seconds.</p>
      </div>
    </div>
  )
}
