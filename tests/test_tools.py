"""The 7 agent tools, on the real database files in data/ (deterministic)."""
import inspect
import json
from datetime import date, timedelta
from unittest import mock

import pytest

from agent import tools
from agent.tools import run_tool


def ok(tool, **kwargs):
    result, is_error = run_tool(tool, kwargs)
    assert not is_error, result
    return result


def err(tool, **kwargs):
    result, is_error = run_tool(tool, kwargs)
    assert is_error, result
    return result["error"]


# ------------------------------------------------------------------ schemas

def test_tool_schemas_match_functions():
    defs = {d["name"]: d for d in tools.tool_definitions()}
    assert set(defs) == set(tools.TOOL_FUNCTIONS)
    for name, d in defs.items():
        schema = d["input_schema"]
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) <= set(schema["properties"])
        params = inspect.signature(tools.TOOL_FUNCTIONS[name]).parameters
        assert set(schema["properties"]) == set(params), name
        required_params = {p for p, v in params.items() if v.default is inspect.Parameter.empty}
        assert required_params <= set(schema["required"]), name


def test_run_tool_errors():
    assert run_tool("no_such_tool", {})[1] is True
    assert "Invalid arguments" in err("rank_hubs", nonsense=1)
    assert "Invalid arguments" in err("rank_hubs")                   # missing 'by'


def test_run_tool_catches_unexpected_exceptions():
    with mock.patch.dict(tools.TOOL_FUNCTIONS, {"find_hubs": mock.Mock(side_effect=KeyError("x"))}):
        result, is_error = run_tool("find_hubs", {})
    assert is_error and "failed" in result["error"]


# ------------------------------------------------------------------ 1. find_hubs

def test_find_hubs():
    assert len(ok("find_hubs")["hubs"]) == 15
    assert {h["hub_id"] for h in ok("find_hubs", name="TX")["hubs"]} == {"dallas", "houston"}
    assert [h["hub_id"] for h in ok("find_hubs", name="kansas city")["hubs"]] == ["kansas_city"]
    assert len(ok("find_hubs", region="West")["hubs"]) == 3


def test_find_hubs_unknown_city():
    out = ok("find_hubs", name="Seattle")
    assert out["hubs"] == [] and "Seattle" in out["note"]
    assert "Unknown region" in err("find_hubs", region="Pacific")


# ------------------------------------------------------------------ 2. rank_hubs

def test_rank_hubs_sorted_and_filtered():
    out = ok("rank_hubs", by="eai", group="winter", region="Midwest")
    values = [r["value"] for r in out["ranking"]]
    assert values == sorted(values, reverse=True) and len(values) == 6
    assert all(r["region"] == "Midwest" for r in out["ranking"])
    assert [r["rank"] for r in out["ranking"]] == list(range(1, 7))
    asc = ok("rank_hubs", by="eai", group="flood", order="asc", top_n=3)["ranking"]
    assert len(asc) == 3 and asc[0]["value"] <= asc[-1]["value"]


def test_rank_hubs_totals_match_hub_scores():
    out = ok("rank_hubs", by="eai")
    hubs = tools.hubs_by_id()
    assert all(r["value"] == hubs[r["hub_id"]]["scores"]["eai_total"] for r in out["ranking"])


def test_rank_hubs_region_level_is_average():
    out = ok("rank_hubs", by="eai", level="region")
    hubs = tools.hubs_by_id()
    for row in out["ranking"]:
        values = [hubs[h]["scores"]["eai_total"] for h in row["hubs"]]
        assert row["value"] == pytest.approx(sum(values) / len(values), abs=0.01)


def test_rank_hubs_invalid():
    assert "needs a hazard group" in err("rank_hubs", by="annual_probability")
    assert "Unknown 'by'" in err("rank_hubs", by="damage")
    assert "Unknown hazard group" in err("rank_hubs", by="eai", group="drought")


def test_rank_hubs_names_the_criterion():
    risk = ok("rank_hubs", by="eai")["criterion"]
    invest = ok("rank_hubs", by="ips")["criterion"]
    assert risk["name"] == "Risk factor" and "/ 30 years" in risk["formula"]
    assert invest["name"] == "Investment profitability" and "cost tier x time tier" in invest["formula"]
    assert ok("rank_hubs", by="eai", group="flood")["criterion"]["name"] == "Risk factor (flood only)"
    assert "criterion" not in ok("rank_hubs", by="trend_ratio", group="flood")


# ------------------------------------------------------------------ 3. get_hub_risk

def test_get_hub_risk():
    out = ok("get_hub_risk", hub_ids=["miami", "houston"], groups=["flood", "tropical_cyclone"])
    assert [h["hub_id"] for h in out["hubs"]] == ["miami", "houston"]
    assert set(out["hubs"][0]["by_group"]) == {"flood", "tropical_cyclone"}


def test_unknown_hub():
    assert "Unknown hub ids" in err("get_hub_risk", hub_ids=["seattle"])
    assert "Unknown hub ids" in err("get_events", hub_ids=["seattle"])


# ------------------------------------------------------------------ 4. get_hazard_history

def test_hazard_history_totals():
    out = ok("get_hazard_history", hub_ids=["houston"], group="flood", from_year=2015, to_year=2017)
    hub = out["hubs"]["houston"]
    rows = hub["by_group"]["flood"]["years_with_events"]
    assert hub["totals"]["closure_days"] == sum(r["closure_days"] for r in rows.values())
    assert all(2015 <= int(y) <= 2017 for y in rows)


def test_hazard_history_all_hubs_summary():
    out = ok("get_hazard_history", group="flood", from_year=2017, to_year=2017)
    ranking = out["summary"]["hubs_by_closure_days"]
    assert len(ranking) == 15
    assert [r["closure_days"] for r in ranking] == sorted((r["closure_days"] for r in ranking), reverse=True)


def test_hazard_history_dates_after_data():
    assert "Years must be between" in err("get_hazard_history", from_year=2026, to_year=2026)


# ------------------------------------------------------------------ 5. get_events

def test_get_events_filters_and_summary():
    out = ok("get_events", hub_ids=["dallas"], type="tornado", top_n=100)
    assert out["summary"]["total_count"] == len(out["records"]) > 0
    assert all(r["hub_id"] == "dallas" and r["type"] == "tornado" for r in out["records"])
    closure = [r["closure_days"] for r in out["records"]]
    assert closure == sorted(closure, reverse=True)
    assert out["summary"]["total_closure_days"] == sum(closure)


def test_get_events_by_ids_and_dates():
    ids = tools.hubs_by_id()["dallas"]["justification"]["top_event_ids"]
    out = ok("get_events", event_ids=ids)
    assert {r["id"] for r in out["records"]} == set(ids)
    harvey = ok("get_events", group="tropical_cyclone", from_date="2017-08-20", to_date="2017-09-05")
    assert "houston" in harvey["summary"]["by_hub"]


def test_get_events_after_data_returns_nothing():
    out = ok("get_events", from_date="2026-01-01")
    assert out["summary"]["total_count"] == 0 and out["records"] == []


def test_get_events_invalid():
    assert "YYYY-MM-DD" in err("get_events", from_date="2017-13-01")
    assert "Unknown event type" in err("get_events", type="drizzle")


# ------------------------------------------------------------------ 6. get_weather_stats

def test_weather_stats_period_vs_raw_months():
    out = ok("get_weather_stats", hub_ids=["denver"], from_month="2025-01", to_month="2025-12")
    period = out["hubs"]["denver"]["period"]
    months = [m for m in tools._load("weather_monthly.json")["hubs"]["denver"] if m["month"].startswith("2025")]
    assert period["days"] == 365 == sum(m["days"] for m in months)
    assert period["snow_days"] == sum(m["snow_days"] for m in months)
    assert period["pct_snow_days"] == round(100 * period["snow_days"] / 365, 1)
    diff = out["hubs"]["denver"]["difference"]
    assert diff["snow_days"] == round(period["snow_days"] - out["hubs"]["denver"]["normal_same_months"]["snow_days"], 1)


def test_weather_stats_normals():
    out = ok("get_weather_stats", hub_ids=["phoenix"])
    hub = out["hubs"]["phoenix"]
    assert set(hub["normal_by_month"]) == set(tools.MONTH_NAMES)
    assert hub["normal_year"]["days"] == pytest.approx(365.25, abs=0.1)


def test_weather_stats_invalid():
    assert "outside the stored data" in err("get_weather_stats", hub_ids=["denver"], from_month="2026-01",
                                            to_month="2026-02")
    assert "both from_month and to_month" in err("get_weather_stats", from_month="2025-01")
    assert "YYYY-MM" in err("get_weather_stats", from_month="2025-1", to_month="2025-02")


# ------------------------------------------------------------------ 7. query_live_weather

def fake_open_meteo(payload):
    response = mock.MagicMock()
    response.read.return_value = json.dumps(payload).encode()
    response.__enter__.return_value = response
    return mock.patch("urllib.request.urlopen", return_value=response)


def test_live_weather_counts_days():
    payload = {"daily": {"time": ["2024-07-01", "2024-07-02", "2024-07-03"],
                         "temperature_2m_max": [99.0, 100.0, None]}}
    with fake_open_meteo(payload):
        out = ok("query_live_weather", hub_id="phoenix", from_date="2024-07-01", to_date="2024-07-03",
                 variable="temperature_2m_max", operator=">=", value=100)
    assert out["days_in_period"] == 2 and out["days_meeting_condition"] == 1 and out["pct_days"] == 50.0
    assert out["dates_meeting_condition"] == ["2024-07-02"]


def test_live_weather_unexpected_response():
    with fake_open_meteo({"error": True}):
        assert "no temperature_2m_max data" in err("query_live_weather", hub_id="phoenix", from_date="2024-07-01",
                                                   to_date="2024-07-03", variable="temperature_2m_max",
                                                   operator=">=", value=100)


def test_live_weather_rejects_future_dates():
    future = (date.today() + timedelta(days=1)).isoformat()
    assert "Dates must be between" in err("query_live_weather", hub_id="denver", from_date="2026-01-01",
                                          to_date=future, variable="snowfall_sum", operator=">=", value=0.1)


@pytest.mark.live
def test_live_weather_real_call():
    out = ok("query_live_weather", hub_id="phoenix", from_date="2024-01-01", to_date="2024-12-31",
             variable="temperature_2m_max", operator=">=", value=100)
    assert out["days_in_period"] == 366 and 100 <= out["days_meeting_condition"] <= 170


# ------------------------------------------------------------------ derived numbers (so the model never computes them)

def test_derived_numbers():
    flood = ok("get_hub_risk", hub_ids=["houston"], groups=["flood"])["hubs"][0]["by_group"]["flood"]
    assert flood["closure_days_avoided_per_year"] == round(flood["eai"] - flood["eai_after_fix"], 2)
    summary = ok("get_events", hub_ids=["houston"], group="flood")["summary"]
    assert sum(summary["by_month_share_pct"].values()) == pytest.approx(100, abs=0.5)
    hub = ok("get_weather_stats", hub_ids=["phoenix"])["hubs"]["phoenix"]
    seasons = hub["normal_by_season"]
    assert len(seasons) == 4
    assert sum(s["days"] for s in seasons.values()) == pytest.approx(hub["normal_year"]["days"], abs=0.2)
    assert sum(s["days_max_ge_90f"] for s in seasons.values()) == pytest.approx(hub["normal_year"]["days_max_ge_90f"], abs=0.3)
    assert hub["normal_year"]["pct_days_max_ge_90f"] == round(
        100 * hub["normal_year"]["days_max_ge_90f"] / hub["normal_year"]["days"], 1)


def test_get_hub_risk_two_criteria():
    out = ok("get_hub_risk", hub_ids=["kansas_city"])
    assert set(out["criteria_definitions"]) == {"risk", "investment_profitability"}
    hub = out["hubs"][0]
    risk, invest = hub["criteria"]["risk"], hub["criteria"]["investment_profitability"]
    assert risk["value"] == hub["eai_total"] and risk["calculation"].endswith(f"= {risk['value']:.2f} closure days per year")
    assert invest["value"] == hub["ips_max"] and invest["best_group"] == hub["top_investment_group"]
    assert invest["calculation"].endswith(f"= {invest['value']:.2f}")
    assert risk["top_group"] == "flood" and invest["best_group"] == "severe_storms"   # the two criteria can differ
