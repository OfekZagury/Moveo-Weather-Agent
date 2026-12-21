"""Fetch NOAA Storm Events records for every hub, 1996-2025.

Run: python scripts/fetch_storm_events.py [--force]
Output: data/raw/storm_events/<year>.json (records matched to the hubs, one file per year)

- Storm Events has no query API: the script streams each yearly bulk file
  (StormEvents_details, newest version of each year), unzips it in memory and keeps only:
  * the planned event types (ice storm, winter storm, blizzard, extreme cold, tropical, flood,
    tornado, hail, thunderstorm wind)
  * records in a hub's county (cz_type C) or forecast zone (cz_type Z). Zones were renumbered
    over the years, so a zone record matches when its number is in the hub's
    storm_events_zones.numbers and its name matches storm_events_zones.name_pattern (hubs.json)
  * tornado, flash flood, flood, hail and thunderstorm wind records whose location (point or
    begin-end path) is within 10 mi of the hub: matched by distance, not county, because a county
    can be far larger than the hub's surroundings (e.g. Maricopa County, ~9,200 sq mi). Records
    without coordinates fall back to the hub's county
- The bulk files themselves are not saved (~342 MB). Years that already have an output
  file from the same bulk file version are skipped. Use --force to fetch everything again
"""
import csv
import gzip
import io
import json
import math
import re
import sys
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUBS_FILE = ROOT / "data" / "hubs.json"
OUT_DIR = ROOT / "data" / "raw" / "storm_events"

FILES_URL = "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
YEARS = range(1996, 2026)
HEADERS = {"User-Agent": "weather-risk-mvp (data ingest)"}
PARALLEL_DOWNLOADS = 3
RADIUS_MI = 10
# Event types matched by distance to the hub (they have begin / end coordinates)
RADIUS_TYPES = {"Tornado", "Flash Flood", "Flood", "Hail", "Thunderstorm Wind"}

# Storm Events event_type -> hazard group (from the Selected sources table)
EVENT_GROUPS = {
    "Ice Storm": "winter",
    "Winter Storm": "winter",
    "Blizzard": "winter",
    "Extreme Cold/Wind Chill": "winter",
    "Hurricane (Typhoon)": "tropical_cyclone",
    "Hurricane": "tropical_cyclone",
    "Tropical Storm": "tropical_cyclone",
    "Tropical Depression": "tropical_cyclone",
    "Flash Flood": "flood",
    "Flood": "flood",
    "Coastal Flood": "flood",
    "Storm Surge/Tide": "flood",
    "Tornado": "severe_storms",
    "Hail": "severe_storms",
    "Thunderstorm Wind": "severe_storms",
}
KEEP_COLUMNS = ["EVENT_ID", "EPISODE_ID", "EVENT_TYPE", "STATE", "STATE_FIPS", "CZ_TYPE", "CZ_FIPS", "CZ_NAME",
                "WFO", "CZ_TIMEZONE", "BEGIN_YEARMONTH", "BEGIN_DAY", "BEGIN_TIME", "END_YEARMONTH", "END_DAY",
                "END_TIME", "DAMAGE_PROPERTY", "MAGNITUDE", "MAGNITUDE_TYPE", "FLOOD_CAUSE", "TOR_F_SCALE",
                "TOR_LENGTH", "TOR_WIDTH", "BEGIN_LAT", "BEGIN_LON", "END_LAT", "END_LON",
                "EVENT_NARRATIVE", "EPISODE_NARRATIVE"]


def http_get(url, timeout=120):
    return urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=timeout)


def newest_files():
    """Year -> (file name, creation date) for the newest version of each yearly details file."""
    with http_get(FILES_URL) as r:
        html = r.read().decode(errors="replace")
    newest = {}
    for name, year, created in re.findall(
            r'href="(StormEvents_details-ftp_v1\.0_d(\d{4})_c(\d{8})\.csv\.gz)"', html):
        year = int(year)
        if year in YEARS and (year not in newest or created > newest[year][1]):
            newest[year] = (name, created)
    missing = [y for y in YEARS if y not in newest]
    if missing:
        raise RuntimeError(f"No Storm Events file for years {missing}")
    return newest


def to_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def path_distance_mi(hub, lat1, lon1, lat2, lon2):
    """Shortest distance (miles) from the hub to the record's begin-end segment (flat-earth approximation)."""
    if lat1 is None or lon1 is None:
        return None
    if lat2 is None or lon2 is None:
        lat2, lon2 = lat1, lon1
    kx = 69.17 * math.cos(math.radians(hub["lat"]))
    ky = 69.0
    ax, ay = (lon1 - hub["lon"]) * kx, (lat1 - hub["lat"]) * ky
    bx, by = (lon2 - hub["lon"]) * kx, (lat2 - hub["lat"]) * ky
    dx, dy = bx - ax, by - ay
    seg2 = dx * dx + dy * dy
    t = 0.0 if seg2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / seg2))
    return math.hypot(ax + t * dx, ay + t * dy)


def build_matchers(hubs):
    """County: (state, county fips). Zone: (state, zone number) + the hub's zone name regex,
    because zone numbers were renumbered over the years (see storm_events_zones in hubs.json)."""
    by_county, by_zone = {}, {}
    for h in hubs:
        state = int(h["state_fips"])
        by_county.setdefault((state, int(h["county_fips"])), []).append(h)
        pattern = re.compile(h["storm_events_zones"]["name_pattern"], re.I)
        for number in h["storm_events_zones"]["numbers"]:
            by_zone.setdefault((state, number), []).append((h, pattern))
    return by_county, by_zone


def match_row(row, hubs, matchers):
    """Return a list of (hub, match_method, distance_mi) for one Storm Events record."""
    by_county, by_zone = matchers
    state, cz = to_int(row["STATE_FIPS"]), to_int(row["CZ_FIPS"])
    if row["EVENT_TYPE"] in RADIUS_TYPES:
        lat1, lon1 = to_float(row["BEGIN_LAT"]), to_float(row["BEGIN_LON"])
        lat2, lon2 = to_float(row["END_LAT"]), to_float(row["END_LON"])
        if lat1 is None:  # no coordinates: fall back to the county
            return [(h, "county_no_coordinates", None) for h in by_county.get((state, cz), [])]
        found = []
        for h in hubs:
            d = path_distance_mi(h, lat1, lon1, lat2, lon2)
            if d is not None and d <= RADIUS_MI:
                found.append((h, "radius", round(d, 1)))
        return found
    if row["CZ_TYPE"] == "C":
        return [(h, "county", None) for h in by_county.get((state, cz), [])]
    if row["CZ_TYPE"] == "Z":
        return [(h, "zone", None) for h, pattern in by_zone.get((state, cz), [])
                if pattern.search(row["CZ_NAME"])]
    return []


def make_date(yearmonth, day):
    ym = to_int(yearmonth)
    d = to_int(day)
    if ym is None or d is None:
        return None
    return f"{ym // 100:04d}-{ym % 100:02d}-{d:02d}"


def process_year(year, file_name, created, hubs, matchers):
    rows_scanned, type_counts, matched = 0, Counter(), []
    for attempt in range(1, 4):
        try:
            with http_get(FILES_URL + file_name, timeout=300) as resp:
                text = io.TextIOWrapper(gzip.GzipFile(fileobj=resp), encoding="utf-8", errors="replace", newline="")
                for row in csv.DictReader(text):
                    rows_scanned += 1
                    type_counts[row["EVENT_TYPE"]] += 1
                    group = EVENT_GROUPS.get(row["EVENT_TYPE"])
                    if not group:
                        continue
                    for hub, method, distance in match_row(row, hubs, matchers):
                        rec = {k.lower(): row.get(k, "") for k in KEEP_COLUMNS}
                        rec.update({
                            "hub_id": hub["id"],
                            "group": group,
                            "match": method,
                            "distance_mi": distance,
                            "begin_date": make_date(row["BEGIN_YEARMONTH"], row["BEGIN_DAY"]),
                            "end_date": make_date(row["END_YEARMONTH"], row["END_DAY"]),
                        })
                        matched.append(rec)
            break
        except Exception as e:
            if attempt == 3:
                raise
            print(f"  {year}: error ({e}), retrying in 20 s", flush=True)
            rows_scanned, type_counts, matched = 0, Counter(), []
            time.sleep(20)
    out = {
        "year": year,
        "source_file": file_name,
        "file_created": created,
        "fetched_at": date.today().isoformat(),
        "rows_scanned": rows_scanned,
        "event_type_counts_all_us": dict(type_counts),
        "records": matched,
    }
    (OUT_DIR / f"{year}.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    return year, rows_scanned, len(matched)


def already_done(year, file_name):
    try:
        saved = json.loads((OUT_DIR / f"{year}.json").read_text(encoding="utf-8"))
        return saved["source_file"] == file_name
    except (OSError, ValueError, KeyError):
        return False


def summary():
    per_hub = {}
    type_names = Counter()
    total = 0
    for year in YEARS:
        saved = json.loads((OUT_DIR / f"{year}.json").read_text(encoding="utf-8"))
        for name, n in saved["event_type_counts_all_us"].items():
            if re.search(r"hurricane|tropical|typhoon|surge", name, re.I):
                type_names[name] += n
        for rec in saved["records"]:
            total += 1
            per_hub.setdefault(rec["hub_id"], Counter())[rec["event_type"]] += 1
    print(f"\nMatched records 1996-2025: {total}")
    print("Tropical / surge event type names seen in the US files:", dict(type_names))
    types = sorted(EVENT_GROUPS)
    print("\nRecords per hub and event type (30 years):")
    print(f"{'hub':13}" + "".join(f"{t[:10]:>11}" for t in types))
    hubs = json.loads(HUBS_FILE.read_text(encoding="utf-8"))["hubs"]
    for h in hubs:
        c = per_hub.get(h["id"], Counter())
        print(f"{h['id']:13}" + "".join(f"{c.get(t, 0):>11}" for t in types))


def main():
    force = "--force" in sys.argv
    hubs = json.loads(HUBS_FILE.read_text(encoding="utf-8"))["hubs"]
    matchers = build_matchers(hubs)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    files = newest_files()
    todo = [(y, *files[y]) for y in YEARS if force or not already_done(y, files[y][0])]
    print(f"{len(YEARS) - len(todo)} years already up to date, {len(todo)} to fetch", flush=True)
    started = time.time()
    with ThreadPoolExecutor(PARALLEL_DOWNLOADS) as pool:
        futures = [pool.submit(process_year, y, name, created, hubs, matchers) for y, name, created in todo]
        for f in futures:
            year, scanned, n = f.result()
            print(f"  {year}: {scanned} rows scanned, {n} matched ({time.time() - started:.0f} s)", flush=True)
    summary()


if __name__ == "__main__":
    main()
