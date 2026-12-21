// Voice: Web Speech API. SpeechRecognition (speech -> text) exists in Chrome, Edge and Safari, not Firefox.
// speechSynthesis (text -> speech) exists in all main browsers.
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react"

interface RecognitionResultEvent {
  resultIndex: number
  results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>
}

interface Recognition {
  lang: string
  continuous: boolean
  interimResults: boolean
  start(): void
  stop(): void
  abort(): void
  onresult: ((e: RecognitionResultEvent) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
}

type RecognitionCtor = new () => Recognition

function recognitionCtor(): RecognitionCtor | null {
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

export const speechInputSupported = () => typeof window !== "undefined" && recognitionCtor() !== null
export const speechOutputSupported = () => typeof window !== "undefined" && "speechSynthesis" in window

const RECOGNITION_ERRORS: Record<string, string> = {
  "not-allowed": "Microphone access was blocked. Allow the microphone for this site in the browser settings.",
  "service-not-allowed": "Microphone access was blocked. Allow the microphone for this site in the browser settings.",
  "no-speech": "No speech was heard. Click the mic and try again.",
  "audio-capture": "No microphone was found.",
  network: "Speech recognition needs an internet connection.",
}

/**
 * Dictation into the message box. onText gets the full text so far (final + interim);
 * onFinal is called once when the user stops talking.
 */
export function useSpeechRecognition(onText: (text: string) => void, onFinal: (text: string) => void) {
  const [listening, setListening] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const recRef = useRef<Recognition | null>(null)
  const finalRef = useRef("")
  const textRef = useRef("")
  const callbacks = useRef({ onText, onFinal })
  useLayoutEffect(() => {
    callbacks.current = { onText, onFinal }
  })

  const stop = useCallback(() => recRef.current?.stop(), [])

  const start = useCallback(() => {
    const Ctor = recognitionCtor()
    if (!Ctor) return
    setError(null)
    finalRef.current = ""
    textRef.current = ""
    const rec = new Ctor()
    rec.lang = "en-US"
    rec.continuous = false
    rec.interimResults = true
    rec.onresult = (e) => {
      let interim = ""
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i]
        if (r.isFinal) finalRef.current += r[0].transcript
        else interim += r[0].transcript
      }
      textRef.current = (finalRef.current + interim).trim()
      callbacks.current.onText(textRef.current)
    }
    rec.onerror = (e) => {
      if (e.error !== "aborted") setError(RECOGNITION_ERRORS[e.error] ?? `Voice input failed (${e.error}).`)
    }
    rec.onend = () => {
      setListening(false)
      recRef.current = null
      if (textRef.current) callbacks.current.onFinal(textRef.current)
    }
    recRef.current = rec
    rec.start()
    setListening(true)
  }, [])

  useEffect(() => () => recRef.current?.abort(), [])

  return { listening, error, start, stop, clearError: () => setError(null) }
}

/** Markdown -> plain sentences for reading aloud (tables read row by row). */
export function markdownToSpeech(md: string): string {
  return md
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/^[ \t]*\|?[ \t]*:?-{2,}.*$/gm, "") // table separator rows
    .replace(/^[ \t]*\|(.*)\|[ \t]*$/gm, (_, row: string) => row.split("|").map((c) => c.trim()).filter(Boolean).join(", ") + ".")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^#{1,6}\s+(.*)$/gm, "$1.")
    .replace(/^[ \t]*[-*+][ \t]+/gm, "")
    .replace(/^[ \t]*\d+\.[ \t]+/gm, "")
    .replace(/(\*\*|__|\*|_|`|~~)/g, "")
    .replace(/\$\\(ge|le)\$/g, (_, op: string) => (op === "ge" ? "at least" : "at most"))
    .replace(/≥/g, " at least ")
    .replace(/≤/g, " at most ")
    .replace(/°F/g, " degrees")
    .replace(/^---+$/gm, "")
    .replace(/([^.,:;!?\s])[ \t]*\n/g, "$1.\n") // a line break is a pause
    .replace(/\n+/g, " ")
    .replace(/\s+([.,])/g, "$1")
    .replace(/\.(\s*\.)+/g, ".")
    .replace(/\s{2,}/g, " ")
    .trim()
}

/** Read text aloud; only one message speaks at a time. */
export function useSpeechSynthesis() {
  const [speakingId, setSpeakingId] = useState<string | null>(null)

  const stop = useCallback(() => {
    if (speechOutputSupported()) window.speechSynthesis.cancel()
    setSpeakingId(null)
  }, [])

  const speak = useCallback((id: string, markdown: string) => {
    if (!speechOutputSupported()) return
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(markdownToSpeech(markdown))
    utterance.lang = "en-US"
    utterance.rate = 1.05
    utterance.onend = () => setSpeakingId((cur) => (cur === id ? null : cur))
    utterance.onerror = () => setSpeakingId((cur) => (cur === id ? null : cur))
    setSpeakingId(id)
    window.speechSynthesis.speak(utterance)
  }, [])

  useEffect(() => () => {
    if (speechOutputSupported()) window.speechSynthesis.cancel()
  }, [])

  return { speakingId, speak, stop }
}
