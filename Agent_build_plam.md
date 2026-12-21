# What is the agents goal?
- help analysts decide which hubs are most exposed to weather disruption and should be prioritized for investment.
- Be able to answer specific questions related to that weather data through chat and live questions such as:
1. Which hubs in the Midwest are most exposed to winter disruption?
2. Compare Miami and Houston in terms of hurricane and flood exposure.
3. What percentage of days in Denver last year had snowfall?
4. Why is the Dallas hub's weather disruption risk high?
- Update and alert by webhook trigger on a hub's risk score change

# What should the agent know and be able to do?
- Have a list of hubs or US cities
- Know which cities are exposed to winter disruption
- Know how much each city is exposed and rank it according to a **specific criteria that should be found**
- know statistics and have data on previous years weather
- Explain its reasoning clearly justify its disruption exposure ranking
- Support conversational follow-up questions

# Tools the agent should use 
- Get a city and its rank of risk (from database or if not updated recently from API)
- get a general summary of city and usual weather conditions (should be easily fetched from database)
- get a ranking of top X cities with risk ranking (from database with verification on dates)
- Update city ranking of risk (maybe can be implemented solely with python code)
- get a statistic on city weather history based on requested time frame


# Data the agent has in database
- A list of US main cities and their weather exposure rank
with last_update date of rank, to know if it needs to be updated
* Consider update it daily or hourly
- Think of a way to keep in history of US cities of history of weather or general summary and explanation about
usual weather and what is common in the city weather (usually warm, usually windy, etc...)


# Requirements
- Include some deterministic scoring or ranking logic (not only LLM output)
- Include a chat interface to talk with the agent with voice
- A scheduled or webhook-triggered alert when a hub's risk score changes
- Expose the agent through an API that the chat interface uses
- Enforce a structured output format (JSON schema) between the LLM and code
- Include a small evaluation set and a way to run it
- Clearly communicate assumptions, uncertainty and scoping