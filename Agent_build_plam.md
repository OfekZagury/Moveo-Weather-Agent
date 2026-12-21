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
- Get a city and its rank of risk (from database or if not updated recently from API)
- Get a city and an explanation and reasoning behind the cities risk rank
- get a general summary of city and usual weather conditions (should be easily fetched from database)
- get a ranking of top X cities with risk ranking (from database with verification on dates)
- Update city ranking of risk (maybe can be implemented solely with python code)
- get a statistic on city weather history based on requested time frame

## Data the agent has in database
- A list of US main cities and their weather exposure rank with last_update date of rank, to know if it needs to be updated
also should be saved for each city:
justification for the last version of risk rank,
general description of city weather conditions
- Maybe a City object, or just database collection with city as index and structure of:
City: str, risk: float, risk_justification: str, usual_conditions_summary: str, last_update: DateTime
* Consider updating risk rank (and justification) daily or hourly

## Tech Stack
- Deployment: Vercel / azure
- Python agent: langgraph / langchain / ...
- Chatbot framework: Flask / FastApi
- Database: Neon Postgres / MongoDB / JSON Static files
- Caching: Redis
- Queue: RabbitMQ

# Weather Data and questions
- What are the different weather conditions, and which of them require caring and should trigger investments
- Seasons and impact on cities and seasoning cycles
- Different kinds of risks: extreme warm, raining, snowing, hazards as tornadoes and hurricanes, what actually affects distribution
- what conditions cannot be avoided and are not solvable no matter how much will be spent on them? 
for example, a snow closes all roads around hub, will it matter how we invest in it?

# Weather risk and investment priority ranking and KPI
How should the ranking be done, what logic can be used, take these points into considerations:
1. Priority of location of a hub - if its central and has access to many other roads and hubs connected to it
2. Severeness of the optional weather hazards in the area
3. What operations the hub needs? (only roof, stronger walls) how much work and investments is it, how much time it takes
4. Will extra investment in hub resilience improve the chances of hub to still work under hazard conditions
5. What is the time period of hazards and conditions? long time periods should be considered with higher priority

## API
- Weather API: need to explore options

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
2. Caching
3. Agent toools
4. services and networking between them