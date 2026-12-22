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
- Returns: hubs (or regions) sorted by the chosen score, with the score, the hub's EAI, and the `low_confidence` flag. For `eai` / `ips` also the `criterion` (name: risk factor / investment profitability, unit, formula)
- Source: `hubs.json`: filter by `region` and `low_confidence`, sort by `scores.by_group[group][by]` (or `eai_total` / `ips_max` when `group` = `all`)
- Fix without a new tool:
  * `by` takes any stored score, not only EAI / IPS → "Which hubs are most likely to get a hurricane in a year?" (`annual_probability`), "Where is risk rising fastest?" (`trend_ratio`)
  * `order` = `asc` → "Which hubs are least exposed to floods?"
  * `level` = `region` → "Which region is most exposed?": code averages the hubs of each region (average, not sum, because regions have different numbers of hubs) and returns the hub count with it
  * `low_confidence` filter → "Which scores can't be trusted?"
  * `annual_probability`, `severe_return_period_years`, `trend_ratio`, `share_of_total`, `eai_after_fix` need a `group` (error if `all`)

### 3. get_hub_risk
- Inputs: `hub_ids[]`, `groups?[]`
- Returns: per hub: the two criteria (risk factor, investment profitability: value, driving group, calculation with the hub's numbers) and their definitions, totals, and per group all stored scores (EAI, IPS, probability, return periods, trend, share of total, EAI after fix, fix, cost tier, time tier, low confidence), plus the justification text and top event ids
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
- Updating the scores = the offline ingest scripts (~342 MB of Storm Events files, 30 years of data), run locally. No scheduled data updates: the project is used once, this week (decided 2026-12-21), so the stored data stays at 1996–2025
- The risk-change webhook alert: compares new scores to the previous ones and calls the webhook when a change is above a set amount. To be designed later

### Agent system prompt
Fixed content, the same for every question, so it goes in the prompt and not in a tool:
- Hazard groups and their disruption thresholds (Hazards list)
- Severity tiers and recovery days, avoidable shares, the fixes table with cost and time tiers (KPI section)
- What EAI and IPS mean, in one line each
- Data limits and assumptions, and what is out of scope: forecasts, places that are not one of the 15 hubs, the money a closure costs the business
- Question → answer examples: `data/agent_examples.json` (which tools to call and how to answer)

## Data the agent has in database
Static JSON files in `data/`, written by the offline ingest scripts. Full schemas in Weather_data_plan.md, section Database.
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
- Deployment: Vercel, one project: the frontend as static files on the CDN, FastAPI as a Python function at `/api`, the JSON files bundled with the function. `OPENROUTER_API_KEY` and `OPENROUTER_AGENT_MODEL` set in the Vercel project's environment variables
- Python agent: **OpenRouter** (OpenAI-compatible Chat Completions API, called with `httpx`), a manual tool loop in `agent/agent.py`. Any OpenRouter model with tool support can be used
  * Settings in `.env` (not committed): `OPENROUTER_API_KEY`, `OPENROUTER_AGENT_MODEL` (currently `google/gemini-3.8-flash`), `AGENT_REASONING_EFFORT` (currently `low`, chosen from the eval run below), optional `AGENT_MAX_TOKENS`, `OPENROUTER_BASE_URL`. Loaded by `agent/config.py`; real environment variables win
  * The loop records every tool call for the API response and the evals
  * Prompt caching: the static system prompt has a cache breakpoint (used by providers that support it); today's date is a separate block
  * No graph framework (LangGraph / LangChain): one agent, one loop, 7 tools, no branches or multi-step state
  * Tools are plain Python functions with JSON schemas (enums for hubs, groups, regions, sort fields); every input is validated again in `agent/tools.py` and errors go back to the model
  * Final answer in a fixed JSON schema (`response_format` json_schema, strict), which covers the "structured output format" requirement. If a model returns plain text, it is wrapped into the same schema
- Backend: FastAPI. `POST /api/chat` runs the agent; the 4 JSON files are loaded into memory at start
- Frontend: **Vite + React + TypeScript + Tailwind + shadcn/ui** (premium look), calls the API with `fetch`. `react-markdown` for answers with tables
- Voice: the browser's Web Speech API, `SpeechRecognition` (speech to text) and `speechSynthesis` (reads the answer aloud). No backend change. Works in Chrome, Edge and Safari, not Firefox
- Database: static JSON files (see "Data the agent has in database")
- Chat history: kept in the browser (`localStorage`), the backend stays stateless
  * Per conversation: `{id, title, created_at, updated_at, messages: [{role, content}]}`, title = the first question
  * Sidebar lists conversations, newest first; "New chat" creates a new `id` with empty `messages`
  * Each turn: `POST /api/chat {conversation_id, messages}` with the last ~20 turns; the frontend appends the answer and saves
  * Follow-ups ("and Chicago?") work from the text of earlier turns; the agent calls the tools again
  * Later, if chats must be shared or used on several devices: Postgres or Redis from the Vercel marketplace, tables `conversations` / `messages`, endpoints `GET/POST /api/conversations`, `GET /api/conversations/{id}`, and sign-in
- No scheduled ingest (one-time use this week). Webhook alert: to be designed later

## Folder layout
- `plan_files/`: the plan markdown files
- `data/`: `hubs.json`, `agent_examples.json` and the database files the agent reads
- `data/raw/`: raw fetched data, a local cache for the ingest scripts (not committed, see `.gitignore`)
- `scripts/`: one script per file
- `agent/`: the agent: `tools.py` (7 tools), `prompt.py` (system prompt), `agent.py` (loop with the LLM on OpenRouter), `config.py` (.env settings), `api.py` (FastAPI). Run locally: `uvicorn agent.api:app --reload`. Dependencies in `requirements.txt`

## Scripts
| Script | What it does |
|---|---|
| `scripts/check_sources.py` | Checks that every planned field can be fetched from both sources (written and run, results in Weather_data_plan.md) |
| `scripts/fetch_weather.py` | **Done.** One Open-Meteo request per hub for 1996–2025, waits between hubs and retries on HTTP 429 (rate limit), skips hubs already fetched. Saves `data/raw/weather_daily/<hub_id>.json` (local cache, not committed) |
| `scripts/fetch_storm_events.py` | **Done.** Streams the 30 yearly Storm Events files (newest version of each, ~342 MB, not saved), keeps only the planned event types in the hubs' counties and zones, plus tornadoes whose path passes within 10 mi. Dates from `BEGIN_YEARMONTH` + `BEGIN_DAY`. Saves `data/raw/storm_events/<year>.json` (local cache, not committed) |
| `scripts/build_database.py` | **Done.** Step 0 events, severity tiers, EAI / IPS and all stored fields, justification text. Writes `hubs.json` scores, `hazard_years.json`, `events.json`, `weather_monthly.json` with `last_update` and `data_through` |
| `scripts/check_database.py` | **Done.** Checks the built files: recomputes every stored number from its inputs, checks every threshold day and Storm Events record is inside an event, and compares 44 known storms (results in Weather_data_plan.md) |
| `scripts/check_alerts.py` | Later: compares the new scores to the previous ones and calls the webhook when a change is above a set amount |
| `agent/api.py` | **Done.** FastAPI app: `POST /api/chat`, `GET /api/health`, `GET /api/hubs`, `GET /api/criteria` (the two criteria and their formulas) |
| `agent/tools.py` | **Done.** The 7 tools |
| `agent/prompt.py` | **Done.** The system prompt: fixed rules, thresholds, KPI tables, assumptions, out of scope, examples from `data/agent_examples.json` |
| `agent/agent.py` | **Done.** The agent loop: LLM on OpenRouter + tools, final answer in a JSON schema |
| `evals/run_evals.py` | **Done.** Runs the 25 questions in `evals/cases.json` (from `data/agent_examples.json`) through the real agent. Checks per question: expected tools and arguments called, every number in the answer found in a tool result, JSON answer format, out-of-scope questions declined and in-scope ones not declined (refusal words are searched only in the first 250 characters). 4 cases are follow-up conversations: `previous` holds the earlier questions, which are really asked first, and the checks apply to the last answer. Prints a pass/fail table with time and cost; `--model` / `--effort` to compare. Results in `evals/results/` (not committed) |
| `tests/` | **Done.** pytest (`python -m pytest`): build rules (thresholds, Storm Events filters, gap merging, severity, recovery, EAI, IPS), the 7 tools on the real data, tool schemas = function arguments, agent loop and API edge cases with a fake OpenRouter (plain-text / fenced / invalid answers, bad tool arguments, tool-round limit, 401 / 402 / 429 / network errors, history trimming). Live tests (Open-Meteo, bad OpenRouter key) run with `RUN_LIVE=1` |

### Eval results (2026-12-21)
| Model, effort | Passed | Median time per answer | Cost per question |
|---|---|---|---|
| `google/gemini-3.8-flash`, default | 25 / 25 | 16.7 s | $0.013 |
| `google/gemini-3.8-flash`, **low (chosen)** | 25 / 25 | 9.5 s | $0.007 |
| `anthropic/claude-haiku-5.5`, default | 24 / 25 | 6.2 s | $0.002 |

- The first run failed 3 questions on the number check: the model calculated numbers itself (a reduction, monthly shares, seasonal averages).
- Fixed by adding these to the tools (`closure_days_avoided_per_year`, `by_month_share_pct`, `normal_by_season`, `pct_days_max_ge_90f` / `pct_days_min_le_32f`) and by a stricter prompt rule.
- Haiku's one failure was a made-up cut-off value ("above 0.05").
- 2026-12-22: cases 9, 11, 17 and 19 became follow-up conversations and the in-scope refusal check was added. The table above is from before this change. After it, only these 4 were run (gemini-3.8-flash, low): 4 / 4, $0.05 in total. The new refusal check also judged all 108 saved answers correctly.

## Project Requirements
- Include some deterministic scoring or ranking logic (not only LLM output)
- Include a chat interface to talk with the agent with voice
- A scheduled or webhook-triggered alert when a hub's risk score changes
- Expose the agent through an API that the chat interface uses
- Enforce a structured output format (JSON schema) between the LLM and code
- Include a small evaluation set and a way to run it
- Clearly communicate assumptions, uncertainty and scoping