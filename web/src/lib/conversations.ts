// Chat history kept in the browser (localStorage). The backend is stateless: every turn sends the history.
import { useCallback, useEffect, useState } from "react"
import type { ApiMessage, ChatResponse } from "./api"

export interface ChatMessage {
  id: string
  role: "user" | "assistant"
  content: string // user text, or the assistant's markdown answer
  createdAt: number
  response?: ChatResponse // full structured answer for assistant messages
  viaVoice?: boolean // user message dictated with the mic (the answer is read aloud)
}

export interface Conversation {
  id: string
  title: string
  createdAt: number
  updatedAt: number
  messages: ChatMessage[]
}

const STORAGE_KEY = "weather-risk-agent.conversations.v1"
const ACTIVE_KEY = "weather-risk-agent.active.v1"
const MAX_CONVERSATIONS = 50

export const newId = () =>
  typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`

function load(): Conversation[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    const parsed = raw ? (JSON.parse(raw) as Conversation[]) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function save(conversations: Conversation[]) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(conversations.slice(0, MAX_CONVERSATIONS)))
  } catch {
    // storage full or blocked: keep working in memory
  }
}

function titleFrom(text: string) {
  const t = text.trim().replace(/\s+/g, " ")
  return t.length > 60 ? `${t.slice(0, 57)}…` : t
}

/** Messages in the form the API expects (assistant turns = the markdown answer). */
export function toApiMessages(messages: ChatMessage[]): ApiMessage[] {
  return messages.map((m) => ({ role: m.role, content: m.content }))
}

export function useConversations() {
  const [conversations, setConversations] = useState<Conversation[]>(load)
  const [activeId, setActiveId] = useState<string | null>(() => localStorage.getItem(ACTIVE_KEY))

  useEffect(() => save(conversations), [conversations])
  useEffect(() => {
    if (activeId) localStorage.setItem(ACTIVE_KEY, activeId)
    else localStorage.removeItem(ACTIVE_KEY)
  }, [activeId])

  const active = conversations.find((c) => c.id === activeId) ?? null

  const startNew = useCallback(() => setActiveId(null), [])

  /** Adds a message; creates the conversation if needed. Returns the conversation id.
   *  activate=false keeps the user on the conversation they are viewing (an answer arriving later). */
  const addMessage = useCallback((conversationId: string | null, message: ChatMessage, activate = true) => {
    const id = conversationId ?? newId()
    setConversations((prev) => {
      const existing = prev.find((c) => c.id === id)
      const updated: Conversation = existing
        ? { ...existing, messages: [...existing.messages, message], updatedAt: Date.now() }
        : { id, title: titleFrom(message.content), createdAt: Date.now(), updatedAt: Date.now(), messages: [message] }
      return [updated, ...prev.filter((c) => c.id !== id)]
    })
    if (activate) setActiveId(id)
    return id
  }, [])

  const remove = useCallback((id: string) => {
    setConversations((prev) => prev.filter((c) => c.id !== id))
    setActiveId((current) => (current === id ? null : current))
  }, [])

  const clearAll = useCallback(() => {
    setConversations([])
    setActiveId(null)
  }, [])

  return { conversations, active, activeId, setActiveId, startNew, addMessage, remove, clearAll }
}
