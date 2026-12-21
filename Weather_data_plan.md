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
| Max / min temperature | °F | Winter (min ≤ 0°F), Extreme heat (max ≥ 110°F) |
| Max heat index (apparent temperature) | °F | Extreme heat (≥ 115°F) |
| Precipitation total | in | Flood (≥ 3" in a day) |
| Snowfall | in | Winter (≥ 6" in a day), snowfall-day questions (e.g. Denver) |
| Max wind gust | mph | Winter (blizzard: snow with gusts ≥ 35 mph), Severe storms (≥ 58 mph) |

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
- An event belongs to a hub if it is recorded in the hub's **county** or **forecast zone**, or is within the group's radius from the hub's coordinates (10 mi for tornadoes)
- County-based events: Flash Flood, Flood, Tornado, Hail, Thunderstorm Wind. Zone-based events: Ice Storm, Winter Storm, Heavy Snow, Blizzard, Extreme Cold/Wind Chill, Heat / Excessive Heat, Hurricane, Tropical Storm, Coastal Flood, Storm Surge/Tide
- `hubs.json` holds each hub's `state_fips`, `county_fips`, `forecast_zone` and `nws_office` for this matching
- No double counting: each event is counted in one hazard group only. A hurricane's flooding is a flood event with cause "tropical cyclone"

# Hazards list

| # | Hazard group | Includes | How it closes the hub | Absolute disruption threshold (starting assumption) |
|---|---|---|---|---|
| 1 | Winter | Heavy snow / blizzard, ice storm / freezing rain, extreme cold | Access, roof load, travel bans, power (grid failure), frozen pipes | Snowfall ≥ 6" in a day, or snow with gusts ≥ 35 mph (blizzard), or an Ice Storm event recorded in the hub's forecast zone (stands in for ice ≥ 0.25"), or min temperature ≤ 0°F |
| 2 | Tropical cyclone | Hurricane, tropical storm | Damage, power, evacuation | A Hurricane or Tropical Storm event (winds ≥ 39 mph) recorded in the hub's forecast zone |
| 3 | Flood | One hazard with a flood type field: flash / river / coastal (incl. storm surge) | Access, water inside, evacuation (coastal) | Daily precipitation ≥ 3", or a recorded flood event in the hub's area |
| 4 | Severe storms | Tornado, hail, thunderstorm wind / derecho | Damage, power | Wind gust ≥ 58 mph, or hail ≥ 2", or a tornado (EF1+) within 10 mi |
| 5 | Extreme heat | Extreme levels only | Power (grid failure / rolling blackouts), unsafe for staff | Max temperature ≥ 110°F, or heat index ≥ 115°F |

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
| 2 | Ice / freezing rain | **NOAA Storm Events Database** | Yearly CSV files (gz) | `event_type = Ice Storm` (zone-based). Ice amount only in `event_narrative` |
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

### Step 0: From disruption days to events
- **Event**: consecutive disruption days of the same hazard group at a hub. Days 1 day apart are merged into one event. Event records (Storm Events) use their `begin` to `end` dates
- **Duration (D)**: the number of days in the event. Measured from each hub's own data, so it differs by location
- **Severity tier**: each event is Moderate or Severe, read from fields we already have
- **Recovery days (R)**: days the hub stays closed after the weather ends, set by group and severity tier (starting assumption)
- **Closure days per event: C = D + R**

| Hazard group | Severe if | Moderate otherwise | Recovery days R (Moderate / Severe) |
|---|---|---|---|
| Winter | Snowfall ≥ 12" in the event, or blizzard, or an Ice Storm event | Any other winter disruption day | 1 / 3 |
| Tropical cyclone | Hurricane event | Tropical Storm event | 2 / 7 |
| Flood | River or coastal flood event, or event damage ≥ $1M | Flash flood or daily precipitation ≥ 3" only | 1 / 5 |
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
- The Winter rule "min temperature ≤ 0°F" may count many days a year in the northern hubs (e.g. Minneapolis), and make cold alone dominate their EAI. If so, consider requiring 2 or more consecutive days, or a lower value (e.g. ≤ −10°F)


## Assumptions taken in the process
- Hubs: 15 main US cities listed in `hubs.json`, measured at city-center coordinates (no exact hub sites)
- All hubs are same kind, no considerations in hub type and all kind of risks are taken into considerations 
- T9here is no data on company past closure and delay logs
- For now all periods and times of year will be counted as the same business expectations, no special consideration for business peaks 
- KPI values are starting assumptions, not measured: recovery days (R), severity tiers, avoidable shares, fix cost and time tiers, and the importance rule. The agent states this in its answers
- Hub importance comes only from the number of main Interstates through the metro (no data on the company's hub network or freight volume)
- Fix costs and times are general tiers per hazard group, the same for every hub (no site surveys)