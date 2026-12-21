"""Build the agent's database files from the raw fetched data.

Run: python scripts/build_database.py
Inputs:  data/hubs.json, data/raw/weather_daily/<hub_id>.json, data/raw/storm_events/<year>.json
Outputs: data/hubs.json (adds scores + justification), data/hazard_years.json,
         data/events.json, data/weather_monthly.json

Implements the KPI logic in plan_files/Weather_data_plan.md:
  Step 0: disruption days -> events (duration, severity tier, recovery days, closure days)
  Factor 1: EAI = closure days / 30 years, per hazard group and per hub
  Factor 2: IPS = EAI x avoidable share x importance / (cost tier x time tier)
  Each hub gets two separate criteria (hubs.json "criteria"): the risk factor (total EAI) and the
  investment profitability (highest group IPS), each with its formula and the hub's own calculation.
Deterministic: the same raw data always gives the same output.
"""
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW_WEATHER = DATA / "raw" / "weather_daily"
RAW_STORMS = DATA / "raw" / "storm_events"

YEARS = list(range(1996, 2026))
N_YEARS = len(YEARS)
RECENT_YEARS = list(range(2016, 2026))
DATA_THROUGH = "2025-12-31"
GROUPS = ["winter", "tropical_cyclone", "flood", "severe_storms", "extreme_heat"]
GROUP_LABELS = {"winter": "Winter", "tropical_cyclone": "Tropical cyclone", "flood": "Flood",
                "severe_storms": "Severe storms", "extreme_heat": "Extreme heat"}

# --- Disruption thresholds (Hazards list) ---
SNOW_DAY_IN = 6.0             # snowfall >= 6" in a day
BLIZZARD_SNOW_IN = 4.0        # snow (>= 4") ...
BLIZZARD_GUST_MPH = 45.0      # ... with gusts >= 45 mph
COLD_MIN_F = -10.0            # min temperature <= -10 F
HEAVY_RAIN_IN = 3.0           # precipitation >= 3" in a day
GUST_MPH = 58.0               # wind gust >= 58 mph
TSTM_WIND_KT = 50.0           # Storm Events thunderstorm wind >= 50 kt (= 58 mph, NWS severe criterion)
HAIL_IN = 2.0                 # hail >= 2"
HEAT_MAX_F = 115.0            # max temperature >= 115 F
HEAT_INDEX_F = 115.0          # heat index (apparent temperature) >= 115 F
MAX_RECORD_DAYS = 7           # a long Storm Events record (e.g. a river flood) counts at most 7 days

# --- Severity tiers and recovery days (KPI Step 0) ---
SEVERE_SNOW_EVENT_IN = 12.0
SEVERE_FLOOD_DAYS = 3          # a flood event with >= 3 disruption days is Severe
SEVERE_TROPICAL_GUST_MPH = 74.0  # hurricane-force model gust during a tropical event = Severe
SEVERE_GUST_MPH = 75.0
SEVERE_DAMAGE_USD = 1_000_000
SEVERE_HEAT_DAYS = 3
RECOVERY_DAYS = {"winter": (1, 3), "tropical_cyclone": (2, 7), "flood": (1, 5),
                 "severe_storms": (0, 3), "extreme_heat": (0, 1)}   # (moderate, severe)

# --- Fixes table (KPI Factor 2) ---
FIXES = {
    "winter": ("Backup generator, roof snow-load reinforcement, snow and ice removal contract", 0.3, 2, 1),
    "tropical_cyclone": ("Wind-rated roof and doors, shutters, backup generator", 0.3, 3, 3),
    "flood": ("Flood barriers, raised electrical and equipment, drainage", 0.5, 2, 2),
    "severe_storms": ("Roof and door hardening, backup generator", 0.7, 2, 2),
    "extreme_heat": ("Backup generator, cooling for staff", 0.8, 1, 1),
}
COST_TIERS = {1: "under $100k", 2: "$100k-$1M", 3: "over $1M"}

# --- The two criteria shown for every hub (definitions stored at the top of hubs.json) ---
CRITERIA = {
    "risk": {
        "name": "Risk factor",
        "also_called": "EAI (Expected Annual Impact)",
        "field": "scores.eai_total",
        "unit": "expected closure days per year",
        "formula": "Risk factor = closure days of all weather events in 1996-2025 (5 hazard groups) / 30 years",
        "group_formula": "Group risk factor (group EAI) = closure days of the group's events in 1996-2025 / 30 years; "
                         "the hub's risk factor is the sum of its 5 groups",
        "closure_days": "Closure days of an event = event days + recovery days (by hazard group and severity)",
        "meaning": "How many days a year weather is expected to close the hub. Higher = more exposed.",
    },
    "investment_profitability": {
        "name": "Investment profitability",
        "also_called": "IPS (Investment Priority Score)",
        "field": "scores.ips_max",
        "unit": "relative score, no unit (not a dollar return)",
        "formula": "Investment profitability = the highest, over the 5 hazard groups, of: group risk factor x "
                   "avoidable share x hub importance / (cost tier x time tier)",
        "group_formula": "Group investment profitability (group IPS) = group risk factor x avoidable share x "
                         "hub importance / (cost tier x time tier)",
        "meaning": "How much closure time the best fix at this hub avoids for its cost and time, weighted by "
                   "how important the hub is. Higher = invest sooner. The hazard group with the highest value "
                   "is where to invest first.",
    },
}
TIME_TIERS = {1: "under 3 months", 2: "3-12 months", 3: "over 12 months"}
LOW_CONFIDENCE_EVENTS = 3
DESCRIPTION_CHARS = 300

STORM_TYPES = {
    "Ice Storm": ("winter", "ice"),
    "Blizzard": ("winter", "blizzard"),
    "Winter Storm": ("winter", "winter_storm"),
    "Extreme Cold/Wind Chill": ("winter", "cold"),
    "Hurricane (Typhoon)": ("tropical_cyclone", "hurricane"),
    "Hurricane": ("tropical_cyclone", "hurricane"),
    "Tropical Storm": ("tropical_cyclone", "tropical_storm"),
    "Flash Flood": ("flood", "flash"),
    "Flood": ("flood", "river"),
    "Coastal Flood": ("flood", "coastal"),
    "Storm Surge/Tide": ("flood", "coastal"),
    "Tornado": ("severe_storms", "tornado"),
    "Hail": ("severe_storms", "hail"),
    "Thunderstorm Wind": ("severe_storms", "wind"),
}


def parse_damage(text):
    """'10.00K' -> 10000.0, '1.5M' -> 1500000.0, '' -> None."""
    m = re.fullmatch(r"\s*([\d.]+)\s*([KMB]?)\s*", text or "")
    if not m:
        return None
    return float(m.group(1)) * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9}[m.group(2)]


def to_float(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def tornado_rating(scale):
    """'EF2' / 'F2' -> 2; 'EFU' / '' -> None."""
    m = re.fullmatch(r"E?F(\d)", (scale or "").strip())
    return int(m.group(1)) if m else None


def day_range(start, end):
    s, e = date.fromisoformat(start), date.fromisoformat(end or start)
    if e < s:
        e = s
    e = min(e, s + timedelta(days=MAX_RECORD_DAYS - 1))
    return [(s + timedelta(days=i)).isoformat() for i in range((e - s).days + 1)]


# ---------------------------------------------------------------- disruption days

def weather_disruption_days(daily):
    """Return {group: {date: [trigger dicts]}} from Open-Meteo daily data."""
    out = defaultdict(lambda: defaultdict(list))
    for i, d in enumerate(daily["time"]):
        if not (YEARS[0] <= int(d[:4]) <= YEARS[-1]):
            continue
        tmax, tmin = daily["temperature_2m_max"][i], daily["temperature_2m_min"][i]
        heat_idx, precip = daily["apparent_temperature_max"][i], daily["precipitation_sum"][i]
        snow, gust = daily["snowfall_sum"][i], daily["wind_gusts_10m_max"][i]

        def add(group, typ, text, value):
            out[group][d].append({"source": "open_meteo", "type": typ, "trigger": text, "value": value})

        if snow is not None and snow >= SNOW_DAY_IN:
            add("winter", "snow", f"Snowfall {snow:.1f} in", snow)
        if snow is not None and gust is not None and snow >= BLIZZARD_SNOW_IN and gust >= BLIZZARD_GUST_MPH:
            add("winter", "blizzard", f"Snow {snow:.1f} in with gusts {gust:.0f} mph", snow)
        if tmin is not None and tmin <= COLD_MIN_F:
            add("winter", "cold", f"Min temperature {tmin:.0f}°F", tmin)
        if precip is not None and precip >= HEAVY_RAIN_IN:
            add("flood", "heavy_rain", f"Precipitation {precip:.2f} in", precip)
        if gust is not None and gust >= GUST_MPH:
            add("severe_storms", "wind", f"Wind gust {gust:.0f} mph", gust)
        if tmax is not None and tmax >= HEAT_MAX_F:
            add("extreme_heat", "heat", f"Max temperature {tmax:.0f}°F", tmax)
        if heat_idx is not None and heat_idx >= HEAT_INDEX_F:
            add("extreme_heat", "heat", f"Heat index {heat_idx:.0f}°F", heat_idx)
    return out


def storm_disruption_days(records):
    """Return {group: {date: [trigger dicts]}} from the hub's Storm Events records."""
    out = defaultdict(lambda: defaultdict(list))
    for r in records:
        if r["event_type"] not in STORM_TYPES or not r["begin_date"]:
            continue
        group, typ = STORM_TYPES[r["event_type"]]
        mag = to_float(r["magnitude"])
        extra = {}
        if typ == "hail":
            if mag is None or mag < HAIL_IN:
                continue
            text = f"Hail {mag:.2f} in"
        elif typ == "wind":
            if mag is None or mag < TSTM_WIND_KT:
                continue
            extra["gust_mph"] = round(mag * 1.15)
            text = f"Thunderstorm wind {mag * 1.15:.0f} mph"
        elif typ == "tornado":
            rating = tornado_rating(r["tor_f_scale"])
            if rating is None or rating < 1:
                continue
            extra["rating"] = rating
            dist = f", {r['distance_mi']} mi from the hub" if r.get("distance_mi") is not None else ""
            text = f"Tornado {r['tor_f_scale']}{dist}"
        else:
            area = r["cz_name"].title()
            text = (f"{r['event_type']} event {r['distance_mi']} mi from the hub" if r.get("distance_mi") is not None
                    else f"{r['event_type']} event recorded in {area}")
        trigger = {"source": "storm_events", "type": typ, "trigger": text, "value": mag,
                   "event_id": r["event_id"], "damage_usd": parse_damage(r["damage_property"]),
                   "narrative": (r["event_narrative"] or r["episode_narrative"] or "").strip(), **extra}
        for d in day_range(r["begin_date"], r["end_date"]):
            if YEARS[0] <= int(d[:4]) <= YEARS[-1]:
                out[group][d].append(trigger)
    return out


# ---------------------------------------------------------------- events (Step 0)

def group_days_into_events(days):
    """Consecutive disruption days (1-day gaps merged) -> list of lists of dates."""
    events, current = [], []
    for d in sorted(days):
        if current and (date.fromisoformat(d) - date.fromisoformat(current[-1])).days > 2:
            events.append(current)
            current = []
        current.append(d)
    if current:
        events.append(current)
    return events


def classify(group, triggers, n_days, snow_by_day, gust_max):
    types = Counter(t["type"] for t in triggers)
    if group == "winter":
        snow_total = sum(snow_by_day.values())
        severe = snow_total >= SEVERE_SNOW_EVENT_IN or "blizzard" in types or "ice" in types
    elif group == "tropical_cyclone":
        # NOAA often records a hurricane as a Tropical Storm away from landfall: hurricane-force model gusts count too
        severe = "hurricane" in types or gust_max >= SEVERE_TROPICAL_GUST_MPH
    elif group == "flood":
        # A "Flood" (river / areal) record alone is moderate; severe needs coastal flooding, >= $1M damage
        # or a long event (>= 3 disruption days)
        severe = ("coastal" in types or n_days >= SEVERE_FLOOD_DAYS or
                  any((t.get("damage_usd") or 0) >= SEVERE_DAMAGE_USD for t in triggers))
    elif group == "severe_storms":
        severe = (any((t.get("rating") or 0) >= 2 for t in triggers) or
                  any(t["type"] == "wind" and t["source"] == "open_meteo" and t["value"] >= SEVERE_GUST_MPH
                      for t in triggers) or
                  any((t.get("gust_mph") or 0) >= SEVERE_GUST_MPH for t in triggers))
    else:  # extreme_heat
        severe = n_days >= SEVERE_HEAT_DAYS
    return "severe" if severe else "moderate"


def main_type(group, triggers, severity):
    priority = {"winter": ["ice", "blizzard", "snow", "winter_storm", "cold"], "tropical_cyclone": ["hurricane", "tropical_storm"],
                "flood": ["coastal", "river", "flash", "heavy_rain"], "severe_storms": ["tornado", "hail", "wind"],
                "extreme_heat": ["heat"]}[group]
    present = {t["type"] for t in triggers}
    return next(p for p in priority if p in present)


def build_events(hub, group, days_map, weather_daily_index):
    events = []
    for dates in group_days_into_events(days_map.keys()):
        triggers = [t for d in dates for t in days_map[d]]
        start, end = dates[0], dates[-1]
        duration = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
        snow_by_day, gust_max = {}, 0.0
        for d in dates:
            i = weather_daily_index.get(d)
            if i is not None:
                snow_by_day[d] = weather_daily_index["__snow"][i] or 0
                gust_max = max(gust_max, weather_daily_index["__gust"][i] or 0)
        severity = classify(group, triggers, len(dates), snow_by_day, gust_max)
        recovery = RECOVERY_DAYS[group][1 if severity == "severe" else 0]
        storm = [t for t in triggers if t["source"] == "storm_events"]
        unique_storm = {t["event_id"]: t for t in storm}.values()
        damages = [t["damage_usd"] for t in unique_storm if t["damage_usd"] is not None]
        typ = main_type(group, triggers, severity)
        main_trigger = max((t for t in triggers if t["type"] == typ),
                           key=lambda t: abs(t["value"]) if t["value"] is not None else 0)
        best = max(unique_storm, key=lambda t: (t["damage_usd"] or 0, len(t["narrative"])), default=None)
        sources = sorted({t["source"] for t in triggers})
        events.append({
            "id": f"{hub['id']}-{group}-{start}",
            "hub_id": hub["id"],
            "group": group,
            "type": typ,
            "start": start,
            "end": end,
            "duration_days": duration,
            "severity": severity,
            "recovery_days": recovery,
            "closure_days": duration + recovery,
            "trigger": main_trigger["trigger"],
            "damage_usd": round(sum(damages)) if damages else None,
            "source": sources[0] if len(sources) == 1 else "both",
            "storm_event_ids": sorted(t["event_id"] for t in unique_storm),
            "description": (best["narrative"][:DESCRIPTION_CHARS] or None) if best else None,
        })
    return events


# ---------------------------------------------------------------- scores

def r2(x):
    return None if x is None else round(x, 2)


def group_scores(events, importance, eai_total=None):
    years_with = {int(e["start"][:4]) for e in events}
    severe_years = {int(e["start"][:4]) for e in events if e["severity"] == "severe"}
    eai = sum(e["closure_days"] for e in events) / N_YEARS
    recent = sum(e["closure_days"] for e in events if int(e["start"][:4]) in RECENT_YEARS) / len(RECENT_YEARS)
    p = len(years_with) / N_YEARS
    p_severe = len(severe_years) / N_YEARS
    return {
        "eai": eai, "annual_probability": p,
        "return_period_years": (1 / p) if p else None,
        "severe_return_period_years": (1 / p_severe) if p_severe else None,
        "eai_last_10y": recent, "trend_ratio": (recent / eai) if eai else None,
        "events_30y": len(events), "severe_events_30y": sum(e["severity"] == "severe" for e in events),
        "low_confidence": len(events) < LOW_CONFIDENCE_EVENTS,
    }


def hub_scores(hub, events_by_group):
    importance = hub["importance"]
    by_group = {g: group_scores(events_by_group.get(g, []), importance) for g in GROUPS}
    eai_total = sum(s["eai"] for s in by_group.values())
    for g, s in by_group.items():
        fix, avoidable, cost, time_ = FIXES[g]
        s["share_of_total"] = (s["eai"] / eai_total) if eai_total else None
        s["eai_after_fix"] = s["eai"] * (1 - avoidable)
        s["ips"] = s["eai"] * avoidable * importance / (cost * time_)
        s.update({"fix": fix, "avoidable_share": avoidable, "cost_tier": cost, "time_tier": time_})
    ordered = {}
    for g, s in by_group.items():
        ordered[g] = {k: (r2(v) if isinstance(v, float) else v) for k, v in {
            "eai": s["eai"], "ips": s["ips"], "annual_probability": s["annual_probability"],
            "return_period_years": s["return_period_years"],
            "severe_return_period_years": s["severe_return_period_years"],
            "eai_last_10y": s["eai_last_10y"], "trend_ratio": s["trend_ratio"],
            "share_of_total": s["share_of_total"], "eai_after_fix": s["eai_after_fix"],
            "events_30y": s["events_30y"], "severe_events_30y": s["severe_events_30y"],
            "fix": s["fix"], "avoidable_share": s["avoidable_share"],
            "cost_tier": s["cost_tier"], "time_tier": s["time_tier"],
            "low_confidence": s["low_confidence"]}.items()}
    best_ips = max(GROUPS, key=lambda g: by_group[g]["ips"])
    return {"eai_total": r2(eai_total), "ips_max": r2(by_group[best_ips]["ips"]),
            "top_investment_group": best_ips, "by_group": ordered}


def hub_criteria(hub, scores, events):
    """The hub's two criteria: value, the hazard group behind it, and the calculation with the hub's numbers."""
    closure = {g: sum(e["closure_days"] for e in events if e["group"] == g) for g in GROUPS}
    bg = scores["by_group"]
    top_risk = max(GROUPS, key=lambda g: bg[g]["eai"])
    g = scores["top_investment_group"]
    s = bg[g]
    return {
        "risk": {
            "value": scores["eai_total"],
            "unit": CRITERIA["risk"]["unit"],
            "top_group": top_risk,
            "calculation": f"{sum(closure.values())} closure days in 1996-2025 / {N_YEARS} years = "
                           f"{scores['eai_total']:.2f} closure days per year",
            "by_group_calculation": {gr: f"{closure[gr]} / {N_YEARS} = {bg[gr]['eai']:.2f}" for gr in GROUPS},
        },
        "investment_profitability": {
            "value": scores["ips_max"],
            "unit": CRITERIA["investment_profitability"]["unit"],
            "best_group": g,
            "fix": s["fix"],
            "calculation": f"{GROUP_LABELS[g]}: ({closure[g]} closure days / {N_YEARS} years) x "
                           f"{s['avoidable_share']} avoidable x importance {hub['importance']} / "
                           f"(cost tier {s['cost_tier']} x time tier {s['time_tier']}) = {scores['ips_max']:.2f}",
            "by_group": {gr: bg[gr]["ips"] for gr in GROUPS},
        },
    }


def justification(hub, scores, events):
    bg = scores["by_group"]
    ranked = sorted(GROUPS, key=lambda g: -bg[g]["eai"])
    top, second = ranked[0], ranked[1]
    t = bg[top]
    top_events = sorted(events, key=lambda e: (-e["closure_days"], e["start"]))[:3]
    parts = [f"Risk factor {scores['eai_total']:.2f}: {hub['city']} is expected to be closed by weather about "
             f"{scores['eai_total']:.1f} days a year (based on 1996-2025)."]
    if t["eai"] > 0:
        rp = f", about 1 in {t['return_period_years']:.1f} years" if t["return_period_years"] else ""
        parts.append(f"The main driver is {GROUP_LABELS[top].lower()} ({t['share_of_total']:.0%} of the total, "
                     f"{t['eai']:.1f} days a year): {t['events_30y']} events in 30 years, "
                     f"{t['severe_events_30y']} of them severe, in {t['annual_probability']:.0%} of years{rp}.")
        if t["trend_ratio"] is not None:
            direction = "higher than" if t["trend_ratio"] > 1.1 else "lower than" if t["trend_ratio"] < 0.9 else "about the same as"
            parts.append(f"In 2016-2025 it was {direction} the 30-year average ({t['trend_ratio']:.1f}x).")
    if bg[second]["eai"] > 0:
        parts.append(f"Second: {GROUP_LABELS[second].lower()} ({bg[second]['share_of_total']:.0%}, "
                     f"{bg[second]['eai']:.1f} days a year).")
    if top_events:
        e = top_events[0]
        parts.append(f"Worst event: {GROUP_LABELS[e['group']].lower()} ({e['type']}) starting {e['start']}, "
                     f"{e['closure_days']} closure days ({e['trigger']}).")
    low = [GROUP_LABELS[g].lower() for g in GROUPS if bg[g]["low_confidence"] and bg[g]["events_30y"] > 0]
    if low:
        parts.append(f"Low confidence (fewer than {LOW_CONFIDENCE_EVENTS} events in 30 years): {', '.join(low)}.")

    g = scores["top_investment_group"]
    s = bg[g]
    if s["ips"] > 0:
        avoided = s["eai"] - s["eai_after_fix"]
        investment = (f"Investment profitability {s['ips']:.2f}: the best investment is {s['fix'].lower()} "
                      f"against {GROUP_LABELS[g].lower()}. "
                      f"It could avoid about {avoided:.1f} of {s['eai']:.1f} closure days a year "
                      f"({s['avoidable_share']:.0%} avoidable share). Cost tier {s['cost_tier']} "
                      f"({COST_TIERS[s['cost_tier']]}), time tier {s['time_tier']} ({TIME_TIERS[s['time_tier']]}). "
                      f"Hub importance {hub['importance']} of 3. Avoidable shares and tiers are starting assumptions.")
    else:
        investment = "No hazard group has recorded closure days, so no investment is prioritized."
    return {"top_risk_group": top, "top_event_ids": [e["id"] for e in top_events],
            "risk_text": " ".join(parts), "investment_text": investment}


# ---------------------------------------------------------------- monthly weather

def monthly_weather(daily):
    months = defaultdict(lambda: Counter())
    sums = defaultdict(lambda: defaultdict(float))
    for i, d in enumerate(daily["time"]):
        if not (YEARS[0] <= int(d[:4]) <= YEARS[-1]):
            continue
        m = d[:7]
        snow = daily["snowfall_sum"][i] or 0
        precip = daily["precipitation_sum"][i] or 0
        tmax, tmin = daily["temperature_2m_max"][i], daily["temperature_2m_min"][i]
        c = months[m]
        c["days"] += 1
        c["snow_days"] += snow >= 0.1
        c["precip_days"] += precip >= 0.1
        c["days_max_ge_90f"] += tmax is not None and tmax >= 90
        c["days_min_le_32f"] += tmin is not None and tmin <= 32
        sums[m]["snowfall_in"] += snow
        sums[m]["precip_in"] += precip
        if tmax is not None:
            sums[m]["tmax"] += tmax
            c["n_tmax"] += 1
        if tmin is not None:
            sums[m]["tmin"] += tmin
            c["n_tmin"] += 1
    rows = []
    for m in sorted(months):
        c, s = months[m], sums[m]
        rows.append({"month": m, "days": c["days"], "snow_days": c["snow_days"], "precip_days": c["precip_days"],
                     "days_max_ge_90f": c["days_max_ge_90f"], "days_min_le_32f": c["days_min_le_32f"],
                     "snowfall_in": round(s["snowfall_in"], 2), "precip_in": round(s["precip_in"], 2),
                     "avg_max_f": round(s["tmax"] / c["n_tmax"], 1) if c["n_tmax"] else None,
                     "avg_min_f": round(s["tmin"] / c["n_tmin"], 1) if c["n_tmin"] else None})
    return rows


# ---------------------------------------------------------------- main

def write_json(path, obj, compact=False):
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) if compact else \
        json.dumps(obj, ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


def main():
    hubs_doc = json.loads((DATA / "hubs.json").read_text(encoding="utf-8"))
    hubs = hubs_doc["hubs"]

    missing = [h["id"] for h in hubs if not (RAW_WEATHER / f"{h['id']}.json").exists()]
    if missing:
        sys.exit(f"Missing daily weather for {missing}: run scripts/fetch_weather.py first")
    storm_files = [RAW_STORMS / f"{y}.json" for y in YEARS]
    if not all(p.exists() for p in storm_files):
        sys.exit("Missing Storm Events years: run scripts/fetch_storm_events.py first")

    records_by_hub = defaultdict(list)
    for p in storm_files:
        for r in json.loads(p.read_text(encoding="utf-8"))["records"]:
            records_by_hub[r["hub_id"]].append(r)

    today = date.today().isoformat()
    all_events, hazard_years, weather_monthly = [], {}, {}
    for hub in hubs:
        daily = json.loads((RAW_WEATHER / f"{hub['id']}.json").read_text(encoding="utf-8"))["daily"]
        index = {d: i for i, d in enumerate(daily["time"])}
        index["__snow"] = daily["snowfall_sum"]
        index["__gust"] = daily["wind_gusts_10m_max"]
        w_days = weather_disruption_days(daily)
        s_days = storm_disruption_days(records_by_hub[hub["id"]])

        events_by_group = {}
        for g in GROUPS:
            days_map = defaultdict(list)
            for src in (w_days, s_days):
                for d, triggers in src.get(g, {}).items():
                    days_map[d].extend(triggers)
            events_by_group[g] = build_events(hub, g, days_map, index)

        hub_events = [e for g in GROUPS for e in events_by_group[g]]
        scores = hub_scores(hub, events_by_group)
        hub["scores"] = scores
        hub["criteria"] = hub_criteria(hub, scores, hub_events)
        hub["justification"] = justification(hub, scores, hub_events)
        all_events.extend(hub_events)

        hy = {}
        for g in GROUPS:
            per_year = {str(y): {"events": 0, "disruption_days": 0, "severe_events": 0, "closure_days": 0} for y in YEARS}
            for e in events_by_group[g]:
                row = per_year[e["start"][:4]]
                row["events"] += 1
                row["severe_events"] += e["severity"] == "severe"
                row["closure_days"] += e["closure_days"]
            days_map = set(w_days.get(g, {})) | set(s_days.get(g, {}))
            for d in days_map:
                per_year[d[:4]]["disruption_days"] += 1
            hy[g] = per_year
        hazard_years[hub["id"]] = hy
        weather_monthly[hub["id"]] = monthly_weather(daily)

        print(f"{hub['id']:13} EAI {scores['eai_total']:6.2f} days/yr  " +
              "  ".join(f"{g[:6]} {scores['by_group'][g]['eai']:5.2f}" for g in GROUPS) +
              f"  | best IPS {scores['ips_max']:.2f} ({scores['top_investment_group']})")

    stamp = {"last_update": today, "data_through": DATA_THROUGH}
    hubs_doc.update(stamp)
    hubs_doc["criteria"] = CRITERIA
    write_json(DATA / "hubs.json", hubs_doc)
    write_json(DATA / "hazard_years.json", {**stamp, "hubs": hazard_years}, compact=True)
    all_events.sort(key=lambda e: (e["hub_id"], e["start"], e["group"]))
    write_json(DATA / "events.json", {**stamp, "events": all_events}, compact=True)
    write_json(DATA / "weather_monthly.json", {**stamp, "hubs": weather_monthly}, compact=True)

    sizes = {p: (DATA / p).stat().st_size / 1e6 for p in
             ["hubs.json", "hazard_years.json", "events.json", "weather_monthly.json"]}
    print(f"\n{len(all_events)} events. File sizes (MB): " + ", ".join(f"{k} {v:.2f}" for k, v in sizes.items()))


if __name__ == "__main__":
    main()
