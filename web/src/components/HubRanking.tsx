import { useEffect, useMemo, useState } from "react"
import { ArrowRight, Loader2 } from "lucide-react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { ApiError, GROUP_LABELS, getHubs, type HazardGroup, type HubSummary } from "@/lib/api"
import { cn } from "@/lib/utils"

const REGIONS = ["All", "Midwest", "Northeast", "South", "West"]
const GROUP_COLORS: Record<HazardGroup, string> = {
  winter: "bg-sky-400",
  tropical_cyclone: "bg-violet-500",
  flood: "bg-blue-600",
  severe_storms: "bg-amber-500",
  extreme_heat: "bg-rose-500",
}
const GROUPS = Object.keys(GROUP_COLORS) as HazardGroup[]

export function HubRanking({ onAsk }: { onAsk: (question: string) => void }) {
  const [hubs, setHubs] = useState<HubSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [region, setRegion] = useState("All")

  const load = () =>
    getHubs()
      .then(setHubs)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Could not load the hubs."))
  useEffect(() => {
    void load()
  }, [])
  const retry = () => {
    setError(null)
    void load()
  }

  const rows = useMemo(() => (hubs ?? []).filter((h) => region === "All" || h.region === region), [hubs, region])
  const max = Math.max(1, ...(hubs ?? []).map((h) => h.eai_total))

  if (error)
    return (
      <Alert variant="destructive" className="max-w-xl">
        <AlertTitle>Hub ranking unavailable</AlertTitle>
        <AlertDescription>
          {error}
          <Button variant="outline" size="sm" className="mt-2 w-fit" onClick={retry}>
            Try again
          </Button>
        </AlertDescription>
      </Alert>
    )
  if (!hubs)
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" /> Loading hubs…
      </div>
    )

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Hub ranking by expected closure days</h2>
          <p className="text-sm text-muted-foreground">
            EAI = expected closure days per year from weather, 1996–2025. Bars show the share of each hazard group.
          </p>
        </div>
        <div className="flex gap-1 rounded-lg bg-muted p-1">
          {REGIONS.map((r) => (
            <button
              key={r}
              onClick={() => setRegion(r)}
              className={cn(
                "rounded-md px-2.5 py-1 text-xs font-medium text-muted-foreground transition-colors",
                region === r && "bg-background text-foreground shadow-xs",
              )}
            >
              {r}
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
        {GROUPS.map((g) => (
          <span key={g} className="flex items-center gap-1.5">
            <span className={cn("size-2.5 rounded-sm", GROUP_COLORS[g])} />
            {GROUP_LABELS[g]}
          </span>
        ))}
      </div>

      <div className="overflow-hidden rounded-xl border bg-card shadow-xs">
        <Table>
          <TableHeader>
            <TableRow className="bg-muted/40">
              <TableHead className="w-10 text-center">#</TableHead>
              <TableHead>Hub</TableHead>
              <TableHead className="min-w-44">Closure days / year</TableHead>
              <TableHead>Top risk</TableHead>
              <TableHead>Invest first in</TableHead>
              <TableHead className="text-right">Priority</TableHead>
              <TableHead className="w-10" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((h, i) => (
              <TableRow key={h.id} className="group">
                <TableCell className="text-center tabular-nums text-muted-foreground">{i + 1}</TableCell>
                <TableCell>
                  <div className="font-medium">
                    {h.city}, {h.state}
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {h.region} · importance {h.importance}
                  </div>
                </TableCell>
                <TableCell>
                  <div className="flex items-center gap-2.5">
                    <div className="flex h-2.5 flex-1 overflow-hidden rounded-full bg-muted">
                      {GROUPS.map((g) =>
                        h.eai_by_group[g] > 0 ? (
                          <div
                            key={g}
                            className={GROUP_COLORS[g]}
                            style={{ width: `${(h.eai_by_group[g] / max) * 100}%` }}
                            title={`${GROUP_LABELS[g]}: ${h.eai_by_group[g]} days/yr`}
                          />
                        ) : null,
                      )}
                    </div>
                    <span className="w-9 text-right font-semibold tabular-nums">{h.eai_total.toFixed(1)}</span>
                  </div>
                </TableCell>
                <TableCell>
                  {h.top_risk_group && <Badge variant="secondary">{GROUP_LABELS[h.top_risk_group]}</Badge>}
                </TableCell>
                <TableCell>
                  {h.top_investment_group && <Badge variant="outline">{GROUP_LABELS[h.top_investment_group]}</Badge>}
                </TableCell>
                <TableCell className="text-right tabular-nums">{h.ips_max.toFixed(2)}</TableCell>
                <TableCell>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    className="opacity-0 group-hover:opacity-100"
                    aria-label={`Ask why ${h.city} is at risk`}
                    title={`Ask: why is ${h.city}'s risk ${i < 5 ? "high" : "at this level"}?`}
                    onClick={() => onAsk(`Why is the ${h.city} hub's weather disruption risk at this level?`)}
                  >
                    <ArrowRight />
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <p className="text-xs text-muted-foreground">
        Priority score (IPS) = EAI × avoidable share × hub importance ÷ (cost tier × time tier), for the best fix. It
        ranks investments; it is not a dollar value. Hubs are city-center points; thresholds and fix tiers are
        assumptions.
      </p>
    </div>
  )
}
