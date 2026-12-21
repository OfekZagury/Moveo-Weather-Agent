"""Agent loop: Claude + the 7 tools, final answer in a fixed JSON schema.

A manual tool loop on the Messages API (instead of the SDK's beta Tool Runner) so that:
- tool schemas are explicit JSON schemas with enums and `strict: true`
- every tool call is recorded and returned to the API caller (used by the eval script)
- the final answer is forced into ANSWER_SCHEMA with structured outputs
"""
import json

import anthropic

from agent.prompt import system_blocks
from agent.tools import GROUPS, hub_ids, run_tool, tool_definitions

MODEL = "claude-opus-5-5"
EFFORT = "medium"          # low / medium keeps chat and voice answers fast
MAX_TOKENS = 16000
MAX_TOOL_ROUNDS = 8
# Server-side refusal fallback: if the model declines a request, the API re-runs it on a fallback model.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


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


_client = None


def client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic()  # ANTHROPIC_API_KEY (Vercel env var) or a local `ant auth login`
    return _client


def _tools():
    return [{**t, "strict": True} for t in tool_definitions()]


def run_agent(history):
    """history: [{"role": "user" | "assistant", "content": str}, ...], last one from the user.

    Returns {"answer": {...ANSWER_SCHEMA...}, "tool_calls": [...], "model": str, "usage": {...}}.
    """
    messages = [{"role": m["role"], "content": m["content"]} for m in history]
    tool_calls, usage = [], {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0}
    tools, system = _tools(), system_blocks()

    for _ in range(MAX_TOOL_ROUNDS + 1):
        response = client().beta.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            tools=tools,
            messages=messages,
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": answer_schema()}},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        for k in usage:
            usage[k] += getattr(response.usage, k, 0) or 0

        if response.stop_reason == "refusal":
            return _fallback_answer("I can't help with that request.", tool_calls, response, usage)
        if response.stop_reason == "max_tokens":
            return _fallback_answer("The answer was too long and was cut off. Please ask a narrower question.",
                                    tool_calls, response, usage)
        if response.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": response.content})
            continue
        if response.stop_reason != "tool_use":
            text = "".join(b.text for b in response.content if b.type == "text")
            try:
                answer = json.loads(text)
            except json.JSONDecodeError:
                answer = {"answer": text, "hubs": [], "hazard_groups": [], "key_figures": [], "caveats": [],
                          "follow_up_questions": []}
            return {"answer": answer, "tool_calls": tool_calls, "model": response.model, "usage": usage}

        # Run every tool call of this turn, return all results in one user message
        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            result, is_error = run_tool(block.name, block.input)
            tool_calls.append({"name": block.name, "input": block.input, "is_error": is_error})
            results.append({"type": "tool_result", "tool_use_id": block.id,
                            "content": json.dumps(result, ensure_ascii=False), "is_error": is_error})
        messages.append({"role": "user", "content": results})

    return _fallback_answer("I could not finish the analysis within the tool-call limit. Please narrow the question.",
                            tool_calls, response, usage)


def _fallback_answer(text, tool_calls, response, usage):
    return {"answer": {"answer": text, "hubs": [], "hazard_groups": [], "key_figures": [], "caveats": [],
                       "follow_up_questions": []},
            "tool_calls": tool_calls, "model": getattr(response, "model", MODEL), "usage": usage}
