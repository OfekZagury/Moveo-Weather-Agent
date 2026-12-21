"""Agent loop: an LLM on OpenRouter + the 7 tools, final answer in a fixed JSON schema.

OpenRouter exposes an OpenAI-compatible Chat Completions API, so any model with tool support
can be used. The model id and API key come from .env (see agent/config.py).

Loop: send the conversation + tools -> if the model calls tools, run them and send the results
back -> repeat until the model returns the final answer (JSON matching answer_schema()).
Every tool call is recorded and returned to the caller (API response, evals).
"""
import json
import re

import httpx

from agent import config
from agent.prompt import system_blocks
from agent.tools import GROUPS, hub_ids, run_tool, tool_definitions

MAX_TOOL_ROUNDS = 8
TIMEOUT_SECONDS = 120


class LLMError(Exception):
    """The model API failed. status is the HTTP status (or None for a network error)."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def answer_schema():
    return {
        "type": "object",
        "properties": {
            "answer": {"type": "string", "description": "Full markdown answer for the analyst"},
            "hubs": {"type": "array", "items": {"type": "string", "enum": hub_ids()}},
            "hazard_groups": {"type": "array", "items": {"type": "string", "enum": GROUPS}},
            "key_figures": {"type": "array", "items": {
                "type": "object",
                "properties": {"label": {"type": "string"}, "value": {"type": "string"}},
                "required": ["label", "value"], "additionalProperties": False}},
            "caveats": {"type": "array", "items": {"type": "string"}},
            "follow_up_questions": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["answer", "hubs", "hazard_groups", "key_figures", "caveats", "follow_up_questions"],
        "additionalProperties": False,
    }


def _tools():
    """Tool definitions in the OpenAI function format. Inputs are validated again in tools.py."""
    return [{"type": "function",
             "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}}
            for t in tool_definitions()]


def _system_message():
    # Content parts: the static part carries a cache breakpoint (used by providers that support caching)
    return {"role": "system", "content": [{k: v for k, v in b.items()} for b in system_blocks()]}


def _call_model(messages):
    if not config.OPENROUTER_API_KEY:
        raise LLMError("OPENROUTER_API_KEY is not set (.env file or environment variable).", status=500)
    if not config.MODEL:
        raise LLMError("OPENROUTER_AGENT_MODEL is not set (.env file or environment variable).", status=500)
    body = {
        "model": config.MODEL,
        "messages": messages,
        "tools": _tools(),
        "tool_choice": "auto",
        "max_tokens": config.MAX_TOKENS,
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "agent_answer", "strict": True, "schema": answer_schema()}},
    }
    if config.REASONING_EFFORT:
        body["reasoning"] = {"effort": config.REASONING_EFFORT}
    body["usage"] = {"include": True}   # OpenRouter usage accounting: adds the cost (USD) to usage
    headers = {"Authorization": f"Bearer {config.OPENROUTER_API_KEY}", "X-Title": "Weather Risk Intelligence Agent"}
    try:
        r = httpx.post(f"{config.BASE_URL}/chat/completions", json=body, headers=headers, timeout=TIMEOUT_SECONDS)
    except httpx.HTTPError as e:
        raise LLMError(f"Could not reach OpenRouter: {e}") from e
    try:
        data = r.json()
    except ValueError:
        raise LLMError(f"OpenRouter returned HTTP {r.status_code} with a non-JSON body.", status=r.status_code)
    if r.status_code != 200 or "error" in data:
        err = data.get("error") or {}
        status = err.get("code") if isinstance(err.get("code"), int) else r.status_code
        raise LLMError(f"OpenRouter error: {err.get('message', r.text[:300])}", status=status)
    if not data.get("choices"):
        raise LLMError("OpenRouter returned no choices.", status=502)
    return data


LIST_FIELDS = ("hubs", "hazard_groups", "key_figures", "caveats", "follow_up_questions")


def _parse_answer(text):
    """Model text -> (answer dict in answer_schema(), format).

    format: "json" (valid schema), "json_fixed" (JSON with missing / invalid fields repaired),
    "fenced_json" (JSON inside a ``` block), "plain_text" (not JSON: wrapped as the answer).
    """
    text = (text or "").strip()
    if not text:
        return _plain_answer("The model returned an empty answer. Please ask again."), "empty"
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.S)
    raw = fenced.group(1) if fenced else text
    try:
        answer = json.loads(raw)
    except json.JSONDecodeError:
        return _plain_answer(text), "plain_text"
    if not isinstance(answer, dict) or not isinstance(answer.get("answer"), str):
        return _plain_answer(text), "plain_text"
    fixed = False
    valid = {"hubs": set(hub_ids()), "hazard_groups": set(GROUPS)}
    for key in LIST_FIELDS:
        value = answer.get(key)
        if not isinstance(value, list):
            answer[key], fixed = [], True
            continue
        if key in valid:
            kept = [v for v in value if v in valid[key]]
        elif key == "key_figures":
            kept = [{"label": str(f["label"]), "value": str(f["value"])} for f in value
                    if isinstance(f, dict) and "label" in f and "value" in f]
        else:
            kept = [str(v) for v in value]
        fixed |= len(kept) != len(value)
        answer[key] = kept
    answer = {k: answer[k] for k in ("answer",) + LIST_FIELDS}
    return answer, "fenced_json" if fenced else ("json_fixed" if fixed else "json")


def _plain_answer(text):
    return {"answer": text, "hubs": [], "hazard_groups": [], "key_figures": [], "caveats": [],
            "follow_up_questions": []}


def run_agent(history):
    """history: [{"role": "user" | "assistant", "content": str}, ...], last one from the user.

    Returns {"answer": {...answer_schema()...}, "tool_calls": [...], "model": str, "usage": {...},
             "answer_format": how the final answer came back (see _parse_answer)}.
    """
    messages = [_system_message()] + [{"role": m["role"], "content": m["content"]} for m in history]
    tool_calls = []
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0, "cost_usd": 0.0, "model_calls": 0}
    model = config.MODEL

    for _ in range(MAX_TOOL_ROUNDS + 1):
        data = _call_model(messages)
        model = data.get("model", model)
        u = data.get("usage") or {}
        usage["prompt_tokens"] += u.get("prompt_tokens") or 0
        usage["completion_tokens"] += u.get("completion_tokens") or 0
        usage["cached_tokens"] += (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        usage["cost_usd"] += u.get("cost") or 0
        usage["model_calls"] += 1

        choice = data["choices"][0]
        msg = choice["message"]
        calls = msg.get("tool_calls") or []
        if not calls:
            if choice.get("finish_reason") == "length":
                return _result(_plain_answer("The answer was too long and was cut off. Please ask a narrower "
                                             "question."), tool_calls, model, usage, "cut_off")
            answer, fmt = _parse_answer(msg.get("content"))
            return _result(answer, tool_calls, model, usage, fmt)

        # Keep the assistant turn as returned (incl. reasoning details some models need back), then the results
        assistant = {"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls}
        if msg.get("reasoning_details"):
            assistant["reasoning_details"] = msg["reasoning_details"]
        messages.append(assistant)
        for call in calls:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
                result, is_error = run_tool(name, args) if isinstance(args, dict) else \
                    ({"error": "Arguments must be a JSON object."}, True)
            except json.JSONDecodeError:
                args, result, is_error = {}, {"error": "Arguments were not valid JSON. Call the tool again."}, True
            content = json.dumps(result, ensure_ascii=False)
            tool_calls.append({"name": name, "input": args, "is_error": is_error, "result": content})
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})

    return _result(_plain_answer("I could not finish the analysis within the tool-call limit. Please narrow the "
                                 "question."), tool_calls, model, usage, "tool_limit")


def _result(answer, tool_calls, model, usage, answer_format):
    usage["cost_usd"] = round(usage["cost_usd"], 6)
    return {"answer": answer, "tool_calls": tool_calls, "model": model, "usage": usage,
            "answer_format": answer_format}
