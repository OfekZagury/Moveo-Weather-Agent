"""Checks on the built database (data/*.json) against the raw data and known storms.

Run after scripts/build_database.py:   python scripts/check_database.py

Part 1, totals: recomputes every stored number from its inputs and reports mismatches
  - events: dates, duration, recovery and closure days follow the rules
  - scores: EAI, probability, return period, IPS, shares = recomputed from events.json
  - hazard_years.json = events.json counted by start year
  - weather_monthly.json = recomputed from the raw daily weather
  - every raw weather day over a threshold is inside an event of its group
  - every raw Storm Events record that qualifies is inside an event of its group
Part 2, known storms: for a list of well-known storms, shows whether the hub has an event of the
expected group and severity, with the raw weather and Storm Events records of those days.
Exit code 1 if a Part 1 check fails. Part 2 only reports (OK / MISS / KNOWN GAP).
"""
import importlib.util
import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_database", ROOT / "scripts" / "build_database.py")
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)   # reuse the build rules (thresholds, recovery days, fixes), not a copy of them

TOL = 0.011   # stored values are rounded to 2 decimals


def load(name):
    return json.loads((B.DATA / name).read_text(encoding="utf-8"))


class Report:
    def __init__(self):
        self.failures = defaultdict(list)
        self.passed = Counter()

    def check(self, name, ok, detail=""):
        if ok:
            self.passed[name] += 1
        else:
            self.failures[name].append(detail)

    def close(self, a, b):
        if a is None or b is None:
            return a is None and b is None
        return abs(a - b) <= TOL


def dates_between(start, end):
    d, e = date.fromisoformat(start), date.fromisoformat(end)
    while d <= e:
        yield d.isoformat()
        d += timedelta(days=1)


# ---------------------------------------------------------------- Part 1: totals

def check_events(rep, events, hub_ids):
    ids = Counter(e["id"] for e in events)
    rep.check("event ids unique", all(n == 1 for n in ids.values()),
              [i for i, n in ids.items() if n > 1][:5])
    for e in events:
        eid = e["id"]
        rep.check("event hub and group known", e["hub_id"] in hub_ids and e["group"] in B.GROUPS, eid)
        rep.check("event inside 1996-2025", "1996-01-01" <= e["start"] <= e["end"] <= B.DATA_THROUGH, eid)
        dur = (date.fromisoformat(e["end"]) - date.fromisoformat(e["start"])).days + 1
        rep.check("duration = end - start + 1", e["duration_days"] == dur, f"{eid}: {e['duration_days']} vs {dur}")
        rec = B.RECOVERY_DAYS[e["group"]][1 if e["severity"] == "severe" else 0]
        rep.check("recovery days match severity", e["recovery_days"] == rec, f"{eid}: {e['recovery_days']} vs {rec}")
        rep.check("closure = duration + recovery", e["closure_days"] == e["duration_days"] + e["recovery_days"], eid)
        rep.check("description <= 300 chars", e["description"] is None or len(e["description"]) <= B.DESCRIPTION_CHARS, eid)


def check_scores(rep, hubs, by_hub_group):
    for h in hubs:
        s, hid = h["scores"], h["id"]
        rep.check("all 5 groups scored", set(s["by_group"]) == set(B.GROUPS), hid)
        total = 0.0
        for g in B.GROUPS:
            ev, sg = by_hub_group[(hid, g)], s["by_group"][g]
            closure = sum(e["closure_days"] for e in ev)
            eai = closure / B.N_YEARS
            total += eai
            years = {e["start"][:4] for e in ev}
            p = len(years) / B.N_YEARS
            recent = sum(e["closure_days"] for e in ev if int(e["start"][:4]) in B.RECENT_YEARS) / len(B.RECENT_YEARS)
            fix, avoid, cost, time_ = B.FIXES[g]
            tag = f"{hid}/{g}"
            rep.check("EAI = closure days / 30", rep.close(sg["eai"], eai), f"{tag}: {sg['eai']} vs {eai:.2f}")
            rep.check("events_30y = event count", sg["events_30y"] == len(ev), tag)
            rep.check("severe_events_30y = severe count",
                      sg["severe_events_30y"] == sum(e["severity"] == "severe" for e in ev), tag)
            rep.check("annual probability = years with event / 30", rep.close(sg["annual_probability"], p), tag)
            rep.check("return period = 1 / probability",
                      rep.close(sg["return_period_years"], (1 / p) if p else None), tag)
            rep.check("EAI last 10y", rep.close(sg["eai_last_10y"], recent), tag)
            rep.check("IPS = EAI x avoidable x importance / (cost x time)",
                      rep.close(sg["ips"], eai * avoid * h["importance"] / (cost * time_)), tag)
            rep.check("EAI after fix = EAI x (1 - avoidable)", rep.close(sg["eai_after_fix"], eai * (1 - avoid)), tag)
            rep.check("low_confidence = fewer than 3 events", sg["low_confidence"] == (len(ev) < B.LOW_CONFIDENCE_EVENTS), tag)
        rep.check("hub EAI = sum of groups", rep.close(s["eai_total"], total), f"{hid}: {s['eai_total']} vs {total:.2f}")
        shares = sum(s["by_group"][g]["share_of_total"] or 0 for g in B.GROUPS)
        rep.check("shares sum to 1", abs(shares - 1) <= 0.03 if total else shares == 0, f"{hid}: {shares:.2f}")
        best = max(B.GROUPS, key=lambda g: s["by_group"][g]["ips"])
        rep.check("top investment group = highest IPS", s["top_investment_group"] == best, hid)
        # The two criteria: values match the scores, and each written calculation gives its value
        crit = h["criteria"]
        risk, inv = crit["risk"], crit["investment_profitability"]
        all_closure = sum(e["closure_days"] for g in B.GROUPS for e in by_hub_group[(hid, g)])
        rep.check("risk factor = hub EAI", risk["value"] == s["eai_total"], hid)
        rep.check("risk factor top group = highest EAI",
                  risk["top_group"] == max(B.GROUPS, key=lambda g: s["by_group"][g]["eai"]), hid)
        rep.check("risk factor calculation", risk["calculation"].startswith(f"{all_closure} closure days") and
                  rep.close(risk["value"], all_closure / B.N_YEARS), f"{hid}: {risk['calculation']}")
        g_best = inv["best_group"]
        best_closure = sum(e["closure_days"] for e in by_hub_group[(hid, g_best)])
        _, avoid, cost, time_ = B.FIXES[g_best]
        rep.check("investment profitability = highest IPS",
                  inv["value"] == s["ips_max"] and g_best == s["top_investment_group"], hid)
        rep.check("investment profitability calculation",
                  f"({best_closure} closure days" in inv["calculation"] and
                  rep.close(inv["value"], best_closure / B.N_YEARS * avoid * h["importance"] / (cost * time_)),
                  f"{hid}: {inv['calculation']}")
        hub_events = [e for g in B.GROUPS for e in by_hub_group[(hid, g)]]
        top3 = sorted(hub_events, key=lambda e: -e["closure_days"])[:3]
        just = h["justification"]["top_event_ids"]
        rep.check("justification top events exist",
                  all(any(e["id"] == i for e in hub_events) for i in just), hid)
        rep.check("justification top events = most closure days",
                  sorted(e["closure_days"] for e in top3) ==
                  sorted(next(e["closure_days"] for e in hub_events if e["id"] == i) for i in just), hid)


def check_hazard_years(rep, hazard_years, by_hub_group, hub_ids):
    hy = hazard_years["hubs"]
    rep.check("hazard_years has every hub", set(hy) == set(hub_ids), sorted(set(hub_ids) ^ set(hy)))
    for hid in hub_ids:
        for g in B.GROUPS:
            years = hy.get(hid, {}).get(g, {})
            rep.check("hazard_years has all 30 years", sorted(map(int, years)) == B.YEARS, f"{hid}/{g}")
            ev = by_hub_group[(hid, g)]
            # days inside events, by calendar year (an upper bound for disruption days: events also hold 1-day gaps)
            event_days = Counter(d[:4] for e in ev for d in dates_between(e["start"], e["end"]))
            for y in B.YEARS:
                row = years.get(str(y), {})
                ye = [e for e in ev if e["start"][:4] == str(y)]
                ok = (row.get("events") == len(ye) and
                      row.get("closure_days") == sum(e["closure_days"] for e in ye) and
                      row.get("severe_events") == sum(e["severity"] == "severe" for e in ye))
                rep.check("hazard_years events / severe / closure days = events starting that year", ok,
                          f"{hid}/{g}/{y}: {row}")
                rep.check("hazard_years disruption days fit inside that year's event days",
                          (row.get("disruption_days") or 0) <= event_days[str(y)] and
                          (event_days[str(y)] == 0) == (row.get("disruption_days") == 0),
                          f"{hid}/{g}/{y}: {row.get('disruption_days')} vs {event_days[str(y)]} event days")


def check_weather_monthly(rep, weather_monthly, raw_weather):
    for hid, daily in raw_weather.items():
        stored = {m["month"]: m for m in weather_monthly["hubs"].get(hid, [])}
        rep.check("weather_monthly has 360 months", len(stored) == 360, f"{hid}: {len(stored)}")
        by_month = defaultdict(list)
        for i, t in enumerate(daily["time"]):
            by_month[t[:7]].append(i)
        for month, idx in by_month.items():
            m = stored.get(month)
            if m is None:
                rep.check("weather_monthly month present", False, f"{hid}/{month}")
                continue
            col = lambda k: [daily[k][i] for i in idx if daily[k][i] is not None]
            snow, prec = col("snowfall_sum"), col("precipitation_sum")
            tmax, tmin = col("temperature_2m_max"), col("temperature_2m_min")
            expect = {"days": len(idx), "snow_days": sum(v >= 0.1 for v in snow),
                      "precip_days": sum(v >= 0.1 for v in prec), "days_max_ge_90f": sum(v >= 90 for v in tmax),
                      "days_min_le_32f": sum(v <= 32 for v in tmin)}
            for k, v in expect.items():
                rep.check(f"weather_monthly {k}", m[k] == v, f"{hid}/{month}: {m[k]} vs {v}")
            for k, v in {"snowfall_in": sum(snow), "precip_in": sum(prec),
                         "avg_max_f": sum(tmax) / len(tmax), "avg_min_f": sum(tmin) / len(tmin)}.items():
                rep.check(f"weather_monthly {k}", abs(m[k] - v) <= 0.06, f"{hid}/{month}: {m[k]} vs {v:.2f}")


def covered_days(events):
    days = defaultdict(set)
    for e in events:
        for d in dates_between(e["start"], e["end"]):
            days[(e["hub_id"], e["group"])].add(d)
    return days


def check_weather_coverage(rep, raw_weather, cover):
    """Every day over a weather threshold must be inside an event of its group."""
    rules = [
        ("winter", "snowfall >= 6 in", lambda d, i: (d["snowfall_sum"][i] or 0) >= B.SNOW_DAY_IN),
        ("winter", "min <= -10 F", lambda d, i: d["temperature_2m_min"][i] is not None and
         d["temperature_2m_min"][i] <= B.COLD_MIN_F),
        ("flood", "precipitation >= 3 in", lambda d, i: (d["precipitation_sum"][i] or 0) >= B.HEAVY_RAIN_IN),
        ("severe_storms", "gust >= 58 mph", lambda d, i: (d["wind_gusts_10m_max"][i] or 0) >= B.GUST_MPH),
        ("extreme_heat", "max >= 115 F", lambda d, i: (d["temperature_2m_max"][i] or -99) >= B.HEAT_MAX_F or
         (d["apparent_temperature_max"][i] or -99) >= B.HEAT_INDEX_F),
    ]
    for hid, d in raw_weather.items():
        for group, label, rule in rules:
            for i, t in enumerate(d["time"]):
                if rule(d, i):
                    rep.check(f"weather day in an event ({label})", t in cover[(hid, group)], f"{hid} {t}")


def qualifies(r):
    """Same filters as build_database: which raw Storm Events records should make a disruption day."""
    t = r["event_type"]
    if t not in B.STORM_TYPES:   # e.g. Tropical Depression: fetched, but not a disruption trigger in the plan
        return False
    if t == "Hail":
        return (B.to_float(r["magnitude"]) or 0) >= B.HAIL_IN
    if t == "Thunderstorm Wind":
        return (B.to_float(r["magnitude"]) or 0) >= B.TSTM_WIND_KT
    if t == "Tornado":
        return (B.tornado_rating(r["tor_f_scale"]) or 0) >= 1
    return True


def check_storm_coverage(rep, raw_storms, events, cover):
    in_events = {i for e in events for i in e["storm_event_ids"]}
    qualified = 0
    for r in raw_storms:
        if not qualifies(r):
            continue
        qualified += 1
        rep.check("qualifying Storm Events record is in an event", r["event_id"] in in_events,
                  f"{r['hub_id']} {r['begin_date']} {r['event_type']} {r['event_id']}")
        rep.check("record's first day is inside an event of its group",
                  r["begin_date"] in cover[(r["hub_id"], r["group"])] or r["begin_date"] < "1996-01-01",
                  f"{r['hub_id']} {r['begin_date']} {r['event_type']}")
    raw_ids = {r["event_id"] for r in raw_storms}
    rep.check("event storm ids exist in the raw records", in_events <= raw_ids, sorted(in_events - raw_ids)[:5])
    return qualified


# ---------------------------------------------------------------- Part 2: known storms

# (hub, group, first day, last day, expected, name). expected: "severe", "event" (any severity),
# "gap" (known to be missing from the source data)
KNOWN_STORMS = [
    ("houston", "tropical_cyclone", "2008-09-12", "2008-09-14", "severe", "Hurricane Ike"),
    ("houston", "tropical_cyclone", "2005-09-22", "2005-09-25", "event", "Hurricane Rita (evacuation)"),
    ("houston", "tropical_cyclone", "2017-08-25", "2017-08-31", "event", "Hurricane Harvey"),
    ("houston", "flood", "2017-08-25", "2017-08-31", "severe", "Harvey flooding"),
    ("houston", "flood", "2001-06-05", "2001-06-10", "severe", "Tropical Storm Allison flooding"),
    ("houston", "flood", "2016-04-17", "2016-04-19", "severe", "Tax Day flood"),
    ("houston", "flood", "2015-05-25", "2015-05-27", "severe", "Memorial Day flood"),
    ("houston", "flood", "2019-09-18", "2019-09-20", "severe", "Tropical Storm Imelda flooding"),
    ("houston", "winter", "2021-02-14", "2021-02-18", "severe", "Winter Storm Uri"),
    ("houston", "tropical_cyclone", "2024-07-07", "2024-07-09", "gap", "Hurricane Beryl (missing in NOAA file)"),
    ("dallas", "winter", "2021-02-14", "2021-02-18", "severe", "Winter Storm Uri"),
    ("dallas", "winter", "2011-01-31", "2011-02-05", "severe", "Super Bowl week ice storm"),
    ("dallas", "severe_storms", "2019-10-20", "2019-10-21", "severe", "North Dallas EF3 tornado"),
    ("dallas", "flood", "2015-05-24", "2015-05-31", "event", "May 2015 floods"),
    ("chicago", "winter", "2011-02-01", "2011-02-03", "severe", "Groundhog Day blizzard"),
    ("chicago", "winter", "1999-01-01", "1999-01-03", "severe", "New Year's 1999 blizzard"),
    ("chicago", "winter", "2019-01-29", "2019-01-31", "event", "Polar vortex cold"),
    ("chicago", "flood", "2013-04-17", "2013-04-19", "event", "April 2013 flood"),
    ("minneapolis", "winter", "2010-12-10", "2010-12-12", "severe", "December 2010 blizzard (Metrodome roof)"),
    ("minneapolis", "severe_storms", "2011-05-22", "2011-05-22", "event", "North Minneapolis tornado"),
    ("detroit", "flood", "2014-08-11", "2014-08-12", "severe", "August 2014 flood"),
    ("detroit", "flood", "2021-06-25", "2021-06-27", "severe", "June 2021 freeway flood"),
    ("kansas_city", "winter", "2002-01-29", "2002-02-01", "severe", "January 2002 ice storm"),
    ("st_louis", "flood", "2022-07-26", "2022-07-28", "severe", "July 2022 record rain flood"),
    ("st_louis", "flood", "2015-12-26", "2016-01-02", "event", "New Year 2016 river flood"),
    ("new_york", "flood", "2012-10-29", "2012-10-31", "severe", "Sandy storm surge"),
    ("new_york", "tropical_cyclone", "2011-08-27", "2011-08-29", "event", "Tropical Storm Irene"),
    ("new_york", "flood", "2021-09-01", "2021-09-02", "severe", "Ida remnants flash flood"),
    ("new_york", "winter", "2016-01-22", "2016-01-24", "severe", "January 2016 blizzard"),
    ("atlanta", "flood", "2009-09-20", "2009-09-22", "severe", "September 2009 flood"),
    ("atlanta", "tropical_cyclone", "2017-09-11", "2017-09-12", "event", "Irma (tropical storm in Atlanta)"),
    ("atlanta", "winter", "2014-01-28", "2014-01-29", "event", "Snow Jam 2014 (2-3 in of snow)"),
    ("miami", "tropical_cyclone", "2005-08-25", "2005-08-26", "severe", "Hurricane Katrina"),
    ("miami", "tropical_cyclone", "2005-10-24", "2005-10-24", "severe", "Hurricane Wilma"),
    ("miami", "tropical_cyclone", "2017-09-09", "2017-09-11", "severe", "Hurricane Irma"),
    ("memphis", "severe_storms", "2003-07-22", "2003-07-22", "severe", "'Hurricane Elvis' windstorm"),
    ("memphis", "flood", "2011-05-01", "2011-05-12", "event", "May 2011 Mississippi River flood"),
    ("denver", "winter", "2003-03-17", "2003-03-20", "severe", "March 2003 blizzard"),
    ("denver", "winter", "2019-03-13", "2019-03-14", "severe", "March 2019 bomb cyclone"),
    ("phoenix", "extreme_heat", "2013-06-28", "2013-06-30", "event", "June 2013 heat (119 F)"),
    ("phoenix", "extreme_heat", "2023-07-15", "2023-07-25", "event", "July 2023 heat wave"),
    ("phoenix", "flood", "2014-09-08", "2014-09-08", "event", "September 2014 record rain"),
    ("los_angeles", "flood", "2024-02-04", "2024-02-06", "event", "February 2024 atmospheric river"),
    ("los_angeles", "flood", "2005-01-07", "2005-01-11", "event", "January 2005 storms"),
]


def weather_summary(daily, start, end):
    idx = [i for i, t in enumerate(daily["time"]) if start <= t <= end]
    pick = lambda k, f: f(v for v in (daily[k][i] for i in idx) if v is not None)
    return (f"snow max {pick('snowfall_sum', max):.1f} in, precip max {pick('precipitation_sum', max):.2f} in, "
            f"gust max {pick('wind_gusts_10m_max', max):.0f} mph, min {pick('temperature_2m_min', min):.0f} F, "
            f"max {pick('temperature_2m_max', max):.0f} F")


def check_known_storms(events, raw_weather, raw_storms):
    rows, counts = [], Counter()
    for hid, group, start, end, expected, name in KNOWN_STORMS:
        found = [e for e in events if e["hub_id"] == hid and e["group"] == group
                 and e["start"] <= end and e["end"] >= start]
        severe = any(e["severity"] == "severe" for e in found)
        if expected == "gap":
            status = "KNOWN GAP" if not found else "OK (gap filled)"
        elif not found:
            status = "MISS"
        elif expected == "severe" and not severe:
            status = "MODERATE"
        else:
            status = "OK"
        counts[status.split()[0]] += 1
        recs = Counter(r["event_type"] for r in raw_storms
                       if r["hub_id"] == hid and r["begin_date"] <= end and r["end_date"] >= start)
        rows.append((status, hid, group, name, found, recs, weather_summary(raw_weather[hid], start, end)))
    return rows, counts


# ---------------------------------------------------------------- main

def main():
    hubs_doc, events_doc = load("hubs.json"), load("events.json")
    hazard_years, weather_monthly = load("hazard_years.json"), load("weather_monthly.json")
    hubs, events = hubs_doc["hubs"], events_doc["events"]
    hub_ids = [h["id"] for h in hubs]
    raw_weather = {hid: json.loads((B.RAW_WEATHER / f"{hid}.json").read_text(encoding="utf-8"))["daily"]
                   for hid in hub_ids}
    raw_storms = [r for y in B.YEARS
                  for r in json.loads((B.RAW_STORMS / f"{y}.json").read_text(encoding="utf-8"))["records"]]

    by_hub_group = defaultdict(list)
    for e in events:
        by_hub_group[(e["hub_id"], e["group"])].append(e)
    cover = covered_days(events)

    rep = Report()
    rep.check("data_through the same in all files", len({hubs_doc.get("data_through"), events_doc.get("data_through"),
              hazard_years.get("data_through"), weather_monthly.get("data_through")}) == 1)
    check_events(rep, events, set(hub_ids))
    check_scores(rep, hubs, by_hub_group)
    check_hazard_years(rep, hazard_years, by_hub_group, hub_ids)
    check_weather_monthly(rep, weather_monthly, raw_weather)
    check_weather_coverage(rep, raw_weather, cover)
    qualified = check_storm_coverage(rep, raw_storms, events, cover)

    print(f"Part 1: totals  ({len(hubs)} hubs, {len(events)} events, {len(raw_storms)} raw Storm Events records, "
          f"{qualified} qualifying)")
    for name in list(rep.passed) + [n for n in rep.failures if n not in rep.passed]:
        bad = rep.failures.get(name, [])
        status = "FAIL" if bad else "ok  "
        print(f"  {status} {name}: {rep.passed[name]} passed" + (f", {len(bad)} failed, e.g. {bad[:3]}" if bad else ""))

    print("\nPart 2: known storms")
    rows, counts = check_known_storms(events, raw_weather, raw_storms)
    for status, hid, group, name, found, recs, weather in rows:
        print(f"  {status:<9} {hid:<12} {group:<17} {name}")
        for e in found:
            print(f"            event {e['start']}..{e['end']} {e['severity']}, {e['closure_days']} closure days, "
                  f"type {e['type']}, trigger: {e['trigger']}")
        if status != "OK":
            print(f"            Storm Events records those days: {dict(recs) or 'none'}")
            print(f"            weather: {weather}")
    print("  " + ", ".join(f"{k}: {v}" for k, v in counts.items()))

    print("\nRESULT:", "FAIL" if rep.failures else "all total checks passed")
    sys.exit(1 if rep.failures else 0)


if __name__ == "__main__":
    main()
