"""The eval runner's own checks, with a fake agent (no network, no cost)."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

from agent.agent import LLMError
from agent.tools import tool_definitions

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def evals():
    spec = importlib.util.spec_from_file_location("run_evals", ROOT / "evals" / "run_evals.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def agent_result(text, tool_calls=(), cost=0.01):
    return {"answer": {"answer": text, "hubs": [], "hazard_groups": [], "key_figures": [], "caveats": [],
                       "follow_up_questions": []},
            "tool_calls": list(tool_calls), "model": "fake/model", "usage": {"cost_usd": cost}, "answer_format": "json"}


def tool_call(name, args, result="{}"):
    return {"name": name, "input": args, "is_error": False, "result": result}


@pytest.fixture
def fake_agent(evals, monkeypatch):
    """Queue agent results; records the history of every call."""
    state = {"queue": [], "histories": []}

    def run_agent(history):
        state["histories"].append(copy.deepcopy(history))
        item = state["queue"].pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(evals.A, "run_agent", run_agent)
    return state


FOLLOW_UP = {"id": 1, "previous": ["Flood risk in Houston?"], "question": "And Miami?",
             "expect_tools": [{"tool": "get_hub_risk", "args": {"hub_ids": ["miami"]}}]}


# ------------------------------------------------------------------ cases file

def test_cases_are_valid():
    cases = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))
    params = {t["name"]: set(t["input_schema"]["properties"]) for t in tool_definitions()}
    assert len({c["id"] for c in cases}) == len(cases)
    assert sum(bool(c.get("previous")) for c in cases) >= 4
    for c in cases:
        assert isinstance(c.get("previous", []), list)
        for exp in c["expect_tools"]:
            assert set(exp.get("args", {})) <= params[exp["tool"]], c["id"]


# ------------------------------------------------------------------ follow-up conversations

def test_follow_up_gets_the_real_history(evals, fake_agent):
    fake_agent["queue"] += [agent_result("Houston is at 9.47.", [tool_call("get_hub_risk", {"hub_ids": ["houston"]}, "9.47")]),
                            agent_result("Miami is at 15.37, Houston at 9.47.",
                                         [tool_call("get_hub_risk", {"hub_ids": ["miami"]}, "15.37")])]
    r = evals.run_case(FOLLOW_UP, "")
    assert fake_agent["histories"][1] == [{"role": "user", "content": "Flood risk in Houston?"},
                                          {"role": "assistant", "content": "Houston is at 9.47."},
                                          {"role": "user", "content": "And Miami?"}]
    assert r["passed"], r["checks"]                      # 9.47 comes from the first turn's tool result
    assert r["cost_usd"] == pytest.approx(0.02)
    assert r["previous"] == [{"question": "Flood risk in Houston?", "answer": "Houston is at 9.47."}]


def test_follow_up_must_call_its_own_tools(evals, fake_agent):
    """The expected call in an earlier turn does not count for the last question."""
    fake_agent["queue"] += [agent_result("Both hubs.", [tool_call("get_hub_risk", {"hub_ids": ["miami"]})]),
                            agent_result("Same as before.")]
    r = evals.run_case(FOLLOW_UP, "")
    assert not r["passed"] and r["checks"]["tools"]


def test_model_error_in_a_follow_up_is_reported(evals, fake_agent):
    fake_agent["queue"] += [agent_result("Houston."), LLMError("down")]
    r = evals.run_case(FOLLOW_UP, "")
    assert not r["passed"] and r["error"] == "down" and r["cost_usd"] == pytest.approx(0.01)


# ------------------------------------------------------------------ scope

@pytest.mark.parametrize("text", [
    "Weather forecasting is out of scope because this service uses historical data.",
    "Seattle is not one of the 15 distribution hubs.",
    "I can\u2019t tell you whether a storm is coming to Houston this week.",
])
def test_refusal_is_detected(evals, text):
    assert evals.check_scope({"out_of_scope": True}, {"answer": text}) == []
    assert evals.check_scope({}, {"answer": text})       # the same refusal of an in-scope question fails


def test_limits_later_in_a_real_answer_are_not_a_refusal(evals):
    text = ("A fix would reduce Miami's flood risk from 15.37 to 7.68 closure days per year. " * 4 +
            "Evacuation orders cannot be fixed by investing in the hub.")
    assert evals.check_scope({}, {"answer": text}) == []
    assert evals.check_scope({"out_of_scope": True}, {"answer": text})
