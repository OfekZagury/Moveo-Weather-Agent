import { Fragment, useState } from "react";
import {
  GROUP_LABELS,
  type CriteriaDefinitions,
  type HazardGroup,
  type Ranking,
  type RankField,
} from "@/lib/api";
import { cn } from "@/lib/utils";

const GROUP_COLORS: Record<HazardGroup, string> = {
  winter: "bg-sky-400",
  tropical_cyclone: "bg-violet-500",
  flood: "bg-blue-600",
  severe_storms: "bg-amber-500",
  extreme_heat: "bg-rose-500",
};
const GROUPS = Object.keys(GROUP_COLORS) as HazardGroup[];

// How each score of the rank_hubs tool is named and shown. bar: a longer bar means more of it.
const FIELDS: Record<
  RankField,
  { label: string; format: (v: number) => string; bar?: boolean }
> = {
  eai: {
    label: "Risk factor (closure days / year)",
    format: (v) => v.toFixed(1),
    bar: true,
  },
  eai_after_fix: {
    label: "Closure days / year after the fix",
    format: (v) => v.toFixed(1),
    bar: true,
  },
  ips: {
    label: "Investment profitability",
    format: (v) => v.toFixed(2),
    bar: true,
  },
  annual_probability: {
    label: "Chance in a year",
    format: (v) => `${Math.round(v * 100)}%`,
    bar: true,
  },
  share_of_total: {
    label: "Share of the hub's closure days",
    format: (v) => `${Math.round(v * 100)}%`,
    bar: true,
  },
  severe_return_period_years: {
    label: "Years between severe events",
    format: (v) => v.toFixed(1),
  },
  trend_ratio: {
    label: "Trend (last 10 years vs 30-year average)",
    format: (v) => `${v.toFixed(2)}×`,
  },
};

const groupName = (r: Ranking) =>
  r.group === "all" ? "All hazards" : GROUP_LABELS[r.group];

function title(r: Ranking) {
  const what =
    r.level === "region" ? "Regions" : r.region ? `${r.region} hubs` : "Hubs";
  return `${what} by ${FIELDS[r.by].label.toLowerCase()}${r.order === "asc" ? ", lowest first" : ""}`;
}

// Used for rankings saved before the API sent the criteria definitions
const FALLBACK_CRITERIA: CriteriaDefinitions = {
  risk: {
    name: "Risk factor",
    also_called: "EAI",
    unit: "expected closure days per year",
    formula:
      "Risk factor = closure days of all weather events in 1996-2025 (5 hazard groups) / 30 years",
    group_formula: "",
    meaning: "",
  },
  investment_profitability: {
    name: "Investment profitability",
    also_called: "IPS",
    unit: "relative score, no unit (not a dollar return)",
    formula:
      "Investment profitability = the highest, over the 5 hazard groups, of: group risk factor x avoidable share x hub importance / (cost tier x time tier)",
    group_formula: "",
    meaning: "",
  },
};

/** The data's formulas use plain x and /; show them as × and ÷. */
const pretty = (f: string) => f.replace(/ x /g, " × ").replace(/ \/ /g, " ÷ ");

function Formulas({
  ranking,
  overview,
}: {
  ranking: Ranking;
  overview: boolean;
}) {
  const criteria = ranking.criteria ?? FALLBACK_CRITERIA;
  const lines = overview
    ? [criteria.risk.formula, criteria.investment_profitability.formula]
    : ranking.criterion
      ? [ranking.criterion.formula]
      : [];
  if (lines.length === 0) return null;
  return (
    <div className="space-y-0.5 border-t bg-sky-50/40 px-3 py-2 text-[11px] leading-relaxed text-foreground/80">
      {lines.map((l) => {
        const [name, ...rest] = pretty(l).split(" = ");
        return (
          <div key={l}>
            <span className="font-semibold text-foreground">{name}</span> ={" "}
            {rest.join(" = ")}
          </div>
        );
      })}
    </div>
  );
}

const TH = "px-3 py-2 font-medium";
const TD = "px-3 py-2";

/** Bar segments, as widths in % of the largest value in the table. */
function Bar({
  parts,
}: {
  parts: { group?: HazardGroup; width: number; title?: string }[];
}) {
  return (
    <div className="flex h-2 min-w-16 flex-1 overflow-hidden rounded-full bg-muted">
      {parts.map((p, i) => (
        <div
          key={p.group ?? i}
          className={p.group ? GROUP_COLORS[p.group] : "bg-sky-600"}
          style={{ width: `${p.width}%` }}
          title={p.title}
        />
      ))}
    </div>
  );
}

function Table({ ranking, showCalc }: { ranking: Ranking; showCalc: boolean }) {
  const { by, group, level, rows } = ranking;
  const field = FIELDS[by];
  // Hub totals: show the full picture of each hub (hazard mix, top risk, where to invest first)
  const overview = level === "hub" && group === "all";
  const max =
    Math.max(
      ...rows.map((r) => (overview ? (r.hub?.eai_total ?? 0) : (r.value ?? 0))),
    ) || 1;
  const lowConfidence = rows.some((r) => r.low_confidence);

  return (
    <>
      {overview && (
        <div className="flex flex-wrap gap-x-3 gap-y-1 px-3 pb-2.5 text-[11px] text-muted-foreground">
          {GROUPS.map((g) => (
            <span key={g} className="flex items-center gap-1.5">
              <span className={cn("size-2 rounded-sm", GROUP_COLORS[g])} />
              {GROUP_LABELS[g]}
            </span>
          ))}
        </div>
      )}
      <div className="overflow-x-auto border-t">
        <table className="w-full text-left text-xs">
          <thead className="bg-muted/60 text-[11px] text-muted-foreground">
            <tr>
              <th className={cn(TH, "w-8 text-center")}>#</th>
              <th className={TH}>{level === "region" ? "Region" : "Hub"}</th>
              {overview ? (
                <>
                  <th className={TH}>
                    <div className="text-foreground">Risk factor</div>
                    <div className="font-normal">
                      closure days / year · top risk
                    </div>
                  </th>
                  <th className={TH}>
                    <div className="text-foreground">
                      Investment profitability
                    </div>
                    <div className="font-normal">score · invest first in</div>
                  </th>
                </>
              ) : (
                <th className={TH}>
                  {field.label}
                  {level === "region" && " (average per hub)"}
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <Fragment key={r.hub_id ?? r.region}>
                <tr className="border-t">
                  <td
                    className={cn(
                      TD,
                      "text-center tabular-nums text-muted-foreground",
                    )}
                  >
                    {r.rank}
                  </td>
                  <td className={cn(TD, "whitespace-nowrap")}>
                    <div className="font-medium">
                      {r.hub ? `${r.hub.city}, ${r.hub.state}` : r.region}
                      {r.low_confidence && (
                        <span className="text-amber-700"> *</span>
                      )}
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      {r.hub
                        ? r.region
                        : `${r.hub_count} ${r.hub_count === 1 ? "hub" : "hubs"}`}
                    </div>
                  </td>
                  {overview && r.hub ? (
                    <>
                      <td
                        className={TD}
                        title={r.hub.criteria?.risk.calculation}
                      >
                        <div className="flex items-center gap-2">
                          <Bar
                            parts={GROUPS.map((g) => ({
                              group: g,
                              width: (r.hub!.eai_by_group[g] / max) * 100,
                              title: `${GROUP_LABELS[g]}: ${r.hub!.eai_by_group[g]} days / year`,
                            }))}
                          />
                          <span className="w-8 text-right font-semibold tabular-nums">
                            {FIELDS.eai.format(r.hub.eai_total)}
                          </span>
                        </div>
                        <div className="mt-0.5 text-[11px] text-muted-foreground">
                          {r.hub.top_risk_group
                            ? GROUP_LABELS[r.hub.top_risk_group]
                            : "–"}
                        </div>
                      </td>
                      <td
                        className={TD}
                        title={
                          r.hub.criteria?.investment_profitability.calculation
                        }
                      >
                        <div className="font-semibold tabular-nums">
                          {FIELDS.ips.format(r.hub.ips_max)}
                        </div>
                        <div className="mt-0.5 text-[11px] text-muted-foreground">
                          {r.hub.top_investment_group
                            ? GROUP_LABELS[r.hub.top_investment_group]
                            : "–"}
                        </div>
                      </td>
                    </>
                  ) : (
                    <td className={TD}>
                      <div className="flex items-center gap-2">
                        {field.bar && (
                          <Bar
                            parts={[
                              {
                                group: group === "all" ? undefined : group,
                                width: ((r.value ?? 0) / max) * 100,
                              },
                            ]}
                          />
                        )}
                        <span
                          className={cn(
                            "font-semibold tabular-nums",
                            field.bar && "w-9 text-right",
                          )}
                        >
                          {r.value === null ? "–" : field.format(r.value)}
                        </span>
                      </div>
                    </td>
                  )}
                </tr>
                {showCalc && overview && r.hub?.criteria && (
                  <tr className="bg-muted/30">
                    <td />
                    <td
                      colSpan={3}
                      className="px-3 pb-2 pt-0 text-[11px] leading-relaxed text-muted-foreground"
                    >
                      <div>
                        <span className="font-medium text-foreground">
                          Risk factor:
                        </span>{" "}
                        {pretty(r.hub.criteria.risk.calculation)}
                      </div>
                      <div>
                        <span className="font-medium text-foreground">
                          Investment profitability:
                        </span>{" "}
                        {pretty(
                          r.hub.criteria.investment_profitability.calculation,
                        )}
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {lowConfidence && (
        <p className="border-t px-3 py-2 text-[11px] text-muted-foreground">
          <span className="text-amber-700">*</span> Fewer than 3 events in 30
          years, so this score is uncertain.
        </p>
      )}
    </>
  );
}

/** The rankings behind an answer (one per rank_hubs call), one table at a time. */
export function RankingTable({
  rankings,
  onExplain,
}: {
  rankings: Ranking[];
  onExplain: () => void;
}) {
  const [selected, setSelected] = useState(0);
  const [showCalc, setShowCalc] = useState(false);
  const ranking = rankings[selected];
  const overview = ranking.level === "hub" && ranking.group === "all";
  const canShowCalc = overview && ranking.rows.some((r) => r.hub?.criteria);
  // Several rankings usually differ only by hazard; otherwise the tabs need the full title
  const onlyHazardDiffers =
    new Set(rankings.map(title)).size === 1 &&
    new Set(rankings.map((r) => r.group)).size === rankings.length;

  return (
    <div className="overflow-hidden rounded-lg border bg-card shadow-xs">
      {rankings.length > 1 && (
        <div className="flex flex-wrap gap-1 border-b bg-muted/40 p-1.5">
          {rankings.map((r, i) => (
            <button
              key={i}
              aria-pressed={i === selected}
              onClick={() => setSelected(i)}
              className={cn(
                "rounded-md px-2 py-1 text-xs font-medium text-muted-foreground",
                i === selected && "bg-background text-foreground shadow-xs",
              )}
            >
              {onlyHazardDiffers
                ? groupName(r)
                : `${title(r)} · ${groupName(r)}`}
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 px-3 py-2.5">
        <div className="text-sm font-medium">
          {title(ranking)}
          {ranking.group !== "all" && (
            <span className="font-normal text-muted-foreground">
              {" "}
              · {groupName(ranking)}
            </span>
          )}
        </div>
        <div className="flex gap-3 text-xs">
          {canShowCalc && (
            <button
              className="text-sky-700 underline-offset-2 hover:underline"
              aria-pressed={showCalc}
              onClick={() => setShowCalc((v) => !v)}
            >
              {showCalc ? "Hide calculations" : "Show calculations"}
            </button>
          )}
          <button
            className="text-sky-700 underline-offset-2 hover:underline"
            onClick={onExplain}
          >
            How is this calculated?
          </button>
        </div>
      </div>
      <Formulas ranking={ranking} overview={overview} />
      <Table ranking={ranking} showCalc={showCalc} />
    </div>
  );
}
