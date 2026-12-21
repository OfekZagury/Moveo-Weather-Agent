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

import anthropic
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent.agent import run_agent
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
    data_through: str


@app.get("/api/health")
def health():
    doc = hubs_doc()
    return {"status": "ok", "hubs": len(doc["hubs"]), "last_update": doc.get("last_update"),
            "data_through": doc.get("data_through")}


@app.get("/api/hubs")
def hubs():
    return [{"id": h["id"], "city": h["city"], "state": h["state"], "region": h["region"],
             "eai_total": h.get("scores", {}).get("eai_total")} for h in hubs_doc()["hubs"]]


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    history = [m.model_dump() for m in req.messages][-MAX_HISTORY_MESSAGES:]
    while history and history[0]["role"] != "user":   # the conversation sent to the model starts with a user turn
        history.pop(0)
    if not history or history[-1]["role"] != "user":
        raise HTTPException(400, "The last message must be from the user.")
    try:
        result = run_agent(history)
    except anthropic.AuthenticationError:
        raise HTTPException(500, "The server has no valid Anthropic credentials (set ANTHROPIC_API_KEY).")
    except anthropic.RateLimitError:
        raise HTTPException(429, "Rate limited by the model API, try again shortly.")
    except anthropic.APIStatusError as e:
        raise HTTPException(502, f"Model API error {e.status_code}.")
    except anthropic.APIConnectionError:
        raise HTTPException(502, "Could not reach the model API.")
    return ChatResponse(conversation_id=req.conversation_id or str(uuid.uuid4()),
                        data_through=hubs_doc().get("data_through", "unknown"), **result)
