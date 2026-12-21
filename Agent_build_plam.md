# Weather Risk Intelligence Agent
Building agent for a logistics company operating regional distribution hubs across the US.
Severe weather shuts hubs down, delays shipments and costs money. Each year they choose a handful of
hubs to invest in resilience upgrades.
Building AI agents to analysts decide which hubs are most exposed to weather disruption and should be prioritized for investment.

## What are the agent goals?
- help analysts decide which hubs are most exposed to weather disruption and should be prioritized for investment.
- Be able to answer specific questions related to that weather data through chat and live questions such as:
1. Which hubs in the Midwest are most exposed to winter disruption?
2. Compare Miami and Houston in terms of hurricane and flood exposure.
3. What percentage of days in Denver last year had snowfall?
4. Why is the Dallas hub's weather disruption risk high?
- Update and alert by webhook trigger on a hub's risk score change

## What should the agent know and be able to do?
- Have a list of hubs or US cities
- Know which cities are exposed to winter disruption
- Know how much each city is exposed and rank it according to a **specific criteria that should be found**
- know statistics and have data on previous years weather
- Explain its reasoning clearly and justify its disruption exposure ranking
- Support conversational follow-up questions

## Tools the agent should use 
7 tools. Tools 1–6 read the 4 JSON files (about 4 MB, loaded into memory once at server start) and filter / sort / sum them in plain Python: deterministic, no LLM. Tool 7 is the only live API call.
Every tool returns JSON with `data_through`, so the agent knows how old the data is.

Design rules (how the tools cover more questions without adding tools):
1. Wide parameters instead of more tools: one hub → `hub_ids` / `region` / all hubs, one fixed sort → a `sort_by` / `by` list, plus `order` and filters
2. Code does the math, not the LLM: shares, trends, risk after a fix, region averages and comparisons to normal are calculated by the ingest script or the tool code. The LLM only reads numbers
3. Every list comes with a `summary` block (counts and totals), so "how many" questions don't depend on `top_n`
4. Fixed rules go in the system prompt, not in a tool (see "Agent system prompt" below)
5. Strict parameters: enums in the JSON schema for group keys, region names, `by` / `sort_by` / `level`. Dates are checked to be between 1996 and `data_through`; outside that range the tool returns an error telling the agent to use `query_live_weather`. An unknown hub returns an error with the list of hubs

Shared enums:
- `group`: `winter`, `tropical_cyclone`, `flood`, `severe_storms`, `extreme_heat`
- `region`: `Midwest`, `Northeast`, `South`, `West`

### 1. find_hubs
- Inputs: `name?`, `region?`
- Returns: matching hubs: id, city, state, region, importance, interstates
- Source: `hubs.json`, match by city name or `region`
- Use: turn "Dallas" or "the Midwest" into hub ids; tell the user when a city is not one of the 15 hubs

### 2. rank_hubs
- Inputs: `by` (`eai`, `ips`, `annual_probability`, `severe_return_period_years`, `trend_ratio`, `share_of_total`, `eai_after_fix`), `group?` (a group, or `all` = totals), `region?`, `level?` (`hub` / `region`), `order?` (`desc` / `asc`), `low_confidence?` (true / false), `top_n?` (default 15)
- Returns: hubs (or regions) sorted by the chosen score, with the score, the hub's EAI, and the `low_confidence` flag
- Source: `hubs.json`: filter by `region` and `low_confidence`, sort by `scores.by_group[group][by]` (or `eai_total` / `ips_max` when `group` = `all`)
- Fix without a new tool:
  * `by` takes any stored score, not only EAI / IPS → "Which hubs are most likely to get a hurricane in a year?" (`annual_probability`), "Where is risk rising fastest?" (`trend_ratio`)
  * `order` = `asc` → "Which hubs are least exposed to floods?"
  * `level` = `region` → "Which region is most exposed?": code averages the hubs of each region (average, not sum, because regions have different numbers of hubs) and returns the hub count with it
  * `low_confidence` filter → "Which scores can't be trusted?"
  * `annual_probability`, `severe_return_period_years`, `trend_ratio`, `share_of_total`, `eai_after_fix` need a `group` (error if `all`)

### 3. get_hub_risk
- Inputs: `hub_ids[]`, `groups?[]`
- Returns: per hub: totals, and per group all stored scores (EAI, IPS, probability, return periods, trend, share of total, EAI after fix, fix, cost tier, time tier, low confidence), plus the justification text and top event ids
- Source: `hubs.json` hub records, cut to the requested groups
- Fix without a new tool:
  * Takes several hubs → comparisons ("Compare Miami and Houston")
  * New stored fields `share_of_total` → "What share of Dallas's risk comes from severe storms?"
  * New stored fields `fix`, `cost_tier`, `time_tier` → "What fix is recommended for Houston and what does it cost?"
  * New stored field `eai_after_fix` → "How much would a fix reduce Miami's flood risk?"

### 4. get_hazard_history
- Inputs: `hub_ids?[]` or `region?` (none = all hubs), `group?`, `from_year?`, `to_year?`
- Returns: per hub, per group, per year: events, disruption days, Severe events, closure days, plus a `summary`: totals per hub, worst year, most common group per hub
- Source: `hazard_years.json`, picks the requested years and sums them
- Fix without a new tool:
  * Hub is optional (`hub_ids` / `region` / all) → "Which hub had the most floods in 2017?", "What was the worst year across all hubs?"

### 5. get_events
- Inputs: `hub_ids?[]` or `region?` (none = all hubs), `group?`, `type?` (e.g. `tornado`, `hail`, `ice`, `flash`, `river`, `coastal`), `from_date?`, `to_date?`, `severity?`, `sort_by?` (`closure_days`, `damage_usd`, `duration_days`, `start`), `top_n?` (default 10)
- Returns: `top_n` event records (dates, type, trigger, severity, closure days, damage, description) and a `summary` of all matching events: total count, counts by type, by month, by severity, by hub, total damage
- Source: `events.json`, filter and sort
- Fix without a new tool:
  * Hub is optional → "What were the 5 worst events across all hubs?", "Which hubs did Harvey hit?" (dates in Aug 2017, all hubs)
  * `sort_by` → worst by damage, longest, most recent
  * `type` filter + `summary.by_type` → "How many tornadoes hit near Dallas?", "Ice storms in Memphis?"
  * `summary.by_month` → "In which months do floods hit Houston?"
  * Also used to read the events in `top_event_ids` from `get_hub_risk`

### 6. get_weather_stats
- Inputs: `hub_ids?[]` or `region?`, `from_month?`, `to_month?` (`YYYY-MM`)
- Returns: per hub, for the period: days, % snow days, % precipitation days, hot days (≥ 90°F), freezing days (≤ 32°F), total snowfall and precipitation, average max / min temperature. Next to each value: the 30-year normal for the same calendar months and the difference. With no dates: the 30-year normals for each calendar month and for the whole year (usual conditions summary)
- Source: `weather_monthly.json`, sums the requested months (e.g. snow days ÷ days) and averages the same calendar months over 1996–2025
- Fix without a new tool:
  * Takes several hubs / a region → "Which hub gets the most snow days?", "Denver vs Chicago snow last winter"
  * Returns the normal and the difference → "Was 2025 snowier than usual in Denver?" in one call, no LLM math
  * Replaces the separate usual-conditions tool (no dates = normals)

### 7. query_live_weather
- Inputs: `hub_id`, `from_date`, `to_date`, `variable` (`temperature_2m_max`, `temperature_2m_min`, `apparent_temperature_max`, `precipitation_sum`, `snowfall_sum`, `wind_gusts_10m_max`), `operator` (`>=`, `<=`, `>`, `<`), `value`
- Returns: number and % of days meeting the condition, and the max / min value in the period
- Source: live HTTP GET to the Open-Meteo archive API at the hub's lat / lon (US units)
- Use only for thresholds not stored in `weather_monthly.json` (e.g. "days above 100°F") or dates after `data_through`. `to_date` must be at least 5 days before today (Open-Meteo delay)

### Not agent tools (run as code)
- Updating the scores = the offline ingest script. It downloads ~400 MB of Storm Events files and processes 30 years of data: too heavy for a request on Vercel, so it runs locally or on a schedule (e.g. a monthly GitHub Action) and saves the new JSON files
- The risk-change alert is part of the ingest script: it compares new scores to the previous ones and calls the webhook when a change is above a set amount

### Agent system prompt
Fixed content, the same for every question, so it goes in the prompt and not in a tool:
- Hazard groups and their disruption thresholds (Hazards list)
- Severity tiers and recovery days, avoidable shares, the fixes table with cost and time tiers (KPI section)
- What EAI and IPS mean, in one line each
- Data limits and assumptions, and what is out of scope: forecasts, places that are not one of the 15 hubs, the money a closure costs the business
- Question → answer examples: `agent_examples.json` (which tools to call and how to answer)

## Data the agent has in database
Static JSON files written by the offline ingest script. Full schemas in Weather_data_plan.md, section Database.
Every file has `last_update` (script run date) and `data_through` (last date covered by the data).
- `hubs.json`: the hubs, plus for each hub:
  * scores: risk factor (EAI) and investment priority factor (IPS), per hazard group and total
  * justification: top risk group, top event ids, risk text and investment text, created by code from the numbers
- `hazard_years.json`: hub → hazard group → year: events, disruption days, Severe events, closure days.
Totals over all hazard groups are summed when read, not stored. The most common hazard group of a hub is answered from here
- `events.json`: disruption events matched to each hub, with a description cut to 300 characters.
Storm Events has no query API, so questions on a specific event are answered from this file
- `weather_monthly.json`: per hub, per month: snow days, precipitation days, hot / freezing days, totals and averages.
Raw daily weather (~165,000 rows) is not stored. Other thresholds or dates after `data_through` use a live Open-Meteo call


## Tech Stack
- Deployment: Vercel
- Python agent: langgraph / langchain / ...
- Chatbot framework: FastApi
- Database: SQLite / JSON Static files

## Project Requirements
- Include some deterministic scoring or ranking logic (not only LLM output)
- Include a chat interface to talk with the agent with voice
- A scheduled or webhook-triggered alert when a hub's risk score changes
- Expose the agent through an API that the chat interface uses
- Enforce a structured output format (JSON schema) between the LLM and code
- Include a small evaluation set and a way to run it
- Clearly communicate assumptions, uncertainty and scoping

## Mission moving on
- Find what kinds of weather data needed, complete 'Weather Data and questions', 'Weather risk and investment priority'
- Find weather API
- Select tech stacks for each point
- Plan architecture: 
1. DataBase
2. Agent toools