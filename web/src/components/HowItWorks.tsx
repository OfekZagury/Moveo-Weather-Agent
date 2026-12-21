import { useEffect, useState } from "react"
import { ChevronRight } from "lucide-react"
import {
  GROUP_LABELS,
  getCriteria,
  getHubs,
  type CriteriaDefinitions,
  type CriterionDefinition,
  type HazardGroup,
  type HubSummary,
} from "@/lib/api"
import { cn } from "@/lib/utils"

// The rules below mirror scripts/build_database.py (thresholds, severity, recovery days, fixes table).
// If those constants change, update this text too.

interface GroupRule {
  triggers: string[]
  severe: string
  recovery: [number, number] // moderate, severe
  fix: string
  avoidable: number
  cost: 1 | 2 | 3
  time: 1 | 2 | 3
}

const RULES: Record<HazardGroup, GroupRule> = {
  winter: {
    triggers: [
      'Snowfall of 6" or more in a day',
      'Blizzard: 4" or more of snow with gusts of 45 mph or more',
      "Minimum temperature of −10°F or lower",
      "NOAA Ice Storm, Blizzard, Winter Storm or Extreme Cold record in the hub's forecast zone",
    ],
    severe: '12" or more of snow over the event, a blizzard, or ice',
    recovery: [1, 3],
    fix: "Backup generator, roof snow-load reinforcement, snow and ice removal contract",
    avoidable: 0.3,
    cost: 2,
    time: 1,
  },
  tropical_cyclone: {
    triggers: ["NOAA Hurricane or Tropical Storm record in the hub's forecast zone"],
    severe: "A hurricane record, or model wind gusts of 74 mph or more during the event",
    recovery: [2, 7],
    fix: "Wind-rated roof and doors, shutters, backup generator",
    avoidable: 0.3,
    cost: 3,
    time: 3,
  },
  flood: {
    triggers: [
      'Precipitation of 3" or more in a day',
      "NOAA Flood or Flash Flood record within 10 miles of the hub",
      "NOAA Coastal Flood or Storm Surge record in the hub's forecast zone",
    ],
    severe: "Coastal flooding, property damage of $1M or more, or 3 or more disruption days",
    recovery: [1, 5],
    fix: "Flood barriers, raised electrical and equipment, drainage",
    avoidable: 0.5,
    cost: 2,
    time: 2,
  },
  severe_storms: {
    triggers: [
      "Wind gust of 58 mph or more",
      "NOAA Tornado (EF1 or stronger) within 10 miles",
      'NOAA Hail of 2" or more within 10 miles',
      "NOAA Thunderstorm Wind of 50 knots (58 mph) or more within 10 miles",
    ],
    severe: "A tornado of EF2 or stronger, or gusts of 75 mph or more",
    recovery: [0, 3],
    fix: "Roof and door hardening, backup generator",
    avoidable: 0.7,
    cost: 2,
    time: 2,
  },
  extreme_heat: {
    triggers: ["Maximum temperature of 115°F or more", "Heat index (feels-like temperature) of 115°F or more"],
    severe: "3 or more disruption days in a row",
    recovery: [0, 1],
    fix: "Backup generator, cooling for staff",
    avoidable: 0.8,
    cost: 1,
    time: 1,
  },
}
const GROUPS = Object.keys(RULES) as HazardGroup[]
const COST_TIERS = { 1: "under $100k", 2: "$100k–$1M", 3: "over $1M" }
const TIME_TIERS = { 1: "under 3 months", 2: "3–12 months", 3: "over 12 months" }

const TH = "px-3 py-2 font-medium"
const THEAD = "bg-muted/60 text-[11px] uppercase tracking-wide text-muted-foreground"

// A good example: its top risk (flood) differs from where to invest first (severe storms)
const EXAMPLE_HUB = "kansas_city"

/** The data's formulas use plain x and /; show them as × and ÷. */
const pretty = (f: string) => f.replace(/ x /g, " × ").replace(/ \/ /g, " ÷ ")

// Shown until /api/criteria answers (same text as scripts/build_database.py CRITERIA)
const FALLBACK: CriteriaDefinitions = {
  risk: {
    name: "Risk factor",
    also_called: "EAI (Expected Annual Impact)",
    unit: "expected closure days per year",
    formula: "Risk factor = closure days of all weather events in 1996-2025 (5 hazard groups) / 30 years",
    group_formula:
      "Group risk factor (group EAI) = closure days of the group's events in 1996-2025 / 30 years; the hub's risk factor is the sum of its 5 groups",
    meaning: "How many days a year weather is expected to close the hub. Higher = more exposed.",
  },
  investment_profitability: {
    name: "Investment profitability",
    also_called: "IPS (Investment Priority Score)",
    unit: "relative score, no unit (not a dollar return)",
    formula:
      "Investment profitability = the highest, over the 5 hazard groups, of: group risk factor x avoidable share x hub importance / (cost tier x time tier)",
    group_formula:
      "Group investment profitability (group IPS) = group risk factor x avoidable share x hub importance / (cost tier x time tier)",
    meaning:
      "How much closure time the best fix at this hub avoids for its cost and time, weighted by how important the hub is. Higher = invest sooner. The hazard group with the highest value is where to invest first.",
  },
}

function Criterion({
  n,
  def,
  result,
  children,
}: {
  n: number
  def: CriterionDefinition
  result: React.ReactNode
  children?: React.ReactNode
}) {
  return (
    <div className="flex flex-col gap-3 rounded-lg border bg-background p-4">
      <div>
        <div className="text-[11px] font-medium uppercase tracking-wide text-sky-700">Criterion {n}</div>
        <h3 className="text-base font-semibold tracking-tight">{def.name}</h3>
        <p className="mt-1 text-sm text-foreground/90">{def.meaning}</p>
      </div>
      <div className="rounded-md bg-muted/50 px-3 py-2 text-[13px] font-medium leading-relaxed">
        {pretty(def.formula)}
      </div>
      <ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">
        <li>Unit: {def.unit}.</li>
        <li>{result}</li>
        {children}
        <li>In the chat also called {def.also_called}.</li>
      </ul>
    </div>
  )
}

function Example({ hub }: { hub: HubSummary }) {
  const rows = GROUPS.map((g) => {
    const stored = hub.by_group?.[g]
    const r = RULES[g]
    const days = stored?.eai ?? hub.eai_by_group[g] ?? 0
    const avoidable = stored?.avoidable_share ?? r.avoidable
    const cost = stored?.cost_tier ?? r.cost
    const time = stored?.time_tier ?? r.time
    const ips = stored?.ips ?? (days * avoidable * hub.importance) / (cost * time)
    return { g, days, avoidable, cost, time, ips }
  })
  const best = rows.reduce((a, b) => (b.ips > a.ips ? b : a))
  const topRisk = rows.reduce((a, b) => (b.days > a.days ? b : a))
  const c = hub.criteria

  return (
    <div className="space-y-3 rounded-lg border border-sky-100 bg-sky-50/50 p-4">
      <h3 className="text-sm font-semibold">
        Example: {hub.city}, {hub.state} (hub importance {hub.importance})
      </h3>
      {c && (
        <div className="grid gap-2 text-xs sm:grid-cols-2">
          <div className="rounded-md border bg-background px-3 py-2">
            <div className="text-muted-foreground">Risk factor</div>
            <div className="text-lg font-semibold tabular-nums">{c.risk.value.toFixed(2)}</div>
            <div className="mt-1 leading-relaxed">{pretty(c.risk.calculation)}</div>
          </div>
          <div className="rounded-md border bg-background px-3 py-2">
            <div className="text-muted-foreground">Investment profitability</div>
            <div className="text-lg font-semibold tabular-nums">{c.investment_profitability.value.toFixed(2)}</div>
            <div className="mt-1 leading-relaxed">{pretty(c.investment_profitability.calculation)}</div>
          </div>
        </div>
      )}
      <p className="text-sm">
        {topRisk.g === best.g ? (
          <>{GROUP_LABELS[best.g]} drives both criteria: it is the top risk and the best place to invest first.</>
        ) : (
          <>
            {GROUP_LABELS[topRisk.g]} drives the risk factor (it closes this hub the most), but{" "}
            {GROUP_LABELS[best.g].toLowerCase()} drives the investment profitability: its fix avoids more closure days
            for its cost and time.
          </>
        )}
      </p>
      <div className="overflow-x-auto rounded-md border bg-background">
        <table className="w-full text-xs tabular-nums">
          <thead className={THEAD}>
            <tr>
              <th className={cn(TH, "text-left")}>Hazard</th>
              <th className={cn(TH, "text-right")}>Risk factor</th>
              <th className={cn(TH, "text-right")}>× Avoidable</th>
              <th className={cn(TH, "text-right")}>× Importance</th>
              <th className={cn(TH, "text-right whitespace-nowrap")}>÷ (Cost × Time)</th>
              <th className={cn(TH, "text-right")}>= Investment profitability</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const isBest = row.g === best.g && best.ips > 0
              const isTop = row.g === topRisk.g && topRisk.days > 0
              return (
                <tr key={row.g} className={cn("border-t", isBest && "bg-emerald-50 font-medium")}>
                  <td className="px-3 py-2 text-left whitespace-nowrap">
                    {GROUP_LABELS[row.g]}
                    {isTop && <div className="text-[11px] font-normal text-amber-700">top risk</div>}
                    {isBest && <div className="text-[11px] text-emerald-700">invest first</div>}
                  </td>
                  <td className="px-3 py-2 text-right">{row.days.toFixed(2)}</td>
                  <td className="px-3 py-2 text-right">{row.avoidable}</td>
                  <td className="px-3 py-2 text-right">{hub.importance}</td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">
                    {row.cost} × {row.time}
                  </td>
                  <td className="px-3 py-2 text-right">{row.ips.toFixed(2)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted-foreground">
        The hub's risk factor is the sum of the risk factor column. Its investment profitability is the highest value
        in the last column. The share avoided, the cost and time tiers and the importance are assumptions.
      </p>
    </div>
  )
}

export function HowItWorks() {
  const [hub, setHub] = useState<HubSummary | null>(null)
  const [criteria, setCriteria] = useState<CriteriaDefinitions>(FALLBACK)
  useEffect(() => {
    getHubs()
      .then((hubs) => setHub(hubs.find((h) => h.id === EXAMPLE_HUB) ?? null))
      .catch(() => setHub(null)) // the explanations still work without the example
    getCriteria()
      .then(setCriteria)
      .catch(() => undefined) // keep the built-in text
  }, [])

  return (
    <div className="space-y-6 rounded-xl border bg-card p-6 shadow-xs">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Two criteria: risk factor and investment profitability</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Every hub is judged on two separate criteria, both based on 30 years of weather history, 1996–2025. The risk
          factor says how exposed a hub is; the investment profitability says where money avoids the most closures.
          To see the values or a ranking of the hubs, ask in the chat.
        </p>
      </div>

      <div className="space-y-1.5 text-sm leading-relaxed">
        <h3 className="font-semibold">Both start from closure days</h3>
        <p className="text-foreground/90">
          We count the days with extreme weather at each hub, group them into events, then add the days needed to
          reopen: closure days = event days + recovery days. A 2-day severe flood plus 5 recovery days is 7 closure
          days.
        </p>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <Criterion
          n={1}
          def={criteria.risk}
          result={
            <>
              <span className="font-medium text-foreground">Top risk</span> is the hazard group with the most closure
              days per year.
            </>
          }
        >
          <li>Per hazard group: {pretty(criteria.risk.group_formula)}.</li>
        </Criterion>
        <Criterion
          n={2}
          def={criteria.investment_profitability}
          result={
            <>
              <span className="font-medium text-foreground">Invest first in</span> is the hazard group with the
              highest value.
            </>
          }
        >
          <li>Per hazard group: {pretty(criteria.investment_profitability.group_formula)}.</li>
        </Criterion>
      </div>

      {hub && <Example hub={hub} />}

      <details className="group text-sm">
        <summary className="flex w-fit cursor-pointer list-none items-center gap-1 font-medium text-sky-700 [&::-webkit-details-marker]:hidden">
          <ChevronRight className="size-4 transition-transform group-open:rotate-90" />
          Exact rules and data sources
        </summary>
        <div className="mt-4 space-y-4 leading-relaxed">
          <ul className="list-disc space-y-1 pl-5">
            <li>
              <span className="font-medium">Data:</span> daily weather from Open-Meteo (ERA5) at each city center, and
              official storm records from NOAA. Not updated live.
            </li>
            <li>
              <span className="font-medium">Hub importance (1–3):</span> number of main Interstates: 0–1 = 1, 2–3 = 2,
              4 or more = 3.
            </li>
            <li>
              <span className="font-medium">Effort (1–9):</span> cost level × time level. Cost: {COST_TIERS[1]} = 1,{" "}
              {COST_TIERS[2]} = 2, {COST_TIERS[3]} = 3. Time: {TIME_TIERS[1]} = 1, {TIME_TIERS[2]} = 2,{" "}
              {TIME_TIERS[3]} = 3.
            </li>
            <li>
              <span className="font-medium">Long events:</span> days up to one day apart are one event. One NOAA record
              counts for at most 7 days.
            </li>
            <li>
              <span className="font-medium">Names in the chat:</span> the risk factor is also called EAI (closure
              days / year), and the investment profitability is also called IPS.
            </li>
          </ul>
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full text-left text-xs">
              <thead className={THEAD}>
                <tr>
                  <th className={TH}>Hazard</th>
                  <th className={TH}>A day counts when (any of)</th>
                  <th className={TH}>Severe when</th>
                  <th className={TH}>Recovery days</th>
                  <th className={TH}>Standard fix</th>
                </tr>
              </thead>
              <tbody>
                {GROUPS.map((g) => {
                  const r = RULES[g]
                  return (
                    <tr key={g} className="border-t align-top">
                      <td className="px-3 py-2.5 font-medium">{GROUP_LABELS[g]}</td>
                      <td className="px-3 py-2.5">
                        <ul className="space-y-0.5">
                          {r.triggers.map((t) => (
                            <li key={t}>{t}</li>
                          ))}
                        </ul>
                      </td>
                      <td className="px-3 py-2.5">{r.severe}</td>
                      <td className="px-3 py-2.5 whitespace-nowrap">
                        {r.recovery[0]} moderate
                        <br />
                        {r.recovery[1]} severe
                      </td>
                      <td className="px-3 py-2.5">
                        {r.fix}
                        <div className="text-muted-foreground">
                          Cost {r.cost}, time {r.time}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      </details>
    </div>
  )
}
