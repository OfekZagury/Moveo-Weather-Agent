"""The build_database rules: thresholds, Storm Events filters, event grouping, severity, recovery, EAI and IPS."""
import pytest


def daily(**cols):
    """One-day-per-value Open-Meteo-like dict; missing columns are None."""
    names = ["temperature_2m_max", "temperature_2m_min", "apparent_temperature_max", "precipitation_sum",
             "snowfall_sum", "wind_gusts_10m_max"]
    n = max(len(v) for v in cols.values())
    out = {"time": [f"2020-01-{i + 1:02d}" for i in range(n)]}
    for name in names:
        out[name] = cols.get(name, [None] * n)
    return out


def triggered(build, **cols):
    days = build.weather_disruption_days(daily(**cols))
    return {g: sorted(d) for g, d in days.items()}


# ------------------------------------------------------------------ weather thresholds

@pytest.mark.parametrize("snow, expected", [(6.0, True), (5.99, False)])
def test_snow_day_threshold(build, snow, expected):
    assert ("winter" in triggered(build, snowfall_sum=[snow])) == expected


@pytest.mark.parametrize("snow, gust, expected", [(4.0, 45.0, True), (3.9, 60.0, False), (5.0, 44.9, False)])
def test_blizzard_threshold(build, snow, gust, expected):
    days = build.weather_disruption_days(daily(snowfall_sum=[snow], wind_gusts_10m_max=[gust]))
    types = {t["type"] for t in days.get("winter", {}).get("2020-01-01", [])}
    assert ("blizzard" in types) == expected


@pytest.mark.parametrize("tmin, expected", [(-10.0, True), (-9.9, False)])
def test_cold_threshold(build, tmin, expected):
    assert ("winter" in triggered(build, temperature_2m_min=[tmin])) == expected


@pytest.mark.parametrize("precip, expected", [(3.0, True), (2.99, False)])
def test_heavy_rain_threshold(build, precip, expected):
    assert ("flood" in triggered(build, precipitation_sum=[precip])) == expected


@pytest.mark.parametrize("gust, expected", [(58.0, True), (57.9, False)])
def test_gust_threshold(build, gust, expected):
    assert ("severe_storms" in triggered(build, wind_gusts_10m_max=[gust])) == expected


@pytest.mark.parametrize("col, value, expected", [("temperature_2m_max", 115.0, True),
                                                  ("temperature_2m_max", 114.9, False),
                                                  ("apparent_temperature_max", 115.0, True)])
def test_heat_threshold(build, col, value, expected):
    assert ("extreme_heat" in triggered(build, **{col: [value]})) == expected


def test_missing_values_trigger_nothing(build):
    assert triggered(build, snowfall_sum=[None], temperature_2m_min=[None]) == {}


# ------------------------------------------------------------------ Storm Events filters

def record(event_type, magnitude="", tor_f_scale="", begin="2020-05-01", end="2020-05-01", damage="0.00K"):
    return {"event_type": event_type, "begin_date": begin, "end_date": end, "magnitude": magnitude,
            "tor_f_scale": tor_f_scale, "event_id": "1", "damage_property": damage, "cz_name": "COUNTY",
            "event_narrative": "", "episode_narrative": "", "distance_mi": "2.0"}


@pytest.mark.parametrize("rec, kept", [
    (record("Hail", "2.00"), True), (record("Hail", "1.75"), False),
    (record("Thunderstorm Wind", "50"), True), (record("Thunderstorm Wind", "49"), False),
    (record("Tornado", tor_f_scale="EF1"), True), (record("Tornado", tor_f_scale="EF0"), False),
    (record("Tornado", tor_f_scale="EFU"), False), (record("Tornado", tor_f_scale="F2"), True),
    (record("Tropical Depression"), False), (record("Winter Storm"), True), (record("Flash Flood"), True),
])
def test_storm_record_filters(build, rec, kept):
    days = build.storm_disruption_days([rec])
    assert bool(days) == kept


def test_thunderstorm_wind_knots_to_mph(build):
    days = build.storm_disruption_days([record("Thunderstorm Wind", "65")])
    trigger = days["severe_storms"]["2020-05-01"][0]
    assert trigger["gust_mph"] == round(65 * 1.15)


def test_long_record_is_capped(build):
    days = build.storm_disruption_days([record("Flood", begin="2020-05-01", end="2020-05-30")])
    assert len(days["flood"]) == build.MAX_RECORD_DAYS


def test_damage_parsing(build):
    assert build.parse_damage("1.50M") == 1_500_000
    assert build.parse_damage("250.00K") == 250_000
    assert build.parse_damage("") is None


# ------------------------------------------------------------------ days -> events

@pytest.mark.parametrize("days, n_events", [
    (["2020-01-01", "2020-01-02"], 1),
    (["2020-01-01", "2020-01-03"], 1),          # 1-day gap merged
    (["2020-01-01", "2020-01-04"], 2),          # 2-day gap splits
    (["2020-01-03", "2020-01-01", "2020-01-02"], 1),
])
def test_group_days_into_events(build, days, n_events):
    assert len(build.group_days_into_events(days)) == n_events


def t(typ, source="storm_events", **extra):
    return {"type": typ, "source": source, "value": extra.pop("value", None), **extra}


@pytest.mark.parametrize("group, triggers, n_days, snow, gust, severity", [
    ("winter", [t("snow", "open_meteo")], 1, {"d": 12.0}, 0, "severe"),
    ("winter", [t("snow", "open_meteo")], 1, {"d": 11.9}, 0, "moderate"),
    ("winter", [t("blizzard", "open_meteo")], 1, {}, 0, "severe"),
    ("winter", [t("ice")], 1, {}, 0, "severe"),
    ("winter", [t("winter_storm")], 4, {}, 0, "moderate"),
    ("tropical_cyclone", [t("hurricane")], 1, {}, 0, "severe"),
    ("tropical_cyclone", [t("tropical_storm")], 1, {}, 74.0, "severe"),
    ("tropical_cyclone", [t("tropical_storm")], 1, {}, 73.9, "moderate"),
    ("flood", [t("coastal")], 1, {}, 0, "severe"),
    ("flood", [t("flash", damage_usd=1_000_000)], 1, {}, 0, "severe"),
    ("flood", [t("river", damage_usd=999_999)], 2, {}, 0, "moderate"),
    ("flood", [t("flash")], 3, {}, 0, "severe"),
    ("severe_storms", [t("tornado", rating=2)], 1, {}, 0, "severe"),
    ("severe_storms", [t("tornado", rating=1)], 1, {}, 0, "moderate"),
    ("severe_storms", [t("wind", "open_meteo", value=75.0)], 1, {}, 0, "severe"),
    ("severe_storms", [t("wind", gust_mph=75)], 1, {}, 0, "severe"),
    ("severe_storms", [t("hail")], 1, {}, 0, "moderate"),
    ("extreme_heat", [t("heat", "open_meteo")], 3, {}, 0, "severe"),
    ("extreme_heat", [t("heat", "open_meteo")], 2, {}, 0, "moderate"),
])
def test_severity_rules(build, group, triggers, n_days, snow, gust, severity):
    assert build.classify(group, triggers, n_days, snow, gust) == severity


def test_build_events_recovery_and_closure(build):
    days_map = {"2020-07-01": [{"source": "open_meteo", "type": "heavy_rain", "trigger": "Precipitation 3.5 in",
                                "value": 3.5}],
                "2020-07-03": [{"source": "open_meteo", "type": "heavy_rain", "trigger": "Precipitation 3.1 in",
                                "value": 3.1}]}
    index = {"2020-07-01": 0, "2020-07-02": 1, "2020-07-03": 2, "__snow": [0, 0, 0], "__gust": [10, 10, 10]}
    [event] = build.build_events({"id": "test"}, "flood", days_map, index)
    assert event["id"] == "test-flood-2020-07-01"
    assert event["duration_days"] == 3                      # gap day included
    assert event["severity"] == "moderate"                  # only 2 disruption days
    assert event["recovery_days"] == build.RECOVERY_DAYS["flood"][0]
    assert event["closure_days"] == event["duration_days"] + event["recovery_days"]
    assert event["trigger"] == "Precipitation 3.5 in"       # strongest trigger of the main type


# ------------------------------------------------------------------ EAI and IPS

def ev(start, closure, severity="moderate"):
    return {"start": start, "closure_days": closure, "severity": severity}


def test_group_scores(build):
    events = [ev("1996-03-01", 6), ev("1996-09-01", 3, "severe"), ev("2020-01-01", 9)]
    s = build.group_scores(events, importance=2)
    assert s["eai"] == pytest.approx(18 / 30)
    assert s["annual_probability"] == pytest.approx(2 / 30)          # 2 distinct years
    assert s["return_period_years"] == pytest.approx(15)
    assert s["severe_return_period_years"] == pytest.approx(30)
    assert s["eai_last_10y"] == pytest.approx(9 / 10)
    assert s["trend_ratio"] == pytest.approx((9 / 10) / (18 / 30))
    assert s["low_confidence"] is False
    assert build.group_scores(events[:2], 2)["low_confidence"] is True


def test_group_scores_no_events(build):
    s = build.group_scores([], importance=1)
    assert s["eai"] == 0 and s["return_period_years"] is None and s["trend_ratio"] is None


def test_hub_scores_ips_and_after_fix(build):
    events = {"flood": [ev("2000-01-01", 30)], "winter": [ev("2001-01-01", 60)]}
    s = build.hub_scores({"importance": 3}, events)
    flood, winter = s["by_group"]["flood"], s["by_group"]["winter"]
    _, avoid, cost, time_ = build.FIXES["flood"]
    assert flood["eai"] == 1.0
    assert flood["ips"] == round(1.0 * avoid * 3 / (cost * time_), 2)
    assert flood["eai_after_fix"] == round(1.0 * (1 - avoid), 2)
    assert s["eai_total"] == 3.0
    assert flood["share_of_total"] == round(1 / 3, 2) and winter["share_of_total"] == round(2 / 3, 2)
    best = max(s["by_group"], key=lambda g: s["by_group"][g]["ips"])
    assert s["top_investment_group"] == best
