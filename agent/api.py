"""FastAPI app exposing the agent.

Run locally (from the project root):  uvicorn agent.api:app --reload
Endpoints:
  GET  /api/health  -> data dates and hub count
  GET  /api/hubs    -> the hub list (for the frontend)
  POST /api/chat    -> {conversation_id?, messages: [{role, content}]} -> agent answer
The backend is stateless: the frontend keeps the chat history and sends it with every turn.
"""
import uuid
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent.agent import LLMError, run_agent
from agent.tools import hubs_doc

MAX_HISTORY_MESSAGES = 40     # last ~20 turns
MAX_MESSAGE_CHARS = 8000

app = FastAPI(title="Weather Risk Intelligence Agent")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    messages: list[Message] = Field(min_length=1)


class KeyFigure(BaseModel):
    label: str
    value: str


class Answer(BaseModel):
    answer: str
    hubs: list[str]
    hazard_groups: list[str]
    key_figures: list[KeyFigure]
    caveats: list[str]
    follow_up_questions: list[str]


class ToolCall(BaseModel):
    name: str
    input: dict
    is_error: bool


class ChatResponse(BaseModel):
    conversation_id: str
    answer: Answer
    tool_calls: list[ToolCall]
    model: str
    usage: dict
    answer_format: str   # "json" when the model followed the schema; see agent._parse_answer
    data_through: str


@app.get("/api/health")
def health():
    doc = hubs_doc()
    return {"status": "ok", "hubs": len(doc["hubs"]), "last_update": doc.get("last_update"),
            "data_through": doc.get("data_through")}


@app.get("/api/hubs")
def hubs():
    out = []
    for h in hubs_doc()["hubs"]:
        s = h.get("scores", {})
        out.append({"id": h["id"], "city": h["city"], "state": h["state"], "region": h["region"],
                    "importance": h["importance"], "eai_total": s.get("eai_total"), "ips_max": s.get("ips_max"),
                    "top_risk_group": h.get("justification", {}).get("top_risk_group"),
                    "top_investment_group": s.get("top_investment_group"),
                    "eai_by_group": {g: v["eai"] for g, v in s.get("by_group", {}).items()}})
    return sorted(out, key=lambda h: -(h["eai_total"] or 0))


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    history = [m.model_dump() for m in req.messages][-MAX_HISTORY_MESSAGES:]
    while history and history[0]["role"] != "user":   # the conversation sent to the model starts with a user turn
        history.pop(0)
    if not history or history[-1]["role"] != "user":
        raise HTTPException(400, "The last message must be from the user.")
    try:
        result = run_agent(history)
    except LLMError as e:
        if e.status in (401, 403):
            raise HTTPException(500, "The server's OpenRouter API key is not valid (check OPENROUTER_API_KEY).")
        if e.status == 402:
            raise HTTPException(502, "The OpenRouter account has no credits left.")
        if e.status == 429:
            raise HTTPException(429, "Rate limited by the model API, try again shortly.")
        if e.status == 500 and "not set" in str(e):
            raise HTTPException(500, str(e))
        raise HTTPException(502, f"Model API error: {e}")
    return ChatResponse(conversation_id=req.conversation_id or str(uuid.uuid4()),
                        data_through=hubs_doc().get("data_through", "unknown"), **result)
