# Architecture

The Weather Risk Intelligence Agent is a chat app. Analysts ask which of 15 US distribution hubs are most exposed to
weather disruption, and where resilience investment is most worth it. Answers come from 30 years of weather history
(1996–2025).

The main design decision is that **the LLM does not calculate the risk scores**. Fixed rules compute them offline, the
tools read them with plain Python, and the model chooses which tools to call and explains the results.

## System architecture

```text
ONLINE (runs for every question)

+-----------------------------+
|  Browser: React app         |
|  web/                       |
+-----------------------------+
      |              ^
      | question     | answer
      v              |
+-----------------------------+
|  API: FastAPI               |
|  agent/api.py               |
+-----------------------------+
      |              ^
      | messages     | answer + tool calls
      v              |
+-----------------------------+                         +-----------------------+
|  Agent loop                 | ----------------------> |  LLM                  |
|  agent/agent.py             | <---------------------- |  via OpenRouter       |
+-----------------------------+                         +-----------------------+
      |              ^
      | tool call    | result
      v              |
+-----------------------------+                         +-----------------------+
|  7 tools                    | ----------------------> |  Open-Meteo archive   |
|  agent/tools.py             | <---------------------- |  (1 live tool only)   |
+-----------------------------+                         +-----------------------+
               ^
               | reads
               |
+-----------------------------+
|  JSON database              |
|  data/*.json                |
+-----------------------------+
               ^
               | writes
               |
OFFLINE (run manually to rebuild the data)

+-----------------------------+
|  Build events and scores    |
|  scripts/build_database.py  |
+-----------------------------+
               ^
               | reads
               |
+-----------------------------+
|  Raw downloads              |
|  data/raw/                  |
+-----------------------------+
               ^
               | writes
               |
+-----------------------------+                         +-----------------------+
|  Fetch scripts              | <---------------------- |  Open-Meteo           |
|  scripts/fetch_*.py         |                         |  NOAA Storm Events    |
+-----------------------------+                         +-----------------------+
```

| Component | Responsibility |
|---|---|
| **Frontend** (`web/`) | React + TypeScript chat with ranking tables and voice input. Keeps the conversation history in the browser |
| **API** (`agent/api.py`) | FastAPI. Validates requests, runs the agent, and turns model errors into clear HTTP errors. Stateless |
| **Agent loop** (`agent/agent.py`) | Sends the conversation and tool definitions to the model, runs the tools it asks for, and repeats for up to 8 tool rounds |
| **Tools** (`agent/tools.py`) | Six tools filter, sort and sum the stored data. The seventh, `query_live_weather`, calls Open-Meteo for custom conditions or recent dates |
| **Data pipeline** (`scripts/`) | Fetches the raw data, builds the events and scores, and checks the result. Never runs during a request |

### How a question is answered

1. The browser sends the conversation to `POST /api/chat`. In development, Vite forwards `/api` to port 8000.
2. The API keeps the last 40 messages and passes them to the agent loop, which adds the system prompt.
3. The model asks for one or more tools. Their inputs are validated, and an invalid input goes back to the model as an
   error it can correct.
4. When the model has enough data, it returns JSON in a fixed schema: answer, key figures, caveats and follow-up
   questions. A reply that does not match the schema is repaired or wrapped as plain text.
5. The API adds the tool calls, ranking tables, model name and cost, and the browser displays and saves the answer.

The model is set in `.env`, so any OpenRouter model that supports tool calls can be used without code changes.

## Repository structure

```
agent/          Backend
  api.py          HTTP endpoints
  agent.py        agent loop, OpenRouter calls, answer schema
  tools.py        the 7 tools and their input validation
  prompt.py       system prompt: definitions, thresholds, limits
  config.py       settings from .env
data/           Built JSON database (data/raw/ holds the downloads, not committed)
scripts/        Offline pipeline: check sources, fetch, build, check the database
web/            Frontend (Vite, React, TypeScript, Tailwind, shadcn/ui)
  src/App.tsx     main screen
  src/components/ chat, ranking table, sidebar, "How it works" page
  src/lib/        API client, conversation storage, speech
tests/          Unit tests for the tools, agent, build rules and evals
evals/          25 questions run through the real agent, with automatic checks
plan_files/     Detailed design notes and decisions
docs/           This document
```

## Data storage choice

**The data is stored as static JSON files in `data/`, with no database server.**

| File | Contents | Size |
|---|---|---|
| `hubs.json` | Hub details, scores, criteria and written justification | 0.1 MB |
| `events.json` | 3,579 weather events with dates, severity, closure days and damage | 1.8 MB |
| `hazard_years.json` | Yearly counts per hub and hazard group | 0.2 MB |
| `weather_monthly.json` | Monthly weather statistics per hub | 0.9 MB |

`data/` also holds `agent_examples.json`, the example questions used in the system prompt.

Why JSON files fit this project:

- **Small:** about 3 MB in total. Each file is read on first use and then stays in memory, so queries are simple Python
  filters.
- **Read-only:** the app never writes to the data. Only the offline pipeline changes it, so there are no concurrent
  writes to manage.
- **Easy to run:** the built data is committed, so there is no database to install and nothing to fetch before the
  first run.
- **Reproducible:** data changes are versioned in Git with the code, and the same raw data always gives the same scores.

**Conversations** are stored in the browser's `localStorage` (up to 50), which keeps the backend stateless and avoids
user accounts. The downside is that they stay on one browser and cannot be shared.

**When to change this:** a database such as PostgreSQL would make sense if the data grew far beyond memory, were updated
continuously, or if conversations had to be shared between users or devices. Stored data is read only in
`agent/tools.py` and `agent/prompt.py`, so the API and frontend would need little change for a new data source.
