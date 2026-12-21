"""Check that every planned data field can be fetched from the 2 sources.

Run: python scripts/check_sources.py
Uses only the Python standard library. Saves nothing to disk.
"""
import csv
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUBS = {h["id"]: h for h in json.load(open(ROOT / "data" / "hubs.json", encoding="utf-8"))["hubs"]}
UA = {"User-Agent": "weather-risk-mvp (source check)"}

OM_URL = "https://archive-api.open-meteo.com/v1/archive"
DAILY = ["temperature_2m_max", "temperature_2m_min", "apparent_temperature_max",
         "precipitation_sum", "snowfall_sum", "wind_gusts_10m_max"]
SE_DIR = "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
SE_COLUMNS = ["EVENT_TYPE", "BEGIN_DATE_TIME", "END_DATE_TIME", "STATE_FIPS", "CZ_TYPE", "CZ_FIPS",
              "CZ_NAME", "WFO", "DAMAGE_PROPERTY", "MAGNITUDE", "MAGNITUDE_TYPE", "TOR_F_SCALE",
              "TOR_LENGTH", "TOR_WIDTH", "BEGIN_LAT", "BEGIN_LON", "END_LAT", "END_LON",
              "FLOOD_CAUSE", "EVENT_NARRATIVE", "EPISODE_NARRATIVE", "EVENT_ID"]


def get(url, headers=None, max_bytes=None, timeout=180):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    t = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read(max_bytes) if max_bytes else r.read()
        return r.status, dict(r.headers), body, time.time() - t


def om(hub_ids, start, end, daily=DAILY):
    hubs = [HUBS[h] for h in hub_ids]
    q = {"latitude": ",".join(str(h["lat"]) for h in hubs),
         "longitude": ",".join(str(h["lon"]) for h in hubs),
         "start_date": start, "end_date": end, "daily": ",".join(daily),
         "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
         "precipitation_unit": "inch", "timezone": "auto"}
    url = OM_URL + "?" + urllib.parse.urlencode(q)
    for attempt in range(3):
        try:
            status, _, body, secs = get(url)
            data = json.loads(body)
            return (data if isinstance(data, list) else [data]), secs, len(body)
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:200]
            print(f"    HTTP {e.code}: {msg}")
            if e.code == 429 and attempt < 2:
                print("    rate limited, waiting 65 s"); time.sleep(65); continue
            raise


def check_open_meteo():
    print("=== Open-Meteo Historical Weather API ===")

    print("\n[1] All 15 hubs in one call, 2025-12-01..2025-12-07")
    res, secs, size = om(list(HUBS), "2025-12-01", "2025-12-07")
    print(f"    {len(res)} locations returned in {secs:.1f} s")
    for hid, r in zip(HUBS, res):
        d = r["daily"]
        missing = [v for v in DAILY if v not in d]
        nulls = sum(x is None for v in DAILY for x in d.get(v, []))
        print(f"    {hid:13} grid {r['latitude']:.2f},{r['longitude']:.2f} elev {r.get('elevation')} m "
              f"tz {r.get('timezone')} missing={missing or '-'} nulls={nulls}")

    thresholds = {
        "snow >= 6 in/day": ("snowfall_sum", lambda x: x >= 6),
        "min <= 0 F": ("temperature_2m_min", lambda x: x <= 0),
        "gust >= 58 mph": ("wind_gusts_10m_max", lambda x: x >= 58),
        "precip >= 3 in/day": ("precipitation_sum", lambda x: x >= 3),
        "max >= 110 F": ("temperature_2m_max", lambda x: x >= 110),
        "heat index >= 115 F": ("apparent_temperature_max", lambda x: x >= 115),
    }
    for hid in ["denver", "minneapolis", "phoenix", "houston"]:
        print(f"\n[2] {hid}: full window 1996-01-01..2025-12-31")
        (r,), secs, size = om([hid], "1996-01-01", "2025-12-31")
        d = r["daily"]
        n = len(d["time"])
        print(f"    {n} days, {size/1e6:.1f} MB, {secs:.1f} s, first {d['time'][0]}, last {d['time'][-1]}")
        print(f"    daily_units: {r['daily_units']}")
        for v in DAILY:
            vals = [x for x in d[v] if x is not None]
            print(f"    {v:26} nulls={n-len(vals):4}  min={min(vals):7.2f}  max={max(vals):7.2f}")
        yearly_snow = sum(x or 0 for x in d["snowfall_sum"]) / 30
        print(f"    average yearly snowfall: {yearly_snow:.1f} (unit: {r['daily_units']['snowfall_sum']})")
        print("    days meeting each disruption threshold over 30 years (days per year):")
        for name, (v, test) in thresholds.items():
            c = sum(1 for x in d[v] if x is not None and test(x))
            print(f"      {name:22} {c:5}  ({c/30:.1f}/yr)")
        idx25 = [i for i, t in enumerate(d["time"]) if t.startswith("2025")]
        snow25 = sum(1 for i in idx25 if (d["snowfall_sum"][i] or 0) >= 0.1)
        print(f"    2025 snow days (>= 0.1): {snow25} of {len(idx25)} = {snow25/len(idx25):.1%}")
        time.sleep(15)

    print("\n[3] Live tool call: phoenix 2024, one variable")
    (r,), secs, size = om(["phoenix"], "2024-01-01", "2024-12-31", ["temperature_2m_max"])
    hot = sum(1 for x in r["daily"]["temperature_2m_max"] if x is not None and x >= 100)
    print(f"    {secs:.1f} s, {size/1e3:.0f} KB, days >= 100 F: {hot}")


def check_storm_events():
    print("\n=== NOAA Storm Events Database ===")
    status, _, body, secs = get(SE_DIR)
    html = body.decode(errors="replace")
    files = re.findall(r'StormEvents_details-ftp_v1\.0_d(\d{4})_c(\d{8})\.csv\.gz</a></td>\s*'
                       r'<td[^>]*>[^<]*</td>\s*<td[^>]*>\s*(\d+)\s*</td>', html)
    newest = {}
    for year, c, size in files:
        if year not in newest or c > newest[year][0]:
            newest[year] = (c, f"{int(size)/1e6:.1f}M")
    years = [str(y) for y in range(1996, 2026)]
    missing = [y for y in years if y not in newest]
    print(f"[1] Directory listing: {len(files)} details files, years {min(newest)}-{max(newest)}")
    print(f"    missing years in 1996-2025: {missing or 'none'}")
    for y in ["1996", "2005", "2017", "2024", "2025"] + sorted(y for y in newest if y > "2025"):
        if y in newest:
            print(f"    {y}: c{newest[y][0]}  size {newest[y][1]}")
    total_mb = 0
    for y in years:
        if y in newest:
            s = newest[y][1]
            mult = {"K": 1e-3, "M": 1, "G": 1e3}.get(s[-1], 1e-6)
            total_mb += float(s.rstrip("KMG")) * mult
    print(f"    total compressed size 1996-2025: about {total_mb:.0f} MB")

    y = "2024"
    url = f"{SE_DIR}StormEvents_details-ftp_v1.0_d{y}_c{newest[y][0]}.csv.gz"
    print(f"\n[2] First 256 KB of the {y} file (format check, in memory only)")
    status, headers, raw, secs = get(url, headers={"Range": "bytes=0-262143"}, max_bytes=262144)
    print(f"    HTTP {status}, {len(raw)/1e3:.0f} KB read in {secs:.1f} s")
    text = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(raw).decode("latin-1")
    text = text[: text.rfind("\n")]
    rows = list(csv.DictReader(io.StringIO(text)))
    cols = list(rows[0].keys())
    print(f"    {len(rows)} rows parsed, {len(cols)} columns")
    print(f"    planned columns missing: {[c for c in SE_COLUMNS if c not in cols] or 'none'}")
    types = {}
    for r in rows:
        types[r["EVENT_TYPE"]] = types.get(r["EVENT_TYPE"], 0) + 1
    print(f"    event types in sample: {dict(sorted(types.items(), key=lambda x: -x[1]))}")
    print(f"    CZ_TYPE values: {sorted({r['CZ_TYPE'] for r in rows})}")
    print(f"    BEGIN_DATE_TIME example: {rows[0]['BEGIN_DATE_TIME']!r}")
    dmg = [r["DAMAGE_PROPERTY"] for r in rows if r["DAMAGE_PROPERTY"]]
    print(f"    DAMAGE_PROPERTY examples: {sorted(set(dmg))[:8]}  (empty in {len(rows)-len(dmg)} of {len(rows)} rows)")
    for t, col in [("Tornado", "TOR_F_SCALE"), ("Hail", "MAGNITUDE"), ("Thunderstorm Wind", "MAGNITUDE"),
                   ("Flash Flood", "FLOOD_CAUSE"), ("Flood", "FLOOD_CAUSE")]:
        vals = sorted({r[col] for r in rows if r["EVENT_TYPE"] == t})[:6]
        if vals:
            print(f"    {t:18} {col}: {vals}")
    nar = [len(r["EVENT_NARRATIVE"]) for r in rows if r["EVENT_NARRATIVE"]]
    if nar:
        print(f"    EVENT_NARRATIVE length: median {sorted(nar)[len(nar)//2]}, max {max(nar)} chars, "
              f"empty in {len(rows)-len(nar)} rows")


if __name__ == "__main__":
    import sys
    if "--storm-only" not in sys.argv:
        check_open_meteo()
    check_storm_events()
