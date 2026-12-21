// Types and calls for the FastAPI backend (agent/api.py). In dev, Vite proxies /api to uvicorn.

export type HazardGroup = "winter" | "tropical_cyclone" | "flood" | "severe_storms" | "extreme_heat"

export const GROUP_LABELS: Record<HazardGroup, string> = {
  winter: "Winter",
  tropical_cyclone: "Tropical cyclone",
  flood: "Flood",
  severe_storms: "Severe storms",
  extreme_heat: "Extreme heat",
}

export interface KeyFigure {
  label: string
  value: string
}

export interface Answer {
  answer: string
  hubs: string[]
  hazard_groups: HazardGroup[]
  key_figures: KeyFigure[]
  caveats: string[]
  follow_up_questions: string[]
}

export interface ToolCall {
  name: string
  input: Record<string, unknown>
  is_error: boolean
}

export interface ChatResponse {
  conversation_id: string
  answer: Answer
  tool_calls: ToolCall[]
  model: string
  usage: { cost_usd?: number; model_calls?: number; prompt_tokens?: number; completion_tokens?: number }
  answer_format: string
  data_through: string
}

export interface Health {
  status: string
  hubs: number
  last_update: string | null
  data_through: string | null
}

export interface HubSummary {
  id: string
  city: string
  state: string
  region: string
  importance: number
  eai_total: number
  ips_max: number
  top_risk_group: HazardGroup | null
  top_investment_group: HazardGroup | null
  eai_by_group: Record<HazardGroup, number>
}

export interface ApiMessage {
  role: "user" | "assistant"
  content: string
}

/** An error with a message that can be shown to the analyst as is. */
export class ApiError extends Error {
  status: number
  retryable: boolean

  constructor(message: string, status: number, retryable: boolean) {
    super(message)
    this.status = status
    this.retryable = retryable
  }
}

const CHAT_TIMEOUT_MS = 120_000

const NOT_RUNNING = "Cannot reach the API server. Check that it is running (uvicorn agent.api:app) and try again."

function friendlyMessage(status: number, detail: string | undefined): string {
  // The API always explains its own errors; an error with no explanation comes from the dev proxy / host
  if (detail === undefined && status >= 500) return NOT_RUNNING
  if (status === 429) return "The model is busy right now (rate limit). Wait a few seconds and try again."
  if (status === 400) return detail ?? "The request was not valid."
  if (status === 422) return "The message could not be sent (it may be empty or too long)."
  if (status === 500 && detail?.toLowerCase().includes("key"))
    return `The server is not set up to reach the model: ${detail}`
  if (status === 502) return `The model service had a problem: ${detail ?? "no details"}. Try again.`
  if (status === 504 || status === 503) return "The server took too long to answer. Try again."
  return detail ? `Server error (${status}): ${detail}` : `Server error (${status}).`
}

async function request<T>(path: string, init?: RequestInit, timeoutMs = 15_000): Promise<T> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  let res: Response
  try {
    res = await fetch(path, { ...init, signal: controller.signal })
  } catch (err) {
    if ((err as Error).name === "AbortError")
      throw new ApiError("No answer after 2 minutes. The question may be too broad; try a narrower one.", 0, true)
    throw new ApiError(NOT_RUNNING, 0, true)
  } finally {
    clearTimeout(timer)
  }
  if (!res.ok) {
    let detail: string | undefined
    try {
      const body = await res.json()
      detail = typeof body.detail === "string" ? body.detail : undefined
    } catch {
      /* not JSON */
    }
    throw new ApiError(friendlyMessage(res.status, detail), res.status, res.status !== 400 && res.status !== 422)
  }
  return res.json() as Promise<T>
}

export function sendChat(conversationId: string, messages: ApiMessage[]): Promise<ChatResponse> {
  return request<ChatResponse>(
    "/api/chat",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ conversation_id: conversationId, messages }),
    },
    CHAT_TIMEOUT_MS,
  )
}

export const getHealth = () => request<Health>("/api/health")
export const getHubs = () => request<HubSummary[]>("/api/hubs")
