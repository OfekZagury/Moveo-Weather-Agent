"""The agent's 7 tools.

Tools 1-6 read the database JSON files in data/ (loaded once) and filter / sort / sum them
in plain Python: deterministic, no LLM. Tool 7 is the only live API call (Open-Meteo).
Every tool returns a dict with `data_through`, so the agent knows how old the data is.
Invalid input raises ToolError; the agent loop sends its message back to the model.
"""
import json
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

GROUPS = ["winter", "tropical_cyclone", "flood", "severe_storms", "extreme_heat"]
REGIONS = ["Midwest", "Northeast", "South", "West"]
RANK_FIELDS = ["eai", "ips", "annual_probability", "severe_return_period_years", "trend_ratio",
               "share_of_total", "eai_after_fix"]
GROUP_ONLY_FIELDS = set(RANK_FIELDS) - {"eai", "ips"}
EVENT_SORT = ["closure_days", "damage_usd", "duration_days", "start"]
EVENT_TYPES = ["snow", "blizzard", "winter_storm", "cold", "ice", "hurricane", "tropical_storm", "flash", "river", "coastal",
               "heavy_rain", "tornado", "hail", "wind", "heat"]
LIVE_VARIABLES = {"temperature_2m_max": "°F", "temperature_2m_min": "°F", "apparent_temperature_max": "°F",
                  "precipitation_sum": "inch", "snowfall_sum": "inch", "wind_gusts_10m_max": "mph"}
OPERATORS = {">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, "<": lambda a, b: a < b}
SEASONS = {"winter (Dec-Feb)": [12, 1, 2], "spring (Mar-May)": [3, 4, 5], "summer (Jun-Aug)": [6, 7, 8],
           "fall (Sep-Nov)": [9, 10, 11]}
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
FIRST_YEAR = 1996
OPEN_METEO_DELAY_DAYS = 5


class ToolError(Exception):
    """Invalid tool input. The message is returned to the model as an error tool result."""


# ------------------------------------------------------------------ data loading

@lru_cache(maxsize=None)
def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def hubs_doc():
    return _load("hubs.json")


def hubs_by_id():
    return {h["id"]: h for h in hubs_doc()["hubs"]}


def hub_ids():
    return [h["id"] for h in hubs_doc()["hubs"]]


def data_through():
    return hubs_doc().get("data_through", "unknown")


def _round(x, n=2):
    return None if x is None else round(x, n)


def _select_hubs(hub_ids_=None, region=None):
    """hub_ids, or all hubs of a region, or all hubs."""
    if hub_ids_ and region:
        raise ToolError("Give either hub_ids or region, not both.")
    hubs = hubs_by_id()
    if hub_ids_:
        unknown = [h for h in hub_ids_ if h not in hubs]
        if unknown:
            raise ToolError(f"Unknown hub ids {unknown}. Valid hub ids: {list(hubs)}")
        return [hubs[h] for h in hub_ids_]
    if region:
        if region not in REGIONS:
            raise ToolError(f"Unknown region {region!r}. Valid regions: {REGIONS}")
        return [h for h in hubs.values() if h["region"] == region]
    return list(hubs.values())


def _check_group(group, allow_all=False):
    if group is None or (allow_all and group == "all"):
        return
    if group not in GROUPS:
        raise ToolError(f"Unknown hazard group {group!r}. Valid groups: {GROUPS}")


def _last_month():
    return data_through()[:7]


def _check_month(m, name):
    try:
        date.fromisoformat(m + "-01")
    except (TypeError, ValueError):
        raise ToolError(f"{name} must be YYYY-MM, got {m!r}")
    if m < f"{FIRST_YEAR}-01" or m > _last_month():
        raise ToolError(f"{name} {m} is outside the stored data ({FIRST_YEAR}-01 to {_last_month()}). "
                        "Use query_live_weather for dates after data_through.")


# ------------------------------------------------------------------ 1. find_hubs

def find_hubs(name=None, region=None):
    hubs = list(hubs_by_id().values())
    if region:
        if region not in REGIONS:
            raise ToolError(f"Unknown region {region!r}. Valid regions: {REGIONS}")
        hubs = [h for h in hubs if h["region"] == region]
    if name:
        q = name.strip().lower()
        hubs = [h for h in hubs if q in h["city"].lower() or q in h["id"] or q == h["state"].lower()]
    result = [{"hub_id": h["id"], "city": h["city"], "state": h["state"], "region": h["region"],
               "importance": h["importance"], "interstates": h["interstates"]} for h in hubs]
    out = {"data_through": data_through(), "hubs": result}
    if name and not result:
        out["note"] = (f"{name!r} is not one of the {len(hubs_by_id())} hubs. "
                       f"Hubs: {[h['city'] for h in hubs_by_id().values()]}")
    return out


# ------------------------------------------------------------------ 2. rank_hubs

def rank_hubs(by, group="all", region=None, level="hub", order="desc", low_confidence=None, top_n=15):
    if by not in RANK_FIELDS:
        raise ToolError(f"Unknown 'by' {by!r}. Valid: {RANK_FIELDS}")
    group = group or "all"
    _check_group(group, allow_all=True)
    if group == "all" and by in GROUP_ONLY_FIELDS:
        raise ToolError(f"'by'={by!r} needs a hazard group (one of {GROUPS}), not 'all'.")
    if group == "all" and low_confidence is not None:
        raise ToolError("The low_confidence filter needs a hazard group, not 'all'.")
    if level not in ("hub", "region"):
        raise ToolError("level must be 'hub' or 'region'.")
    if order not in ("desc", "asc"):
        raise ToolError("order must be 'desc' or 'asc'.")

    rows = []
    for h in _select_hubs(region=region):
        s = h["scores"]
        if group == "all":
            value = s["eai_total"] if by == "eai" else s["ips_max"]
            eai, low = s["eai_total"], None
        else:
            g = s["by_group"][group]
            value, eai, low = g[by], g["eai"], g["low_confidence"]
            if low_confidence is not None and low != low_confidence:
                continue
        rows.append({"hub_id": h["id"], "city": h["city"], "region": h["region"], "value": value,
                     "eai": eai, "low_confidence": low})

    if level == "region":
        by_region = defaultdict(list)
        for r in rows:
            by_region[r["region"]].append(r)
        rows = []
        for reg, rs in by_region.items():
            vals = [r["value"] for r in rs if r["value"] is not None]
            rows.append({"region": reg, "value": _round(sum(vals) / len(vals)) if vals else None,
                         "hub_count": len(rs), "hubs": [r["hub_id"] for r in rs]})

    present = [r for r in rows if r["value"] is not None]
    missing = [r for r in rows if r["value"] is None]
    present.sort(key=lambda r: r["value"], reverse=(order == "desc"))
    ranked = (present + missing)[:max(1, top_n)]
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    out = {"data_through": data_through(), "by": by, "group": group, "level": level, "order": order,
           "ranking": ranked}
    criterion = _criterion(by, group)
    if criterion:
        out["criterion"] = criterion
    if level == "region":
        out["note"] = "Region value = average over the region's hubs (regions have different numbers of hubs)."
    if missing:
        out["note_missing"] = f"{len(missing)} entries have no value for {by!r} (e.g. no events in 30 years)."
    return out


def _criterion(by, group):
    """Name, unit and formula of the criterion a ranking uses (risk factor or investment profitability)."""
    key = {"eai": "risk", "ips": "investment_profitability"}.get(by)
    if not key:
        return None
    d = hubs_doc()["criteria"][key]
    if group == "all":
        return {"name": d["name"], "unit": d["unit"], "formula": d["formula"]}
    return {"name": f"{d['name']} ({group} only)", "unit": d["unit"], "formula": d["group_formula"]}


# ------------------------------------------------------------------ 3. get_hub_risk

def get_hub_risk(hub_ids, groups=None):
    if not hub_ids:
        raise ToolError("hub_ids is required.")
    for g in groups or []:
        _check_group(g)
    out = []
    for h in _select_hubs(hub_ids_=hub_ids):
        s = h["scores"]
        by_group = {g: {**v, "closure_days_avoided_per_year": _round(v["eai"] - v["eai_after_fix"])}
                    for g, v in s["by_group"].items() if not groups or g in groups}
        out.append({"hub_id": h["id"], "city": h["city"], "state": h["state"], "region": h["region"],
                     "importance": h["importance"], "criteria": h["criteria"],
                     "eai_total": s["eai_total"], "ips_max": s["ips_max"],
                     "top_investment_group": s["top_investment_group"], "by_group": by_group,
                     "justification": h["justification"]})
    return {"data_through": data_through(), "criteria_definitions": hubs_doc()["criteria"],
            "units": {"eai": "risk factor: expected closure days per year",
                      "ips": "investment profitability: relative score, no unit (not a dollar return)"},
            "hubs": out}


# ------------------------------------------------------------------ 4. get_hazard_history

def get_hazard_history(hub_ids=None, region=None, group=None, from_year=None, to_year=None):
    _check_group(group)
    last_year = int(data_through()[:4])
    y0, y1 = from_year or FIRST_YEAR, to_year or last_year
    if y0 > y1 or y0 < FIRST_YEAR or y1 > last_year:
        raise ToolError(f"Years must be between {FIRST_YEAR} and {last_year} (from_year <= to_year).")
    hy = _load("hazard_years.json")["hubs"]
    groups = [group] if group else GROUPS
    hubs_out, year_totals = {}, Counter()
    for h in _select_hubs(hub_ids, region):
        per_group, hub_totals, group_events = {}, Counter(), Counter()
        hub_years = Counter()
        for g in groups:
            years = {y: row for y, row in hy[h["id"]][g].items() if y0 <= int(y) <= y1}
            totals = Counter()
            for y, row in years.items():
                totals.update(row)
                year_totals[y] += row["closure_days"]
                hub_years[y] += row["closure_days"]
            per_group[g] = {"totals": dict(totals),
                            "years_with_events": {y: row for y, row in years.items() if row["events"]}}
            hub_totals.update(totals)
            group_events[g] = totals["events"]
        worst = max(hub_years.items(), key=lambda kv: kv[1], default=(None, 0))
        hubs_out[h["id"]] = {
            "city": h["city"], "totals": dict(hub_totals),
            "most_common_group": group_events.most_common(1)[0][0] if group_events and max(group_events.values()) else None,
            "worst_year": {"year": worst[0], "closure_days": worst[1]} if worst[1] else None,
            "by_group": per_group,
        }
    worst_all = max(year_totals.items(), key=lambda kv: kv[1], default=(None, 0))
    ranking = sorted(((hid, v["totals"].get("closure_days", 0), v["totals"].get("events", 0))
                      for hid, v in hubs_out.items()), key=lambda t: -t[1])
    return {"data_through": data_through(), "years": [y0, y1], "groups": groups,
            "summary": {"worst_year_all_selected_hubs": {"year": worst_all[0], "closure_days": worst_all[1]},
                        "hubs_by_closure_days": [{"hub_id": a, "closure_days": b, "events": c} for a, b, c in ranking]},
            "hubs": hubs_out}


# ------------------------------------------------------------------ 5. get_events

def get_events(hub_ids=None, region=None, group=None, type=None, from_date=None, to_date=None,
               severity=None, sort_by="closure_days", top_n=10, event_ids=None):
    _check_group(group)
    if type and type not in EVENT_TYPES:
        raise ToolError(f"Unknown event type {type!r}. Valid: {EVENT_TYPES}")
    if severity and severity not in ("moderate", "severe"):
        raise ToolError("severity must be 'moderate' or 'severe'.")
    if sort_by not in EVENT_SORT:
        raise ToolError(f"sort_by must be one of {EVENT_SORT}.")
    for d, name in ((from_date, "from_date"), (to_date, "to_date")):
        if d:
            try:
                date.fromisoformat(d)
            except ValueError:
                raise ToolError(f"{name} must be YYYY-MM-DD, got {d!r}")
    selected = {h["id"] for h in _select_hubs(hub_ids, region)}
    events = [e for e in _load("events.json")["events"]
              if e["hub_id"] in selected
              and (not event_ids or e["id"] in event_ids)
              and (not group or e["group"] == group)
              and (not type or e["type"] == type)
              and (not severity or e["severity"] == severity)
              and (not from_date or e["end"] >= from_date)
              and (not to_date or e["start"] <= to_date)]
    damages = [e["damage_usd"] for e in events if e["damage_usd"] is not None]
    summary = {
        "total_count": len(events),
        "total_closure_days": sum(e["closure_days"] for e in events),
        "by_hub": dict(Counter(e["hub_id"] for e in events).most_common()),
        "by_group": dict(Counter(e["group"] for e in events).most_common()),
        "by_type": dict(Counter(e["type"] for e in events).most_common()),
        "by_severity": dict(Counter(e["severity"] for e in events)),
        "by_month": {MONTH_NAMES[m - 1]: n for m, n in sorted(Counter(int(e["start"][5:7]) for e in events).items())},
        "by_month_share_pct": {MONTH_NAMES[m - 1]: round(100 * n / len(events), 1)
                               for m, n in sorted(Counter(int(e["start"][5:7]) for e in events).items())},
        "total_damage_usd": round(sum(damages)) if damages else None,
        "events_with_known_damage": len(damages),
    }
    key = (lambda e: e[sort_by] if e[sort_by] is not None else -1)
    records = []
    for e in sorted(events, key=key, reverse=True)[:max(1, top_n)]:
        ids = e["storm_event_ids"]
        records.append({**{k: v for k, v in e.items() if k != "storm_event_ids"},
                        "storm_records": len(ids)})
    return {"data_through": data_through(), "summary": summary, "sorted_by": sort_by, "records": records,
            "note": "Damage is for the whole county or forecast zone, not only the hub. Event records may be incomplete."}


# ------------------------------------------------------------------ 6. get_weather_stats

_STAT_COUNTS = ["days", "snow_days", "precip_days", "days_max_ge_90f", "days_min_le_32f"]
_STAT_SUMS = ["snowfall_in", "precip_in"]


def _aggregate(rows):
    agg = {k: sum(r[k] for r in rows) for k in _STAT_COUNTS}
    agg.update({k: round(sum(r[k] for r in rows), 2) for k in _STAT_SUMS})
    days = agg["days"] or 1
    agg["avg_max_f"] = round(sum(r["avg_max_f"] * r["days"] for r in rows) / days, 1)
    agg["avg_min_f"] = round(sum(r["avg_min_f"] * r["days"] for r in rows) / days, 1)
    agg["pct_snow_days"] = round(100 * agg["snow_days"] / days, 1)
    agg["pct_precip_days"] = round(100 * agg["precip_days"] / days, 1)
    agg["pct_days_max_ge_90f"] = round(100 * agg["days_max_ge_90f"] / days, 1)
    agg["pct_days_min_le_32f"] = round(100 * agg["days_min_le_32f"] / days, 1)
    return agg


def _normal(rows_by_month_of_year, months_of_year):
    """30-year average of the same calendar months (one occurrence per month in months_of_year)."""
    total = Counter()
    temp_max = temp_min = days = 0.0
    for moy in months_of_year:
        rows = rows_by_month_of_year[moy]
        n = len(rows)
        for k in _STAT_COUNTS + _STAT_SUMS:
            total[k] += sum(r[k] for r in rows) / n
        d = sum(r["days"] for r in rows) / n
        temp_max += sum(r["avg_max_f"] for r in rows) / n * d
        temp_min += sum(r["avg_min_f"] for r in rows) / n * d
        days += d
    norm = {k: round(total[k], 1) for k in _STAT_COUNTS + _STAT_SUMS}
    norm["avg_max_f"] = round(temp_max / days, 1)
    norm["avg_min_f"] = round(temp_min / days, 1)
    norm["pct_snow_days"] = round(100 * total["snow_days"] / total["days"], 1)
    norm["pct_precip_days"] = round(100 * total["precip_days"] / total["days"], 1)
    norm["pct_days_max_ge_90f"] = round(100 * total["days_max_ge_90f"] / total["days"], 1)
    norm["pct_days_min_le_32f"] = round(100 * total["days_min_le_32f"] / total["days"], 1)
    return norm


def get_weather_stats(hub_ids=None, region=None, from_month=None, to_month=None):
    if bool(from_month) != bool(to_month):
        raise ToolError("Give both from_month and to_month, or neither (= 30-year normals).")
    if from_month:
        _check_month(from_month, "from_month")
        _check_month(to_month, "to_month")
        if from_month > to_month:
            raise ToolError("from_month must not be after to_month.")
    wm = _load("weather_monthly.json")["hubs"]
    out = {}
    for h in _select_hubs(hub_ids, region):
        rows = wm[h["id"]]
        by_moy = defaultdict(list)
        for r in rows:
            by_moy[int(r["month"][5:7])].append(r)
        if from_month:
            period = [r for r in rows if from_month <= r["month"] <= to_month]
            actual = _aggregate(period)
            normal = _normal(by_moy, [int(r["month"][5:7]) for r in period])
            diff = {k: round(actual[k] - normal[k], 1) for k in normal}
            out[h["id"]] = {"city": h["city"], "period": actual, "normal_same_months": normal,
                            "difference": diff}
        else:
            monthly = {MONTH_NAMES[m - 1]: _normal(by_moy, [m]) for m in range(1, 13)}
            out[h["id"]] = {"city": h["city"], "normal_year": _normal(by_moy, list(range(1, 13))),
                            "normal_by_season": {name: _normal(by_moy, months) for name, months in SEASONS.items()},
                            "normal_by_month": monthly}
    return {"data_through": data_through(),
            "period": [from_month, to_month] if from_month else "30-year normals 1996-2025",
            "definitions": {"snow_days": "snowfall >= 0.1 in", "precip_days": "precipitation >= 0.1 in",
                            "days_max_ge_90f": "max temperature >= 90°F", "days_min_le_32f": "min temperature <= 32°F"},
            "source_note": "Open-Meteo ERA5 model data (~25 km grid): smooths local extremes.",
            "hubs": out}


# ------------------------------------------------------------------ 7. query_live_weather

def query_live_weather(hub_id, from_date, to_date, variable, operator, value):
    hub = _select_hubs(hub_ids_=[hub_id])[0]
    if variable not in LIVE_VARIABLES:
        raise ToolError(f"variable must be one of {list(LIVE_VARIABLES)}")
    if operator not in OPERATORS:
        raise ToolError(f"operator must be one of {list(OPERATORS)}")
    try:
        d0, d1 = date.fromisoformat(from_date), date.fromisoformat(to_date)
    except (TypeError, ValueError):
        raise ToolError("from_date and to_date must be YYYY-MM-DD.")
    latest = date.today() - timedelta(days=OPEN_METEO_DELAY_DAYS)
    if d0 > d1 or d0.year < 1940 or d1 > latest:
        raise ToolError(f"Dates must be between 1940-01-01 and {latest} (Open-Meteo is ~5 days behind), "
                        "from_date <= to_date.")
    query = {"latitude": hub["lat"], "longitude": hub["lon"], "start_date": from_date, "end_date": to_date,
             "daily": variable, "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
             "precipitation_unit": "inch", "timezone": hub["timezone"]}
    url = "https://archive-api.open-meteo.com/v1/archive?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, headers={"User-Agent": "weather-risk-mvp (agent)"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise ToolError(f"Open-Meteo returned HTTP {e.code}: {e.read().decode(errors='replace')[:200]}")
    except urllib.error.URLError as e:
        raise ToolError(f"Open-Meteo could not be reached: {e.reason}")
    daily = data.get("daily") or {}
    if variable not in daily or "time" not in daily:
        raise ToolError(f"Open-Meteo returned no {variable} data for this period.")
    vals = [v for v in daily[variable] if v is not None]
    hits = [t for t, v in zip(daily["time"], daily[variable]) if v is not None and OPERATORS[operator](v, value)]
    return {"data_through": data_through(), "source": "Open-Meteo Historical Weather API (live call)",
            "hub_id": hub_id, "city": hub["city"], "period": [from_date, to_date],
            "condition": f"{variable} {operator} {value} {LIVE_VARIABLES[variable]}",
            "days_in_period": len(vals), "days_meeting_condition": len(hits),
            "pct_days": round(100 * len(hits) / len(vals), 1) if vals else None,
            "max_value": max(vals) if vals else None, "min_value": min(vals) if vals else None,
            "dates_meeting_condition": hits[:60], "unit": LIVE_VARIABLES[variable]}


# ------------------------------------------------------------------ tool definitions (JSON schema)

def _obj(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def tool_definitions():
    hub_enum = hub_ids()
    hub_list = {"type": "array", "items": {"type": "string", "enum": hub_enum}}
    region = {"type": "string", "enum": REGIONS}
    group = {"type": "string", "enum": GROUPS}
    return [
        {"name": "find_hubs",
         "description": "Find hubs by city / state name or region. Use it to turn a city or region named by the "
                        "user into hub ids, and to check if a city is one of the hubs.",
         "input_schema": _obj({"name": {"type": "string", "description": "City, hub id or 2-letter state"},
                               "region": region})},
        {"name": "rank_hubs",
         "description": "Rank hubs (or regions) by a stored score. The two hub criteria: 'eai' = risk factor "
                        "(expected closure days per year), 'ips' = investment profitability (best fix's value for "
                        "its cost and time). The result names the criterion and its formula. annual_probability, severe_return_period_years, "
                        "trend_ratio (last 10 years / 30-year EAI, >1 = rising), share_of_total and eai_after_fix "
                        "need a hazard group. group='all' uses hub totals. level='region' averages the hubs of "
                        "each region. order='asc' for least exposed.",
         "input_schema": _obj({"by": {"type": "string", "enum": RANK_FIELDS},
                               "group": {"type": "string", "enum": GROUPS + ["all"]},
                               "region": region,
                               "level": {"type": "string", "enum": ["hub", "region"]},
                               "order": {"type": "string", "enum": ["desc", "asc"]},
                               "low_confidence": {"type": "boolean",
                                                  "description": "Keep only hubs with (true) / without (false) "
                                                                 "the low-confidence flag. Needs a group."},
                               "top_n": {"type": "integer"}}, required=["by"])},
        {"name": "get_hub_risk",
         "description": "All stored scores for one or more hubs: the two criteria (risk factor and investment "
                        "profitability, each with its value, driving hazard group and the hub's calculation with "
                        "its numbers, plus the formulas), totals, and per hazard group EAI, IPS, annual "
                        "probability, return periods, trend, share of total, EAI after fix, recommended fix, cost "
                        "and time tiers, low-confidence flag, plus the code-written justification text and top "
                        "event ids. Use it for comparisons, 'why' questions and investment questions.",
         "input_schema": _obj({"hub_ids": hub_list, "groups": {"type": "array", "items": group}},
                              required=["hub_ids"])},
        {"name": "get_hazard_history",
         "description": "Counts per year (events, disruption days, severe events, closure days) per hub and hazard "
                        "group, with a summary: totals per hub, worst year, most common group. Leave hub_ids and "
                        "region empty for all hubs (e.g. 'which hub had the most floods in 2017').",
         "input_schema": _obj({"hub_ids": hub_list, "region": region, "group": group,
                               "from_year": {"type": "integer"}, "to_year": {"type": "integer"}})},
        {"name": "get_events",
         "description": "Disruption event records (dates, type, trigger, severity, closure days, damage, short "
                        "description) with a summary of ALL matching events: total count, by hub / group / type "
                        "/ severity / calendar month, total damage. Leave hub_ids and region empty for all hubs. "
                        "event_ids looks up specific events (e.g. top_event_ids from get_hub_risk).",
         "input_schema": _obj({"hub_ids": hub_list, "region": region, "group": group,
                               "type": {"type": "string", "enum": EVENT_TYPES},
                               "from_date": {"type": "string", "format": "date"},
                               "to_date": {"type": "string", "format": "date"},
                               "severity": {"type": "string", "enum": ["moderate", "severe"]},
                               "sort_by": {"type": "string", "enum": EVENT_SORT},
                               "top_n": {"type": "integer"},
                               "event_ids": {"type": "array", "items": {"type": "string"}}})},
        {"name": "get_weather_stats",
         "description": "Weather day counts from stored monthly data (1996 to data_through): % snow days, % "
                        "precipitation days, hot days (max >= 90°F), freezing days (min <= 32°F), snowfall, "
                        "precipitation, average temperatures. With from_month/to_month (YYYY-MM): the period, the "
                        "30-year normal for the same months and the difference. Without dates: 30-year normals "
                        "for the whole year, per season and per calendar month (usual conditions). Season and "
                        "year values are sums of days / inches over the period and averages of temperatures.",
         "input_schema": _obj({"hub_ids": hub_list, "region": region,
                               "from_month": {"type": "string", "description": "YYYY-MM"},
                               "to_month": {"type": "string", "description": "YYYY-MM"}})},
        {"name": "query_live_weather",
         "description": "Live Open-Meteo call for one hub: number and % of days meeting a custom condition (e.g. "
                        "temperature_2m_max >= 100). Use ONLY for thresholds not available in get_weather_stats or "
                        "for dates after data_through. Units: °F, inches, mph.",
         "input_schema": _obj({"hub_id": {"type": "string", "enum": hub_enum},
                               "from_date": {"type": "string", "format": "date"},
                               "to_date": {"type": "string", "format": "date"},
                               "variable": {"type": "string", "enum": list(LIVE_VARIABLES)},
                               "operator": {"type": "string", "enum": list(OPERATORS)},
                               "value": {"type": "number"}},
                              required=["hub_id", "from_date", "to_date", "variable", "operator", "value"])},
    ]


TOOL_FUNCTIONS = {
    "find_hubs": find_hubs,
    "rank_hubs": rank_hubs,
    "get_hub_risk": get_hub_risk,
    "get_hazard_history": get_hazard_history,
    "get_events": get_events,
    "get_weather_stats": get_weather_stats,
    "query_live_weather": query_live_weather,
}


def run_tool(name, tool_input):
    """Run a tool by name. Returns (result_dict, is_error)."""
    fn = TOOL_FUNCTIONS.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name!r}"}, True
    try:
        return fn(**(tool_input or {})), False
    except ToolError as e:
        return {"error": str(e)}, True
    except TypeError as e:  # unexpected or missing argument, or an argument of the wrong type
        return {"error": f"Invalid arguments for {name}: {e}"}, True
    except Exception as e:  # a tool bug or an unexpected live API response must not break the whole answer
        return {"error": f"{name} failed ({type(e).__name__}). Answer without this result and say it failed."}, True
