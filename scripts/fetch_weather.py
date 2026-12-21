"""Fetch daily weather for every hub from the Open-Meteo Historical Weather API.

Run: python scripts/fetch_weather.py [--force]
Output: data/raw/weather_daily/<hub_id>.json (one file per hub, 1996-01-01 to 2025-12-31)

- One request per hub for the whole window (~0.5 MB each)
- A 30-year request counts as many API calls, so the script waits between hubs and
  retries on HTTP 429 (rate limit)
- Hubs that already have a complete file are skipped, so a stopped run can be restarted.
  Use --force to fetch everything again
"""
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUBS_FILE = ROOT / "data" / "hubs.json"
OUT_DIR = ROOT / "data" / "raw" / "weather_daily"

API_URL = "https://archive-api.open-meteo.com/v1/archive"
START, END = "1996-01-01", "2025-12-31"
DAILY = ["temperature_2m_max", "temperature_2m_min", "apparent_temperature_max",
         "precipitation_sum", "snowfall_sum", "wind_gusts_10m_max"]
EXPECTED_UNITS = {"temperature_2m_max": "°F", "temperature_2m_min": "°F", "apparent_temperature_max": "°F",
                  "precipitation_sum": "inch", "snowfall_sum": "inch", "wind_gusts_10m_max": "mp/h"}
PAUSE_BETWEEN_HUBS = 35          # seconds
WAIT_MINUTE_LIMIT = 65           # seconds, after "Minutely API request limit exceeded"
WAIT_HOUR_LIMIT = 15 * 60        # seconds, after "Hourly API request limit exceeded"
MAX_RETRIES = 6
HEADERS = {"User-Agent": "weather-risk-mvp (data ingest)"}
EXPECTED_DAYS = (date.fromisoformat(END) - date.fromisoformat(START)).days + 1


def request_hub(hub):
    query = {"latitude": hub["lat"], "longitude": hub["lon"], "start_date": START, "end_date": END,
             "daily": ",".join(DAILY), "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
             "precipitation_unit": "inch", "timezone": hub["timezone"]}
    url = API_URL + "?" + urllib.parse.urlencode(query)
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=180) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            reason = e.read().decode(errors="replace")
            if e.code != 429 or attempt == MAX_RETRIES:
                raise RuntimeError(f"HTTP {e.code}: {reason[:300]}") from e
            wait = WAIT_HOUR_LIMIT if "Hourly" in reason else WAIT_MINUTE_LIMIT
            print(f"  rate limited ({reason[:80]}), waiting {wait} s", flush=True)
            time.sleep(wait)
        except urllib.error.URLError as e:
            if attempt == MAX_RETRIES:
                raise
            print(f"  network error ({e.reason}), retrying in 30 s", flush=True)
            time.sleep(30)


def validate(hub_id, data):
    daily = data["daily"]
    problems = []
    if len(daily["time"]) != EXPECTED_DAYS:
        problems.append(f"{len(daily['time'])} days, expected {EXPECTED_DAYS}")
    if daily["time"][0] != START or daily["time"][-1] != END:
        problems.append(f"range {daily['time'][0]}..{daily['time'][-1]}")
    for var, unit in EXPECTED_UNITS.items():
        if var not in daily:
            problems.append(f"missing {var}")
        elif data["daily_units"].get(var) != unit:
            problems.append(f"{var} unit {data['daily_units'].get(var)!r}, expected {unit!r}")
    nulls = {v: sum(x is None for x in daily[v]) for v in DAILY if v in daily}
    return problems, nulls


def is_complete(path):
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        return len(saved["daily"]["time"]) == EXPECTED_DAYS
    except (OSError, ValueError, KeyError):
        return False


def main():
    force = "--force" in sys.argv
    hubs = json.loads(HUBS_FILE.read_text(encoding="utf-8"))["hubs"]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fetched, failed = 0, []
    for i, hub in enumerate(hubs, 1):
        path = OUT_DIR / f"{hub['id']}.json"
        if not force and is_complete(path):
            print(f"[{i}/{len(hubs)}] {hub['id']}: already complete, skipped", flush=True)
            continue
        if fetched:
            time.sleep(PAUSE_BETWEEN_HUBS)
        print(f"[{i}/{len(hubs)}] {hub['id']}: fetching {START}..{END}", flush=True)
        try:
            data = request_hub(hub)
        except Exception as e:  # keep going with the other hubs
            print(f"  FAILED: {e}", flush=True)
            failed.append(hub["id"])
            continue
        fetched += 1
        problems, nulls = validate(hub["id"], data)
        record = {
            "hub_id": hub["id"],
            "source": "Open-Meteo Historical Weather API (ERA5 reanalysis)",
            "fetched_at": date.today().isoformat(),
            "requested": {"lat": hub["lat"], "lon": hub["lon"], "start": START, "end": END},
            "grid_point": {"lat": data["latitude"], "lon": data["longitude"], "elevation_m": data.get("elevation")},
            "timezone": data.get("timezone"),
            "daily_units": data["daily_units"],
            "null_counts": nulls,
            "daily": data["daily"],
        }
        path.write_text(json.dumps(record, separators=(",", ":")), encoding="utf-8")
        status = "OK" if not problems else "PROBLEMS: " + "; ".join(problems)
        print(f"  saved {path.name} ({path.stat().st_size/1e6:.2f} MB), nulls {sum(nulls.values())}, {status}", flush=True)

    print(f"\nDone. Fetched {fetched}, failed {len(failed)}: {failed or '-'}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
