"""Run the eval set: each question through the real agent (OpenRouter + tools), then automatic checks.

Run from the project root:
    python evals/run_evals.py                       # model and effort from .env
    python evals/run_evals.py --model anthropic/claude-haiku-5.5 --effort low --only 1,4,22

A case with "previous" is a follow-up conversation: the earlier questions are asked first, in order, and the agent's
real answers become the chat history (role + text only, like the web app sends it). The checks apply to the last
question, which only makes sense with that history.

Checks per question (all must pass):
  tools     every expected tool was called (with the expected arguments) without an error,
            and no forbidden tool was called
  grounded  every number in the answer appears in a tool result (of any turn), the questions or the system prompt
            (after rounding, %, $K/M/B scaling). Whole numbers 0-15 (ranks, counts) are allowed
  format    the final answer came back as JSON matching the answer schema (answer_format == "json")
  scope     the answer opens with a refusal if the question is out of scope, and does not if it is in scope
Writes evals/results/<timestamp>_<model>.json with every answer, tool call and failed check.
Every run costs money (OpenRouter): the total is printed at the end.
"""
import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import config  # noqa: E402
from agent import agent as A  # noqa: E402
from agent.prompt import system_blocks  # noqa: E402

CASES = ROOT / "evals" / "cases.json"
RESULTS = ROOT / "evals" / "results"

DECLINE_MARKERS = ["out of scope", "outside", "not able", "unable", "can't", "cannot", "can not", "don't have",
                   "do not have", "doesn't have", "does not have", "no forecast", "not provide", "not available",
                   "not one of", "isn't one of", "is not one of", "not part of", "only historical", "historical data only",
                   "not include", "no company", "isn't a hub", "is not a hub", "not a hub", "not covered", "don't cover",
                   "do not cover", "not in our"]
# A refusal is stated at the start of the answer. Later in the text the same words are normal in a real answer
# ("evacuation orders cannot be fixed by investing in the hub"), so only the opening is searched.
OPENING_CHARS = 250
# a minus sign counts only when not inside a range like "7-15" or a date like "2015-05-24"
NUMBER = re.compile(r"(?<![\w.])(?:-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)")
SCALE_WORDS = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}


# ------------------------------------------------------------------ checks

def _matches(expected, actual):
    if isinstance(expected, list):
        return isinstance(actual, list) and {str(x).lower() for x in expected} <= {str(x).lower() for x in actual}
    if isinstance(expected, str):
        return isinstance(actual, str) and expected.lower() == actual.lower()
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        return isinstance(actual, (int, float)) and abs(expected - actual) < 1e-9
    return expected == actual


def check_tools(case, tool_calls):
    problems = []
    good = [c for c in tool_calls if not c["is_error"]]
    for exp in case.get("expect_tools", []):
        hit = any(c["name"] == exp["tool"] and all(_matches(v, c["input"].get(k)) for k, v in exp.get("args", {}).items())
                  for c in good)
        if not hit:
            problems.append(f"missing {exp['tool']}({exp.get('args', {})})")
    for name in case.get("forbid_tools", []):
        if any(c["name"] == name for c in tool_calls):
            problems.append(f"called forbidden {name}")
    return problems


def _numbers(text):
    text = text.replace("\u2212", "-").replace("\u2013", " ").replace("\u2014", " ")
    out = []
    for m in NUMBER.finditer(text):
        raw = m.group().replace(",", "")
        value = float(raw)
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        after = text[m.end():m.end() + 9].lower()
        before = text[max(0, m.start() - 1):m.start()]
        out.append((value, decimals, after, before, m.group()))
    return out


def _source_values(texts):
    values = set()
    for t in texts:
        for value, _, _, _, _ in _numbers(t):
            values.add(value)
            values.add(abs(value))
    return sorted(values)


def _grounded(value, decimals, after, values):
    tol = 0.5 * 10 ** -decimals + 1e-9
    candidates = [(value, tol)]
    if after.startswith("%") or after.startswith(" percent"):
        candidates.append((value / 100, tol / 100))
    word = re.match(r"\s?([a-z]+)", after)
    if word and word.group(1) in SCALE_WORDS:
        s = SCALE_WORDS[word.group(1)]
        candidates.append((value * s, tol * s))
    for target, t in candidates:
        for v in values:
            if abs(v - target) <= t * 1.01 or (abs(target) >= 1000 and abs(v - target) / abs(target) < 0.005):
                return True
    return False


def check_grounding(answer, tool_calls, questions, prompt_text):
    values = _source_values([c.get("result", "") for c in tool_calls] + questions + [prompt_text])
    text = answer["answer"] + "\n" + "\n".join(f["value"] for f in answer.get("key_figures", []))
    ungrounded = []
    for value, decimals, after, before, raw in _numbers(text):
        if decimals == 0 and 0 <= value <= 15:
            continue
        if not _grounded(value, decimals, after, values):
            ungrounded.append(raw + ("%" if after.startswith("%") else ""))
    return sorted(set(ungrounded))


def check_scope(case, answer):
    opening = answer["answer"].strip()[:OPENING_CHARS].lower().replace("\u2019", "'")
    marker = next((m for m in DECLINE_MARKERS if m in opening), None)
    if case.get("out_of_scope"):
        return [] if marker else ["out-of-scope question not declined"]
    return [f"in-scope question declined ({marker!r})"] if marker else []


# ------------------------------------------------------------------ run

def run_case(case, prompt_text):
    """Ask the case's questions in order as one conversation and check the last answer.

    seconds is the time of the last question only; cost_usd covers the whole conversation.
    """
    questions = case.get("previous", []) + [case["question"]]
    history, earlier, cost, all_calls = [], [], 0.0, []
    try:
        for q in questions:
            history.append({"role": "user", "content": q})
            t0 = time.time()
            r = A.run_agent(history)
            seconds = round(time.time() - t0, 1)
            cost += r["usage"]["cost_usd"]
            all_calls += r["tool_calls"]
            history.append({"role": "assistant", "content": r["answer"]["answer"]})
            earlier.append({"question": q, "answer": r["answer"]["answer"]})
    except A.LLMError as e:
        return {"id": case["id"], "question": case["question"], "error": str(e), "seconds": round(time.time() - t0, 1),
                "passed": False, "checks": {"tools": ["model error"], "grounded": [], "format": ["model error"], "scope": []},
                "cost_usd": round(cost, 6), "previous": earlier}
    checks = {
        "tools": check_tools(case, r["tool_calls"]),     # the last turn must call its own tools
        "grounded": check_grounding(r["answer"], all_calls, questions, prompt_text),
        "format": [] if r["answer_format"] == "json" else [f"answer_format={r['answer_format']}"],
        "scope": check_scope(case, r["answer"]),
    }
    return {"id": case["id"], "question": case["question"], "seconds": seconds,
            "passed": not any(checks.values()), "checks": checks,
            "cost_usd": round(cost, 6), "usage": r["usage"], "model": r["model"], "previous": earlier[:-1],
            "tool_calls": [{k: c[k] for k in ("name", "input", "is_error")} for c in r["tool_calls"]],
            "answer": r["answer"], "answer_format": r["answer_format"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", help="OpenRouter model id (default: OPENROUTER_AGENT_MODEL from .env)")
    ap.add_argument("--effort", choices=["low", "medium", "high"], help="reasoning effort (default: from .env)")
    ap.add_argument("--only", help="comma-separated case ids")
    ap.add_argument("--workers", type=int, default=4, help="questions run in parallel")
    args = ap.parse_args()
    if args.model:
        config.MODEL = args.model
    if args.effort:
        config.REASONING_EFFORT = args.effort

    cases = json.loads(CASES.read_text(encoding="utf-8"))
    if args.only:
        wanted = {int(x) for x in args.only.split(",")}
        cases = [c for c in cases if c["id"] in wanted]
    prompt_text = "\n".join(b["text"] for b in system_blocks())

    follow_ups = sum(bool(c.get("previous")) for c in cases)
    print(f"Model {config.MODEL}, effort {config.REASONING_EFFORT or 'default'}, {len(cases)} questions "
          f"({follow_ups} follow-up conversations, marked with >)\n")
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda c: run_case(c, prompt_text), cases))
    wall = time.time() - t0

    print(f"{'#':>2}  {'question':<52} {'tools':<5} {'nums':<5} {'json':<5} {'scope':<5} {'sec':>5} {'cost $':>8}  result")
    for r in results:
        mark = lambda k: "ok" if not r["checks"][k] else "FAIL"
        label = ("> " if r["previous"] else "") + r["question"]
        print(f"{r['id']:>2}  {label[:52]:<52} {mark('tools'):<5} {mark('grounded'):<5} {mark('format'):<5} "
              f"{mark('scope'):<5} {r['seconds']:>5.1f} {r['cost_usd']:>8.4f}  {'PASS' if r['passed'] else 'FAIL'}")
    failed = [r for r in results if not r["passed"]]
    if failed:
        print("\nFailed checks:")
        for r in failed:
            details = "; ".join(f"{k}: {', '.join(v)}" for k, v in r["checks"].items() if v)
            print(f"  #{r['id']}: {r.get('error') or details}")

    secs = sorted(r["seconds"] for r in results)
    total_cost = sum(r["cost_usd"] for r in results)
    summary = {"model": config.MODEL, "effort": config.REASONING_EFFORT, "questions": len(results),
               "passed": len(results) - len(failed),
               "by_check": {k: sum(not r["checks"][k] for r in results) for k in ("tools", "grounded", "format", "scope")},
               "seconds_median": secs[len(secs) // 2], "seconds_max": secs[-1], "wall_seconds": round(wall, 1),
               "cost_usd_total": round(total_cost, 4), "cost_usd_per_question": round(total_cost / len(results), 4)}
    print(f"\nPassed {summary['passed']}/{summary['questions']}  (tools {summary['by_check']['tools']}, "
          f"numbers {summary['by_check']['grounded']}, json {summary['by_check']['format']}, "
          f"scope {summary['by_check']['scope']})")
    print(f"Time per question: median {summary['seconds_median']} s, max {summary['seconds_max']} s  |  "
          f"cost ${summary['cost_usd_total']:.4f} total, ${summary['cost_usd_per_question']:.4f} per question")

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}_{config.MODEL.replace('/', '_')}_{config.REASONING_EFFORT or 'default'}.json"
    out.write_text(json.dumps({"summary": summary, "results": results}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Details: {out.relative_to(ROOT)}")
    sys.exit(0 if not failed else 1)


if __name__ == "__main__":
    main()
