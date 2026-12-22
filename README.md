# Weather Risk Intelligence Agent

A chat agent for a logistics company with distribution hubs across the US. Analysts ask in plain language (by text or
voice) which hubs are most exposed to weather disruption and where resilience investment is most worth it. The agent
answers from 30 years of weather history (1996–2025) with deterministic scores, the numbers behind them, and the
assumptions that matter.

Example questions:
- Which hubs in the Midwest are most exposed to winter disruption?
- Compare Miami and Houston in terms of hurricane and flood exposure.
- What percentage of days in Denver last year had snowfall?
- Why is the Dallas hub's weather disruption risk high?

## How to run

You need **Python 3.10+** and **Node.js 20+** (tested with Python 3.14 and Node 24), and an
[OpenRouter](https://openrouter.ai) API key. The built database is in the repository, so nothing has to be fetched
before the first run.

**1. Backend (API + agent)**, from the project root:

```
pip install -r requirements.txt
```

Create a file named `.env` in the project root (it is git-ignored):

```
OPENROUTER_API_KEY=<I Put the openrouter key in the added docs file to submission>
OPENROUTER_AGENT_MODEL=google/gemini-3.8-flash
AGENT_REASONING_EFFORT=low
```

`OPENROUTER_AGENT_MODEL` can be any OpenRouter model that supports tool calls. `AGENT_REASONING_EFFORT` (low / medium
/ high) and `AGENT_MAX_TOKENS` (default 16000) are optional. Then start the API:

```
python -m uvicorn agent.api:app --port 8000
```

**2. Frontend**, in a second terminal:

```
cd web
npm install
npm run dev
```

Open http://localhost:5173. The dev server forwards `/api` to the API on port 8000 (set `API_URL` to use another
address).

**Tests and evals**

```
pip install -r requirements-dev.txt
python -m pytest
python evals/run_evals.py
```

`pytest` runs the unit tests on the real data files (no network; set `RUN_LIVE=1` to also run the 2 live tests).
`run_evals.py` sends 25 questions through the real agent, 4 of them as follow-ups in a longer conversation ("And for
Miami?"). It checks the tools the agent called, that every number in the answer comes from a tool result, the answer
format, and that out-of-scope questions are declined while regular ones are not. It calls the model, so it costs a
little (about $0.01 a question with the default model, slightly more for a follow-up conversation). Options: `--only 1,4,22`, `--model`, `--effort`, `--workers`. Results go to
`evals/results/`.

## The data

### Sources and how they are fetched

| Source | What | How it is fetched |
|---|---|---|
| [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api) (ERA5 reanalysis) | Daily weather at each hub's city-center point: max / min temperature, max heat index, precipitation, snowfall, max wind gust (°F, inches, mph) | `scripts/fetch_weather.py`: one request per hub for 1996-01-01 to 2025-12-31, with pauses and retries for the rate limit. No API key needed |
| [NOAA Storm Events Database](https://www.ncdc.noaa.gov/stormevents/) (NCEI) | Official records of hurricanes, tropical storms, floods, flash and coastal floods, tornadoes, hail, thunderstorm wind, ice storms, blizzards, winter storms and extreme cold, with dates, strength and damage | `scripts/fetch_storm_events.py`: there is no query API, so the script streams the yearly bulk CSV files, unzips them in memory and keeps only the records that match a hub. Tornado, hail, wind and flood records count within 10 miles of the hub; winter, tropical and coastal records count in the hub's NWS forecast zone |

The data was fetched once and runs through **2025-12-31**; it is not updated live. The only live call is the agent's
`query_live_weather` tool, which asks the Open-Meteo archive for recent days.

### How the data is stored

Plain JSON files in `data/`, read by the agent tools (no database server):

| File | Contents |
|---|---|
| `hubs.json` | The 15 hubs (location, region, NWS zone, Interstates, importance) with their scores, the two criteria and a written justification |
| `events.json` | ~3,600 weather events per hub and hazard group: dates, severity, closure days, trigger, damage, NOAA description |
| `hazard_years.json` | Counts per hub, hazard group and year: events, disruption days, severe events, closure days |
| `weather_monthly.json` | Monthly weather per hub: snow days, rain days, hot and freezing days, totals and averages |
| `agent_examples.json` | Example questions and how to answer them, used in the agent's prompt |

The raw downloads go to `data/raw/` (git-ignored, ~19 MB). To rebuild everything from the sources:

```
python scripts/check_sources.py        # optional: checks that both sources still return every field
python scripts/fetch_weather.py
python scripts/fetch_storm_events.py
python scripts/build_database.py
python scripts/check_database.py       # recomputes every total and checks 44 known storms
```

### The scores

`scripts/build_database.py` turns the raw data into scores with fixed rules (the same data always gives the same
scores):

1. A day is a **disruption day** for a hazard group (winter, tropical cyclone, flood, severe storms, extreme heat) when
   the weather passes a threshold (e.g. 6" of snow, 3" of rain, 58 mph gusts, 115°F) or a matching NOAA record exists.
2. Disruption days are grouped into **events**, rated moderate or severe, and given recovery days:
   closure days = event days + recovery days.
3. Every hub gets two separate criteria:
   - **Risk factor** (EAI) = closure days in 1996–2025 ÷ 30 years: how many days a year weather is expected to close
     the hub.
   - **Investment profitability** (IPS) = the highest, over the hazard groups, of
     risk factor × avoidable share × hub importance ÷ (cost tier × time tier): where a fix avoids the most closures for
     its cost and time. A relative score, not a dollar amount.

Thresholds, recovery days, avoidable shares, cost and time tiers and hub importance are starting assumptions, not
company data. The app's "How it works" page explains the rules in full.

## The agent

`agent/agent.py` runs a tool-use loop against the OpenRouter Chat Completions API: the model reads the question and
the conversation, calls tools (several in parallel when possible, up to 8 rounds), and returns a structured JSON answer
(markdown answer, key figures, caveats, follow-up questions). The system prompt (`agent/prompt.py`) holds the
definitions, thresholds and limits, and requires every number in an answer to come from a tool result.

| Tool | What it does |
|---|---|
| `find_hubs` | Finds hubs by city, state or region |
| `rank_hubs` | Ranks hubs or regions by a stored score (risk factor, investment profitability, probability, trend, …) |
| `get_hub_risk` | All scores of one or more hubs, both criteria with their calculations, the recommended fix and the justification |
| `get_hazard_history` | Counts per year per hub and hazard group, with totals and the worst year |
| `get_events` | Lists and filters weather events (by hub, hazard, type, dates), with a summary |
| `get_weather_stats` | Weather statistics for a period or normal monthly / seasonal values (e.g. % of days with snow) |
| `query_live_weather` | Live call to Open-Meteo: counts days matching a condition in a date range (e.g. days above 100°F in 2024) |

### API

`agent/api.py` (FastAPI). The backend is stateless: the browser keeps the conversation and sends it with each turn.

| Endpoint | Purpose |
|---|---|
| `POST /api/chat` | `{conversation_id?, messages: [{role, content}]}` → the agent's answer, the tool calls, ranking tables, model and cost |
| `GET /api/health` | Hub count and data dates |
| `GET /api/hubs` | Hub scores and the two criteria |
| `GET /api/criteria` | Definitions and formulas of the two criteria |

### Frontend

`web/` (Vite, React, TypeScript, Tailwind, shadcn/ui): a chat with markdown answers, key-figure cards, caveats,
follow-up buttons, ranking tables and the tool calls behind each answer. Voice input and read-aloud use the browser's
speech features (Chrome, Edge, Safari). Conversations are saved in the browser.

## Project layout

```
agent/        API, agent loop, tools, prompt, settings
data/         the built JSON database (raw downloads in data/raw/, not committed)
scripts/      fetch, build and check the data
tests/        unit tests
evals/        eval questions and runner
web/          frontend
plan_files/   design notes and decisions
```
