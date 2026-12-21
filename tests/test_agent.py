"""Agent loop and API edge cases, with a fake OpenRouter (no network, no cost)."""
import json
import os

import httpx
import pytest
from fastapi import HTTPException

from agent import agent as A
from agent import api, config
from agent.tools import run_tool

ANSWER = {"answer": "Minneapolis ranks first.", "hubs": ["minneapolis"], "hazard_groups": ["winter"],
          "key_figures": [{"label": "Winter EAI", "value": "20.7 days/yr"}], "caveats": ["c"],
          "follow_up_questions": ["q"]}


class FakeResponse:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.text = data, status, json.dumps(data)

    def json(self):
        return self.data


def reply(content=None, tool_calls=None, finish="stop", cost=0.001):
    msg = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return FakeResponse({"model": "fake/model", "usage": {"prompt_tokens": 100, "completion_tokens": 10, "cost": cost},
                         "choices": [{"finish_reason": finish, "message": msg}]})


def call(name, args, id_="c1"):
    return {"id": id_, "type": "function",
            "function": {"name": name, "arguments": args if isinstance(args, str) else json.dumps(args)}}


@pytest.fixture
def openrouter(monkeypatch):
    """Queue fake responses; records every request body."""
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(config, "MODEL", "fake/model")
    state = {"queue": [], "sent": []}

    def post(url, json=None, headers=None, timeout=None):
        state["sent"].append(json)
        item = state["queue"].pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(A.httpx, "post", post)
    return state


def ask(text="Which Midwest hubs are most exposed to winter disruption?"):
    return A.run_agent([{"role": "user", "content": text}])


# ------------------------------------------------------------------ loop

def test_tool_round_then_json_answer(openrouter):
    openrouter["queue"] += [reply(tool_calls=[call("rank_hubs", {"by": "eai", "group": "winter", "region": "Midwest"}),
                                              call("rank_hubs", {"by": "annual_probability"}, "c2")], finish="tool_calls"),
                            reply(json.dumps(ANSWER))]
    r = ask()
    assert r["answer"] == ANSWER and r["answer_format"] == "json"
    assert [c["is_error"] for c in r["tool_calls"]] == [False, True]
    second = openrouter["sent"][1]["messages"]
    assert [m["role"] for m in second] == ["system", "user", "assistant", "tool", "tool"]
    assert [m["tool_call_id"] for m in second[3:]] == ["c1", "c2"]
    assert r["usage"]["model_calls"] == 2 and r["usage"]["cost_usd"] == pytest.approx(0.002)


def test_request_body(openrouter):
    openrouter["queue"].append(reply(json.dumps(ANSWER)))
    ask()
    body = openrouter["sent"][0]
    assert body["model"] == "fake/model" and body["tool_choice"] == "auto" and len(body["tools"]) == 7
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["usage"] == {"include": True}
    assert body["messages"][0]["role"] == "system"


def test_bad_tool_arguments_go_back_as_error(openrouter):
    openrouter["queue"] += [reply(tool_calls=[call("get_hub_risk", "{not json")], finish="tool_calls"),
                            reply(json.dumps(ANSWER))]
    r = ask()
    assert r["tool_calls"][0]["is_error"] is True
    assert "not valid JSON" in openrouter["sent"][1]["messages"][-1]["content"]


def test_tool_round_limit(openrouter):
    openrouter["queue"] += [reply(tool_calls=[call("find_hubs", {})], finish="tool_calls")
                            for _ in range(A.MAX_TOOL_ROUNDS + 1)]
    r = ask()
    assert r["answer_format"] == "tool_limit" and len(r["tool_calls"]) == A.MAX_TOOL_ROUNDS + 1


# ------------------------------------------------------------------ answer formats

def test_plain_text_answer_is_wrapped(openrouter):
    openrouter["queue"].append(reply("Minneapolis is the most exposed."))
    r = ask()
    assert r["answer_format"] == "plain_text"
    assert r["answer"]["answer"] == "Minneapolis is the most exposed." and r["answer"]["hubs"] == []


def test_fenced_json_answer(openrouter):
    openrouter["queue"].append(reply("```json\n" + json.dumps(ANSWER) + "\n```"))
    r = ask()
    assert r["answer_format"] == "fenced_json" and r["answer"] == ANSWER


def test_invalid_fields_are_repaired(openrouter):
    bad = {**ANSWER, "hubs": ["minneapolis", "seattle"], "hazard_groups": "winter", "extra": 1}
    openrouter["queue"].append(reply(json.dumps(bad)))
    r = ask()
    assert r["answer_format"] == "json_fixed"
    assert r["answer"]["hubs"] == ["minneapolis"] and r["answer"]["hazard_groups"] == []
    assert "extra" not in r["answer"]


def test_empty_and_cut_off_answers(openrouter):
    openrouter["queue"] += [reply(""), reply("partial", finish="length")]
    assert ask()["answer_format"] == "empty"
    assert ask()["answer_format"] == "cut_off"


# ------------------------------------------------------------------ OpenRouter errors

@pytest.mark.parametrize("status, message", [(401, "No auth credentials found"), (402, "Insufficient credits"),
                                             (429, "Rate limit exceeded"), (503, "No provider available")])
def test_openrouter_errors(openrouter, status, message):
    openrouter["queue"].append(FakeResponse({"error": {"code": status, "message": message}}, status))
    with pytest.raises(A.LLMError) as e:
        ask()
    assert e.value.status == status and message in str(e.value)


def test_network_error(openrouter):
    openrouter["queue"].append(httpx.ConnectError("down"))
    with pytest.raises(A.LLMError, match="Could not reach"):
        ask()


def test_no_choices(openrouter):
    openrouter["queue"].append(FakeResponse({"model": "fake/model", "choices": []}))
    with pytest.raises(A.LLMError, match="no choices"):
        ask()


def test_missing_settings(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "")
    with pytest.raises(A.LLMError, match="OPENROUTER_API_KEY is not set"):
        ask()


# ------------------------------------------------------------------ API

def chat(messages, monkeypatch, result=None, error=None):
    seen = {}

    def fake_run(history):
        seen["history"] = history
        if error:
            raise error
        return result or {"answer": ANSWER, "tool_calls": [{"name": "find_hubs", "input": {}, "is_error": False,
                                                            "result": "{}"}],
                          "model": "fake/model", "usage": {}, "answer_format": "json"}

    monkeypatch.setattr(api, "run_agent", fake_run)
    req = api.ChatRequest(messages=[api.Message(**m) for m in messages])
    return api.chat(req), seen


def test_api_trims_long_history(monkeypatch):
    messages = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"} for i in range(101)]
    resp, seen = chat(messages, monkeypatch)
    history = seen["history"]
    assert len(history) <= api.MAX_HISTORY_MESSAGES
    assert history[0]["role"] == "user" and history[-1]["content"] == "m100"
    assert resp.conversation_id and resp.answer_format == "json"
    assert not hasattr(resp.tool_calls[0], "result")       # full tool results are not sent to the browser


def test_api_sends_rankings_for_the_chat_table(monkeypatch):
    def tool_call(name, args):
        result, is_error = run_tool(name, args)
        return {"name": name, "input": args, "is_error": is_error, "result": json.dumps(result)}

    calls = [tool_call("rank_hubs", {"by": "eai", "region": "Midwest", "top_n": 2}),
             tool_call("rank_hubs", {"by": "eai", "level": "region"}),
             tool_call("rank_hubs", {"by": "trend_ratio"}),                                       # error: needs a group
             tool_call("rank_hubs", {"by": "eai", "group": "flood", "low_confidence": True}),     # no hubs match
             tool_call("find_hubs", {})]
    resp, _ = chat([{"role": "user", "content": "rank"}], monkeypatch,
                   result={"answer": ANSWER, "tool_calls": calls, "model": "m", "usage": {}, "answer_format": "json"})
    hubs, regions, *others = [c.ranking for c in resp.tool_calls]
    assert hubs["region"] == "Midwest" and [r["rank"] for r in hubs["rows"]] == [1, 2]
    top = hubs["rows"][0]
    assert top["hub"]["id"] == top["hub_id"] and top["hub"]["eai_total"] == top["value"]
    assert len(regions["rows"]) == 4 and "hub" not in regions["rows"][0]
    assert hubs["criterion"]["name"] == "Risk factor" and set(hubs["criteria"]) == {"risk", "investment_profitability"}
    assert others == [None, None, None]


def test_api_hubs_and_criteria():
    hubs = api.hubs()
    assert all(h["criteria"]["risk"]["value"] == h["eai_total"] for h in hubs)
    assert all(h["criteria"]["investment_profitability"]["value"] == h["ips_max"] for h in hubs)
    assert set(hubs[0]["by_group"]["flood"]) == {"eai", "ips", "fix", "avoidable_share", "cost_tier", "time_tier"}
    assert api.criteria()["risk"]["name"] == "Risk factor"


def test_api_last_message_must_be_user(monkeypatch):
    with pytest.raises(HTTPException) as e:
        chat([{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}], monkeypatch)
    assert e.value.status_code == 400


@pytest.mark.parametrize("status, http", [(401, 500), (402, 502), (429, 429), (503, 502)])
def test_api_maps_openrouter_errors(monkeypatch, status, http):
    with pytest.raises(HTTPException) as e:
        chat([{"role": "user", "content": "a"}], monkeypatch, error=A.LLMError("x", status=status))
    assert e.value.status_code == http


def test_api_rejects_empty_and_huge_messages():
    with pytest.raises(ValueError):
        api.ChatRequest(messages=[])
    with pytest.raises(ValueError):
        api.Message(role="user", content="x" * (api.MAX_MESSAGE_CHARS + 1))


# ------------------------------------------------------------------ live

@pytest.mark.live
def test_live_bad_key_is_reported(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-v1-invalid")
    with pytest.raises(A.LLMError) as e:
        ask("hi")
    assert e.value.status == 401
