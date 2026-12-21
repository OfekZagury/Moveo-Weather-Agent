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
- Answer on time period of data gradually: 10 - 30 years only important hazard events, 5-10 years more frequent event, 0-5 years actual count of days shutdowns and more details
- Hazard groups: the 5 groups in the Hazards list (Winter, Tropical cyclone, Flood, Severe storms, Extreme heat)
- what conditions cannot be avoided and are not solvable no matter how much will be spent on them? 
for example, a snow closes all roads around hub, will it matter how we invest in it?

# Weather data
**daily weather** source for everyday measurements, plus **event records** for the hazards that daily weather can't measure (ice amounts, hurricanes, flood type, tornadoes, hail).
- Data is needed for every hub in `hubs.json`
- All values in US units (°F, inches, mph, miles)
- Time range is decided in the API selection

### 1. Daily weather
One record per hub, per day, at the hub's coordinates.

| Variable | Unit | Used for |
|---|---|---|
| Max / min temperature | °F | Winter (min ≤ 0°F), Extreme heat (max ≥ 110°F) |
| Max heat index (or humidity / dew point to calculate it) | °F | Extreme heat (≥ 115°F) |
| Precipitation total | in | Flood (≥ 3" in a day) |
| Snowfall | in | Winter (≥ 6" in a day), snowfall-day questions (e.g. Denver) |
| Max wind gust | mph | Winter (blizzard: snow with gusts ≥ 35 mph), Severe storms (≥ 58 mph) |

Also used for the general weather conditions summary of each hub (monthly averages calculated from the daily data).

### 2. Ice / freezing rain amounts
Daily weather data usually doesn't include ice amounts, so these come from event records.

| Field | Unit |
|---|---|
| Date (start and end) | date |
| Ice accumulation | in |
| Location (county or coordinates) | - |

Used for: Winter (ice ≥ 0.25").

### 3. Tropical storm / hurricane tracks or events near each hub
Either storm **tracks** (position and strength over time, so the distance to each hub can be calculated) or storm **events** reported for the hub's area.

| Field | Unit |
|---|---|
| Storm name | - |
| Date (start and end) | date |
| Max wind / category | mph / 1–5 |
| Closest distance to the hub | mi |

Used for: Tropical cyclone (winds ≥ 39 mph within 50 mi of the hub), e.g. Miami vs Houston.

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
- An event belongs to a hub if it is in the hub's county, or within the group's radius from the hub's coordinates (50 mi for tropical cyclones, 10 mi for tornadoes)
- Event records are usually reported by county, so `hubs.json` may need a county field. To be decided in the API selection
- No double counting: each event is counted in one hazard group only. A hurricane's flooding is a flood event with cause "tropical cyclone"

# Hazards list

| # | Hazard group | Includes | How it closes the hub | Absolute disruption threshold (starting assumption) |
|---|---|---|---|---|
| 1 | Winter | Heavy snow / blizzard, ice storm / freezing rain, extreme cold | Access, roof load, travel bans, power (grid failure), frozen pipes | Snowfall ≥ 6" in a day, or snow with gusts ≥ 35 mph (blizzard), or ice accumulation ≥ 0.25", or min temperature ≤ 0°F |
| 2 | Tropical cyclone | Hurricane, tropical storm | Damage, power, evacuation | A tropical storm or hurricane (winds ≥ 39 mph) passing within 50 mi of the hub |
| 3 | Flood | One hazard with a flood type field: flash / river / coastal (incl. storm surge) | Access, water inside, evacuation (coastal) | Daily precipitation ≥ 3", or a recorded flood event in the hub's area |
| 4 | Severe storms | Tornado, hail, thunderstorm wind / derecho | Damage, power | Wind gust ≥ 58 mph, or hail ≥ 2", or a tornado (EF1+) within 10 mi |
| 5 | Extreme heat | Extreme levels only | Power (grid failure / rolling blackouts), unsafe for staff | Max temperature ≥ 110°F, or heat index ≥ 115°F |

A day that meets a group's threshold counts as one **disruption day** for that group.

Out of scope for the MVP: wildfire, earthquake (not weather).


## Weather API
- Weather API: need to explore options
- Requirements from API:
* Public
* very commonly used 
* Reliable
* Have all the data needed for the agent described in the 'Weather Data and questions'

# Weather risk and investment priority ranking and KPI
How should the ranking be done, what logic can be used, take these points into considerations:
1. Priority of location of a hub - if its central and has access to many other roads and hubs connected to it
2. Severeness of the optional weather hazards in the area
3. What operations the hub needs? (only roof, stronger walls) how much work and investments is it, how much time it takes
4. Will extra investment in hub resilience improve the chances of hub to still work under hazard conditions
5. What is the time period of hazards and conditions? long time periods should be considered with higher priority


## Assumptions taken in the process
- Hubs: 15 main US cities listed in `hubs.json`, measured at city-center coordinates (no exact hub sites)
- All hubs are same kind, no considerations in hub type and all kind of risks are taken into considerations 
- T9here is no data on company past closure and delay logs
- For now all periods and times of year will be counted as the same business expectations, no special consideration for business peaks 