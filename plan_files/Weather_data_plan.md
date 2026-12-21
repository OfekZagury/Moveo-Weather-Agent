# Weather Data requirements
* Data is needed for the 15 hubs listed in `hubs.json`. Each hub is a city, measured at its city-center coordinates.
- Disruption counts as a hub shutdown only. can be caused by the following:
1. Damage: the building or yard is damaged (roof, doors, water inside).
2. Access: roads around the hub can't be driven. 
3. Power: the grid is down longer than backup can cover.
4. Safety or orders: evacuation orders, travel bans, or conditions unsafe for staff.
- Thresholds: absolute only. One fixed set of values for every hub, defined per hazard group in the Hazards list.
- Frequent nuisances vs. rare catastrophes: have data for each hazard group its return periods ("1-in-10 / 1-in-50 year event"), its consecutive days and typical recovery time. The sum of all hazard groups for a hub will be calculated to: expected annual impact
- The weather is measured at the hub's coordinates from `hubs.json`. Region questions (e.g. "Midwest") use the hub's `region` field.
- Data window: **1996–2025 (30 full years)** for all sources, so daily weather and event records cover the same years
  * Why 30 years: rare hazards (e.g. a hurricane or ice storm in one zone, once every 10–20 years) need a long record; 10 years would give 0 or 1 events and a misleading probability. 30 years is also the WMO standard period for climate normals
  * Why from 1996: event records include all event types only from 1996; earlier years would mix in a different kind of record
  * Annual probability per hub, per hazard group = years with at least 1 event ÷ 30
  * Trend check: the same rate over the last 10 years (2016–2025), shown next to the 30-year rate to tell if a hazard is rising or falling at the hub
  * Caveat: even with 30 years, hurricane probability for a single hub is uncertain because the number of events is small
- Hazard groups: the 5 groups in the Hazards list (Winter, Tropical cyclone, Flood, Severe storms, Extreme heat)
- what conditions cannot be avoided and are not solvable no matter how much will be spent on them? 
for example, a snow closes all roads around hub, will it matter how we invest in it?

# Weather data
**daily weather** source for everyday measurements, plus **event records** for the hazards that daily weather can't measure (ice amounts, hurricanes, flood type, tornadoes, hail).
- Data is needed for every hub in `hubs.json`
- All values in US units (°F, inches, mph, miles)
- Time range: 1996–2025 (see the data window in Weather Data requirements)

### 1. Daily weather
One record per hub, per day, at the hub's coordinates.

| Variable | Unit | Used for |
|---|---|---|
| Max / min temperature | °F | Winter (min ≤ −10°F), Extreme heat (max ≥ 115°F) |
| Max heat index (apparent temperature) | °F | Extreme heat (≥ 115°F) |
| Precipitation total | in | Flood (≥ 3" in a day) |
| Snowfall | in | Winter (≥ 6" in a day), snowfall-day questions (e.g. Denver) |
| Max wind gust | mph | Winter (blizzard: snow ≥ 4" with gusts ≥ 45 mph), Severe storms (≥ 58 mph) |

Also used for the general weather conditions summary of each hub (monthly averages calculated from the daily data).

### 2. Ice / freezing rain amounts
Daily weather data usually doesn't include ice amounts, so these come from event records.

| Field | Unit |
|---|---|
| Date (start and end) | date |
| Ice accumulation (only in the event's text description, when mentioned) | in |
| Location (forecast zone) | - |

Used for: Winter (Ice Storm event in the hub's forecast zone). An Ice Storm event is normally recorded when ice reaches the local warning level (typically 0.25–0.5"), so the event itself stands in for the ice ≥ 0.25" threshold.

### 3. Tropical storm / hurricane events
Hurricane and tropical storm events recorded in the hub's forecast zone.

| Field | Unit |
|---|---|
| Event type (Hurricane / Tropical Storm) | - |
| Date (start and end) | date |
| Location (forecast zone) | - |
| Storm name, max wind / category (only in the event's text description, when mentioned) | - / mph / 1–5 |

Used for: Tropical cyclone (Hurricane or Tropical Storm event in the hub's forecast zone), e.g. Miami vs Houston.

### 4. Flood events with type
Flood history for each hub.

| Field | Unit |
|---|---|
| Flood type | flash / river / coastal (incl. storm surge) |
| Date (start and end) | date |
| Location (county or coordinates) | - |
| Cause (e.g. heavy rain, tropical cyclone) | - |

Used for: Flood (recorded flood event in the hub's area), flood type and duration.

### 5. Tornado and hail events
Tornado and hail history for each hub.

| Event | Field | Unit |
|---|---|---|
| Tornado | Date | date |
| Tornado | EF rating | EF0–EF5 |
| Tornado | Location or path (to calculate distance to the hub) | coordinates / mi |
| Hail | Date | date |
| Hail | Hail size | in |
| Hail | Location (county or coordinates) | - |

Used for: Severe storms (tornado EF1+ within 10 mi, hail ≥ 2").

### Common fields for all event records (sections 2–5)
Besides the fields above, every event should have, where available:
- **Damage estimate ($)**: shows how severe the event was
- **Short description**: lets the agent cite real events when explaining a ranking (e.g. "the Feb 2021 freeze in Dallas")

### Matching events to a hub
- An event belongs to a hub if it is within **10 mi** of the hub's coordinates (flood, flash flood, hail, thunderstorm wind, tornado records, which have coordinates), or is recorded in the hub's **forecast zone** (ice storm, winter storm, blizzard, extreme cold, tropical, coastal flood / storm surge records, which have no coordinates)
- Why distance and not county: a county can be far larger than the hub's surroundings. With county matching, Maricopa County (Phoenix, ~9,200 sq mi) gave 580 flash flood records and all hubs got 12–54 closure days a year (changed 2026-12-21)
- County-based events: Flash Flood, Flood, Tornado, Hail, Thunderstorm Wind. Zone-based events: Ice Storm, Winter Storm, Heavy Snow, Blizzard, Extreme Cold/Wind Chill, Heat / Excessive Heat, Hurricane, Tropical Storm, Coastal Flood, Storm Surge/Tide
- `hubs.json` holds each hub's `state_fips`, `county_fips`, `forecast_zone` and `nws_office` for this matching
- Zones were renumbered during 1996–2025 (e.g. Chicago zone 14 "Cook" → 104 "Central Cook" in 2020, Phoenix 23 "Greater Phoenix Area" → 543 "Central Phoenix" in 2018, Miami uses both 74 "Metropolitan Miami-Dade" and 173 "Coastal Miami-Dade"). So each hub has `storm_events_zones` in `hubs.json`: all zone numbers that covered it over the years + a regex its zone name must match. A zone record matches only if both fit (a reused number in another place does not match)
- Distance = the shortest distance from the hub to the record's begin–end segment (a point when there is no end point). Records without coordinates (mostly older years) fall back to the hub's county
- No double counting: each event is counted in one hazard group only. A hurricane's flooding is a flood event with cause "tropical cyclone"

# Hazards list

| # | Hazard group | Includes | How it closes the hub | Absolute disruption threshold (starting assumption) |
|---|---|---|---|---|
| 1 | Winter | Heavy snow / blizzard, ice storm / freezing rain, extreme cold | Access, roof load, travel bans, power (grid failure), frozen pipes | Snowfall ≥ 6" in a day, or snow ≥ 4" with gusts ≥ 45 mph (blizzard; changed from "any snow with gusts ≥ 35 mph", which the model data met too often), or an Ice Storm event recorded in the hub's forecast zone (stands in for ice ≥ 0.25"), or a Blizzard, Winter Storm or Extreme Cold/Wind Chill record in the hub's forecast zone (added 2026-12-21: the model data misses events like Winter Storm Uri), or min temperature ≤ −10°F |
| 2 | Tropical cyclone | Hurricane, tropical storm | Damage, power, evacuation | A Hurricane or Tropical Storm event (winds ≥ 39 mph) recorded in the hub's forecast zone |
| 3 | Flood | One hazard with a flood type field: flash / river / coastal (incl. storm surge) | Access, water inside, evacuation (coastal) | Daily precipitation ≥ 3", or a flash / river flood record within 10 mi of the hub, or a coastal flood record in the hub's forecast zone |
| 4 | Severe storms | Tornado, hail, thunderstorm wind / derecho | Damage, power | Wind gust ≥ 58 mph, or hail ≥ 2", or a tornado (EF1+) within 10 mi |
| 5 | Extreme heat | Extreme levels only | Power (grid failure / rolling blackouts), unsafe for staff | Max temperature ≥ 115°F, or heat index ≥ 115°F |

A day that meets a group's threshold counts as one **disruption day** for that group.

Out of scope for the MVP: wildfire, earthquake (not weather).


## Weather API
- Requirements from API:
* Public
* very commonly used 
* Reliable
* Have all the data needed for the agent described in the 'Weather Data and questions'

### Selected sources

| # | Data kind | Source | Access | Key fields |
|---|---|---|---|---|
| 1 | Daily weather | **Open-Meteo Historical Weather API** | REST / JSON, no key. `https://archive-api.open-meteo.com/v1/archive` | Daily: `temperature_2m_max`, `temperature_2m_min`, `apparent_temperature_max` (heat index), `precipitation_sum`, `snowfall_sum`, `wind_gusts_10m_max`. Units: `temperature_unit=fahrenheit`, `wind_speed_unit=mph`, `precipitation_unit=inch` |
| 2 | Ice / freezing rain | **NOAA Storm Events Database** | Yearly CSV files (gz) | `event_type = Ice Storm` (zone-based). Ice amount only in `event_narrative`. Also `Blizzard`, `Winter Storm`, `Extreme Cold/Wind Chill` (zone-based) as winter triggers |
| 3 | Hurricanes / tropical storms | **NOAA Storm Events Database** | Yearly CSV files (gz) | `event_type = Hurricane (Typhoon)`, `Tropical Storm`, `Tropical Depression` (zone-based) |
| 4 | Flood events with type | **NOAA Storm Events Database** | Yearly CSV files (gz) | `Flash Flood` → flash, `Flood` → river (also includes slow urban floods), `Coastal Flood` / `Storm Surge/Tide` → coastal. `flood_cause` gives the cause |
| 5 | Tornado and hail | **NOAA Storm Events Database** | Yearly CSV files (gz) | Tornado: `tor_f_scale` (EF0–EF5), `begin_lat/lon`, `end_lat/lon`, `tor_length`, `tor_width`. Hail: `magnitude` = hail size (in). Thunderstorm Wind: `magnitude` = gust in knots (× 1.15 for mph) |

Data window for all sources: 1996–2025 (see Weather Data requirements).

### NOAA Storm Events Database details
- Files: `https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/`, one file per year: `StormEvents_details-ftp_v1.0_dYYYY_cYYYYMMDD.csv.gz` (`d` = data year, `c` = file creation date; use the newest `c` for each year). About 10–16 MB compressed per year
- Coverage: all event types from 1996 (earlier years have tornado / hail / wind only), updated up to recent months
- Fields used for all events: `event_type`, `begin_date_time`, `end_date_time`, `state_fips`, `cz_type` (C = county, Z = forecast zone), `cz_fips`, `cz_name`, `wfo`, `damage_property` (e.g. `10.00K`, `1.50M`), `event_narrative`, `episode_narrative`
- No query API: the ingest script downloads the yearly files once, filters them to the 15 hubs and saves the result as JSON. Not fetched at request time

### How each source is used
- **Offline ingest script** (run once, then on a schedule): Open-Meteo daily data for each hub + Storm Events files → filtered and calculated per hub → saved to static JSON
- **Live call at question time** (optional): Open-Meteo for questions on a time range not stored (e.g. "% of days with snowfall in Denver last year")

### Source check results (2026-12-21, `scripts/check_sources.py`)
Open-Meteo:
- All 15 hubs return all 6 daily variables with no missing values
- Full window per hub (1996-01-01 to 2025-12-31): 10,958 days, ~0.5 MB, ~1 s per request
- `snowfall_sum` comes back in inches when `precipitation_unit=inch` (checked in `daily_units`)
- Rate limit: a 30-year request counts as many calls. The 3rd full-window request within a minute got HTTP 429 ("Minutely API request limit exceeded"), so the ingest script waits between hubs and retries on 429. The hourly limit (5,000 calls) is also reached after ~7–10 full-window requests, so a full fetch of the 15 hubs takes ~1–2 hours (the script waits 15 min on "Hourly API request limit exceeded" and skips hubs already saved when restarted)
- Live call (1 hub, 1 year, 1 variable): 0.4 s, fast enough for `query_live_weather`
- Model data smooths extremes: Denver averages 46" of snow a year (less than station records), and gusts ≥ 58 mph appear only 0–0.2 days a year. Severe storm wind comes mainly from Storm Events `Thunderstorm Wind` records
- Example: Denver 2025 had snowfall ≥ 0.1" on 33 of 365 days (9.0%)

Storm Events:
- All years 1996–2025 are available. The 2025 file was updated 2026-11-19 (complete). Total size for 1996–2025: ~342 MB compressed
- Format checked on the first 256 KB of the 2024 file (1,605 rows): all planned columns are present, `CZ_TYPE` has both `C` and `Z`
- `BEGIN_DATE_TIME` has a 2-digit year (e.g. `16-NOV-24 02:30:00`): build dates from `BEGIN_YEARMONTH` + `BEGIN_DAY` / `END_YEARMONTH` + `END_DAY` instead
- `TOR_F_SCALE` can be `EFU` (rating unknown): not counted as EF1+
- `DAMAGE_PROPERTY` looks like `0.25K` / `1.50M` and is empty in ~15% of rows (treated as unknown, not 0)
- Event narratives are short (median 105 characters), so the 300-character cut rarely shortens them; `events.json` is likely ~1–2 MB
- Full run of `fetch_storm_events.py` (2026-12-21): 13,770 records matched to the hubs (18 MB raw). Known storms are found (e.g. Miami: Katrina and Wilma 2005; Houston: Rita 2005, Ike 2008, Harvey 2017). The event type is `Hurricane (Typhoon)`; plain `Hurricane` does not appear
- Gap found: the 2024 file has no Harris County (Houston) records at all for July 2024, so Hurricane Beryl is missing. Storm Events can have such gaps; the agent should say that event records may be incomplete
- `DAMAGE_PROPERTY` is empty in 27% of matched records. Narratives: median 97 characters, 90% under 481

### References
- Open-Meteo: https://open-meteo.com/en/docs/historical-weather-api
- Storm Events files and format: https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/ (format: `Storm-Data-Bulk-csv-Format.pdf` in the same folder)

# Weather risk and investment priority ranking and KPI
How should the ranking be done, what logic can be used, take these points into considerations:
1. Priority of location of a hub - if its central and has access to many other roads and hubs connected to it
2. Severeness of the optional weather hazards in the area
3. What operations the hub needs? (only roof, stronger walls) how much work and investments is it, how much time it takes
4. Will extra investment in hub resilience improve the chances of hub to still work under hazard conditions
5. What is the time period of hazards and conditions? long time periods should be considered with higher priority

The score has 2 factors, both calculated per hub and per hazard group from the 1996–2025 data:
1. **Pure risk: Expected Annual Impact (EAI)**: how many days a year the hub is expected to be closed
2. **Investment Priority Score (IPS)**: how much a fix is worth, based on the avoidable risk, the hub's importance and the fix's cost and time

Both factors use the hazard rates (EAI is part of IPS). All scoring is deterministic: the same data always gives the same result.

**Two criteria per hub.** Each hub is presented on two separate criteria, never merged into one score:
1. **Risk factor** = hub EAI = closure days of all events in 1996–2025 ÷ 30 years (sum of the 5 groups). How exposed the hub is
2. **Investment profitability** = the hub's highest group IPS. How much the best fix is worth for its cost and time. Relative, no unit, not a dollar return. Its group is "invest first in"

`hubs.json` stores the definitions and formulas in a top-level `criteria` block, and each hub has its own `criteria` block: value, driving group (and fix), and the calculation written out with the hub's numbers (e.g. "701 closure days in 1996-2025 / 30 years = 23.37"). `check_database.py` checks that each calculation gives its stored value.

### Step 0: From disruption days to events
- **Event**: consecutive disruption days of the same hazard group at a hub. Days 1 day apart are merged into one event. Event records (Storm Events) use their `begin` to `end` dates
- **Duration (D)**: the number of days in the event. Measured from each hub's own data, so it differs by location
- **Severity tier**: each event is Moderate or Severe, read from fields we already have
- **Recovery days (R)**: days the hub stays closed after the weather ends, set by group and severity tier (starting assumption)
- **Closure days per event: C = D + R**

| Hazard group | Severe if | Moderate otherwise | Recovery days R (Moderate / Severe) |
|---|---|---|---|
| Winter | Snowfall ≥ 12" in the event, or blizzard (model data or a Blizzard record), or an Ice Storm event | Any other winter disruption day (incl. Winter Storm and Extreme Cold records) | 1 / 3 |
| Tropical cyclone | Hurricane event, or model gust ≥ 74 mph (hurricane force) during the event (NOAA often records a hurricane as a Tropical Storm away from landfall, e.g. Irma 2017 in Miami-Dade) | Any other Tropical Storm event | 2 / 7 |
| Flood | Coastal flood event, or event damage ≥ $1M, or 3+ disruption days (e.g. Harvey, Allison) (a short river / areal `Flood` record alone is Moderate: NOAA uses it for many small floods) | Any other flood | 1 / 5 |
| Severe storms | Tornado EF2+, or wind gust ≥ 75 mph | Any other severe storm disruption day | 0 / 3 |
| Extreme heat | 3 or more consecutive days | 1–2 days | 0 / 1 |

### Factor 1: Pure risk: Expected Annual Impact (EAI)
- **EAI (hub, group) = sum of closure days (C) of all events in the group ÷ 30**
- **EAI (hub) = sum of EAI over the 5 hazard groups**
- Unit: expected closure days per year (e.g. "Dallas loses about 4 days a year")
- Covers: probability (how many events happened), consecutive days (D), severity and recovery time (R by severity tier). Rare severe events weigh more through their longer recovery
- Shown next to the score, not part of it:
  * Annual probability p = years with at least 1 event ÷ 30
  * Return period = 1 ÷ p (e.g. "1 in 3 years"). Not in the formula: it is the same as p, so it would count probability twice
  * Severe-tier return period = 1 ÷ (years with a Severe event ÷ 30)
  * Trend: EAI over 2016–2025 next to the 30-year EAI
- Low confidence flag: fewer than 3 events in 30 years for the group
- Hub risk ranking: sort hubs by EAI (hub). Region questions sort only the hubs in that `region`

### Factor 2: Investment Priority Score (IPS)
- **IPS (hub, group) = EAI (hub, group) × Avoidable share (group) × Importance (hub) ÷ (Cost tier (group) × Time tier (group))**
- **Avoidable share**: the part of closure days caused by damage or power, which a fix can prevent. Closures from access (roads) and safety / orders cannot be fixed by investing in the hub. This answers the open question in Weather Data requirements: snow that closes all roads is not solvable, so Winter has a low avoidable share
- **Importance (1–3)**: `importance` field in `hubs.json`, from the number of main (2-digit) Interstates through the metro area (`interstates` field): 4 or more = 3, 2–3 = 2, 0–1 = 1
- **Cost tier**: 1 = under $100k, 2 = $100k–$1M, 3 = over $1M
- **Time tier** (time to apply the fix): 1 = under 3 months, 2 = 3–12 months, 3 = over 12 months
- Lower cost and shorter time give a higher score

| Hazard group | Typical fix | Avoidable share | Cost tier | Time tier |
|---|---|---|---|---|
| Winter | Backup generator, roof snow-load reinforcement, snow and ice removal contract | 0.3 | 2 | 1 |
| Tropical cyclone | Wind-rated roof and doors, shutters, backup generator | 0.3 | 3 | 3 |
| Flood | Flood barriers, raised electrical and equipment, drainage | 0.5 | 2 | 2 |
| Severe storms | Roof and door hardening, backup generator | 0.7 | 2 | 2 |
| Extreme heat | Backup generator, cooling for staff | 0.8 | 1 | 1 |

- Investment ranking: sort all hub × hazard group pairs by IPS (e.g. "Houston, Flood"). A hub's investment priority = its highest IPS, with the matching fix

### Example (made-up numbers)
- A hub has 12 flood events in 30 years, average duration 1.5 days: 4 Severe (R = 5) and 8 Moderate (R = 1)
- Closure days = 12 × 1.5 + 4 × 5 + 8 × 1 = 46, so **EAI = 46 ÷ 30 = 1.5 days a year**
- Events happened in 10 of the 30 years: p = 33%, return period about 1 in 3 years
- Importance = 3: **IPS = 1.5 × 0.5 × 3 ÷ (2 × 2) = 0.56**

### Points to check after the first run
- Checked on 2026-12-21 with `scripts/check_sources.py` (1996–2025 Open-Meteo data): the earlier rules counted too many days. "Min temperature ≤ 0°F" gave Minneapolis 24.5 days a year and Denver 11.7, and "max temperature ≥ 110°F" gave Phoenix 16.7 days a year (its normal summer). Changed to min ≤ −10°F and max ≥ 115°F. Re-check the days per year for every hub after the first full run

### Database check results (2026-12-21)
Run with `scripts/check_database.py` after `scripts/build_database.py` (10-mi matching, flood and blizzard changes).
- **Totals: all checks pass.**
  - All 3,244 events follow the duration / recovery / closure rules.
  - All 75 hub × group scores (EAI, probability, return period, IPS, EAI after fix, shares) equal the values recomputed from `events.json`.
  - `hazard_years.json` matches the events for all 2,250 hub × group × year rows.
  - `weather_monthly.json` matches the raw daily weather for all 5,400 hub-months.
  - Every raw weather day over a threshold (776 days) and every qualifying Storm Events record (5,872) is inside an event of its group.
  - Tropical Depression records are fetched but are not a trigger (by design).
- **Known storms: 32 of 44 found with the expected severity, 5 found but Moderate, 6 missed, 1 known source gap (Beryl).**
  - **Missed, Storm Events winter types not used:** Winter Storm Uri, Feb 2021 (Houston, Dallas). The model data shows Dallas at min −2°F and 1.5" of snow, under the thresholds. Winter uses only `Ice Storm` records, so `Winter Storm` / `Extreme Cold` records are not fetched.
  - **Missed, flooding more than 10 mi from the city-center point or not in the model data:**
    - Houston Tax Day 2016 and Memorial Day 2015 floods: model precipitation < 1" against 10"+ observed.
    - Chicago April 2013 flood: model 1.9", 5"+ observed at O'Hare.
  - **Missed by threshold design:** Atlanta Snow Jam 2014 (2–3" of snow).
  - **Found, but Moderate:**
    - Harvey, Allison and Imelda floods in Houston: flash floods with no recorded damage ≥ $1M within 10 mi.
    - Hurricane Irma in Miami: recorded as Tropical Storm for Miami-Dade, though the model gust was 113 mph.
    - Minneapolis Dec 2010 blizzard: model snow 7.6" against 17" observed.
- Decided and applied the same day: flood Severe at 3+ disruption days; tropical cyclone Severe at model gust ≥ 74 mph; Storm Events `Winter Storm` / `Blizzard` / `Extreme Cold/Wind Chill` zone records added as winter triggers. Results after the rebuild: see "Re-check after the rule changes" below

### Re-check after the rule changes (2026-12-21)
- Storm Events re-fetched with the winter types: 9,550 records matched (+500 winter records). Database rebuilt: 3,579 events.
- **Totals: all checks pass** (same checks as above; 6,372 qualifying Storm Events records, all inside an event).
- **Known storms: 37 of 44 OK, 3 found but Moderate, 3 missed, 1 known gap (Beryl).**
  - Now OK: Harvey, Allison and Imelda floods (Severe by duration); Hurricane Irma in Miami (Severe by model gust 113 mph); Atlanta Snow Jam 2014 (Winter Storm record).
  - Found, but Moderate:
    - Winter Storm Uri in Houston and Dallas: found as Winter Storm events, but the winter Severe rule (snow ≥ 12", blizzard, ice storm) does not cover multi-day cold storms.
    - Minneapolis Dec 2010 blizzard: model snow 7.6" against 17" observed, and the record is a Winter Storm, not a Blizzard.
  - Still missed (stated limits): Houston Tax Day 2016 and Memorial Day 2015 floods and the Chicago April 2013 flood. They were more than 10 mi from the city-center point, and the model rain is far below the observed rain.
- **Effect on the scores:**
  - Hub EAI is now 4.8 to 30.5 closure days a year.
  - Winter rose the most: Minneapolis 13.8 → 20.7, Denver 5.5 → 11.5, Chicago 2.7 → 7.0.
  - Events that come only from Winter Storm / Extreme Cold zone records add 6.1 days a year in Minneapolis, 4.5 in Denver and 2.9 in Chicago. These records cover the whole forecast zone and include storms that did not close roads at the hub.


# Database
Static JSON files in `data/`, written by the offline ingest scripts (see "How each source is used"). The agent only reads them.

| File | What it holds | Expected size |
|---|---|---|
| `hubs.json` | Hub details + both factors (per hazard group and total) + justification text + update dates | < 100 KB |
| `hazard_years.json` | Per hub, per hazard group, per year: events, disruption days, Severe events, closure days | < 500 KB |
| `events.json` | Disruption events matched to each hub (after Step 0), with a description cut to 300 characters | ~2–3 MB |
| `weather_monthly.json` | Per hub, per month: day counts and averages from the daily weather | < 1 MB |

Not stored: raw daily weather rows (~165,000) and raw Storm Events records. The ingest script uses them and keeps only the results above.

Hazard group keys in all files: `winter`, `tropical_cyclone`, `flood`, `severe_storms`, `extreme_heat`.

### Update dates (top level of every file)
- `last_update`: when the ingest script ran
- `data_through`: the last date covered by the data (e.g. `2025-12-31`). This is the date that tells if the data is out of date

### 1. hubs.json
Existing hub fields stay as they are. The ingest script adds `scores` and `justification` to each hub:
```json
{
  "id": "houston",
  "...": "existing fields (city, lat, lon, region, county, zone, interstates, importance)",
  "scores": {
    "eai_total": 6.2,
    "ips_max": 1.1,
    "by_group": {
      "flood": {
        "eai": 2.4,
        "ips": 1.1,
        "annual_probability": 0.6,
        "return_period_years": 1.7,
        "severe_return_period_years": 5.0,
        "eai_last_10y": 3.1,
        "trend_ratio": 1.3,
        "share_of_total": 0.39,
        "eai_after_fix": 1.2,
        "fix": "Flood barriers, raised electrical and equipment, drainage",
        "cost_tier": 2,
        "time_tier": 2,
        "low_confidence": false
      }
    }
  },
  "justification": {
    "top_risk_group": "flood",
    "top_event_ids": ["houston-flood-2017-08-26"],
    "risk_text": "Houston loses about 6.2 days a year ...",
    "investment_text": "Best investment: flood barriers and raised electrical ..."
  }
}
```
- `by_group` has all 5 hazard groups (one shown above)
- Fields calculated by the ingest script, so the LLM never does the math:
  * `trend_ratio` = `eai_last_10y` ÷ `eai` (above 1 = rising). null when `eai` = 0
  * `share_of_total` = `eai` ÷ `eai_total`
  * `eai_after_fix` = `eai` × (1 − avoidable share of the group)
  * `fix`, `cost_tier`, `time_tier`: copied from the fixes table in the KPI section
- `risk_text` and `investment_text` are written by code from the numbers (a fixed template), not by the LLM

### 2. hazard_years.json
Hub → hazard group → year. All 30 years are listed, also years with 0 events:
```json
{
  "last_update": "2026-12-21",
  "data_through": "2025-12-31",
  "hubs": {
    "houston": {
      "flood": {
        "2017": {"events": 3, "disruption_days": 6, "severe_events": 2, "closure_days": 16}
      }
    }
  }
}
```
- Totals over all hazard groups are not stored; they are summed when read
- From this file: annual probability (years with events > 0 ÷ 30), trend (last 10 years), the most common hazard group of a hub

### 3. events.json
One record per disruption event (Step 0 of the KPI), from both sources:
```json
{
  "last_update": "2026-12-21",
  "data_through": "2025-12-31",
  "events": [
    {
      "id": "houston-flood-2017-08-26",
      "hub_id": "houston",
      "group": "flood",
      "type": "river",
      "start": "2017-08-26",
      "end": "2017-08-31",
      "duration_days": 6,
      "severity": "severe",
      "recovery_days": 5,
      "closure_days": 11,
      "trigger": "Flood event recorded in Harris County",
      "damage_usd": 1500000,
      "source": "storm_events",
      "description": "Up to 300 characters of the Storm Events event narrative ..."
    }
  ]
}
```
- `type`: the event type within the group (e.g. flash / river / coastal for flood, tornado / hail / wind for severe storms, snow / ice / cold for winter)
- `trigger`: which threshold was met, with its value (e.g. "Snowfall 8.2 in", "Max temperature 112°F")
- `source`: `storm_events` or `open_meteo`. Events found only in the daily weather have `damage_usd` and `description` = null
- `description`: the event narrative cut to 300 characters. When several records are merged into one event, the narrative of the record with the highest damage is kept
- Expected about 4,500 events (range 2,000–7,000): 15 hubs × 30 years × ~10 events

### 4. weather_monthly.json
Hub → list of months, 1996-01 to 2025-12 (15 hubs × 360 months = 5,400 rows):
```json
{
  "last_update": "2026-12-21",
  "data_through": "2025-12-31",
  "hubs": {
    "denver": [
      {
        "month": "2025-01",
        "days": 31,
        "snow_days": 6,
        "precip_days": 4,
        "days_max_ge_90f": 0,
        "days_min_le_32f": 28,
        "snowfall_in": 7.4,
        "precip_in": 0.6,
        "avg_max_f": 44.1,
        "avg_min_f": 18.9
      }
    ]
  }
}
```
- `snow_days`: days with snowfall ≥ 0.1" (model data shows tiny "trace" snow on many days, so a minimum is needed)
- `precip_days`: days with precipitation ≥ 0.1" (rain and melted snow)
- `days_max_ge_90f` / `days_min_le_32f`: days with max temperature ≥ 90°F / min temperature ≤ 32°F
- Used for: "% of days with snowfall" (sum of `snow_days` ÷ sum of `days` over the requested months) and the usual-conditions summary (each calendar month averaged over 30 years)
- Live Open-Meteo call only for other thresholds (e.g. "days above 100°F") or dates after `data_through`

### How the core questions are answered
| Question | Files used |
|---|---|
| Which hubs in the Midwest are most exposed to winter disruption? | `hubs.json`: filter by `region`, sort by `scores.by_group.winter.eai` |
| Compare Miami and Houston in terms of hurricane and flood exposure | `hubs.json` (`tropical_cyclone` and `flood` scores) + `hazard_years.json` (counts by year) |
| What percentage of days in Denver last year had snowfall? | `weather_monthly.json`: Denver, 2025 months |
| Why is the Dallas hub's weather disruption risk high? | `hubs.json` (`justification`, scores by group) + `events.json` (`top_event_ids`) |


## Assumptions taken in the process
- Hubs: 15 main US cities listed in `hubs.json`, measured at city-center coordinates (no exact hub sites)
- All hubs are same kind, no considerations in hub type and all kind of risks are taken into considerations 
- T9here is no data on company past closure and delay logs
- For now all periods and times of year will be counted as the same business expectations, no special consideration for business peaks 
- KPI values are starting assumptions, not measured: recovery days (R), severity tiers, avoidable shares, fix cost and time tiers, and the importance rule. The agent states this in its answers
- Hub importance comes only from the number of main Interstates through the metro (no data on the company's hub network or freight volume)
- Fix costs and times are general tiers per hazard group, the same for every hub (no site surveys)