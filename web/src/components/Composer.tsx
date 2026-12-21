import { useEffect, useRef, useState } from "react"
import { ArrowUp, Mic, MicOff, Square } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { speechInputSupported, useSpeechRecognition } from "@/lib/speech"
import { cn } from "@/lib/utils"

interface Props {
  disabled: boolean
  onSend: (text: string, viaVoice: boolean) => void
}

const MAX_CHARS = 8000

export function Composer({ disabled, onSend }: Props) {
  const [text, setText] = useState("")
  const [fromVoice, setFromVoice] = useState(false)
  const ref = useRef<HTMLTextAreaElement>(null)
  const voice = useSpeechRecognition(
    (t) => {
      setText(t)
      setFromVoice(true)
    },
    (t) => {
      // Send automatically when the user stops talking, so voice works hands-free
      if (!disabled && t.trim()) {
        onSend(t.trim(), true)
        setText("")
        setFromVoice(false)
      }
    },
  )
  const voiceSupported = speechInputSupported()

  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = "auto"
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`
  }, [text])

  const send = () => {
    const t = text.trim()
    if (!t || disabled) return
    onSend(t, fromVoice)
    setText("")
    setFromVoice(false)
  }

  return (
    <div className="space-y-2">
      {voice.error && (
        <div className="flex items-center justify-between rounded-md border border-red-200 bg-red-50 px-3 py-1.5 text-xs text-red-800">
          {voice.error}
          <button className="ml-3 underline" onClick={voice.clearError}>
            Dismiss
          </button>
        </div>
      )}
      <div
        className={cn(
          "flex items-end gap-2 rounded-2xl border bg-background p-2 shadow-sm transition-shadow focus-within:shadow-md focus-within:ring-2 focus-within:ring-sky-500/20",
          voice.listening && "ring-2 ring-red-400/40",
        )}
      >
        <Textarea
          ref={ref}
          value={text}
          maxLength={MAX_CHARS}
          rows={1}
          placeholder={voice.listening ? "Listening… speak your question" : "Ask about hub weather risk…"}
          className="max-h-[180px] min-h-9 resize-none border-0 bg-transparent px-2 py-2 text-sm shadow-none focus-visible:ring-0"
          onChange={(e) => {
            setText(e.target.value)
            setFromVoice(false)
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              send()
            }
          }}
        />

        <Tooltip>
          <TooltipTrigger asChild>
            <span>
              <Button
                type="button"
                variant={voice.listening ? "destructive" : "ghost"}
                size="icon-lg"
                className={cn("rounded-xl", voice.listening && "animate-pulse")}
                disabled={!voiceSupported || disabled}
                onClick={voice.listening ? voice.stop : voice.start}
                aria-label={voice.listening ? "Stop listening" : "Ask by voice"}
              >
                {!voiceSupported ? <MicOff /> : voice.listening ? <Square className="fill-current" /> : <Mic />}
              </Button>
            </span>
          </TooltipTrigger>
          <TooltipContent>
            {voiceSupported
              ? voice.listening
                ? "Stop listening"
                : "Ask by voice (the answer is read aloud)"
              : "Voice input is not supported in this browser. Use Chrome, Edge or Safari."}
          </TooltipContent>
        </Tooltip>

        <Button
          type="button"
          size="icon-lg"
          className="rounded-xl bg-sky-600 hover:bg-sky-700"
          disabled={disabled || !text.trim()}
          onClick={send}
          aria-label="Send"
        >
          <ArrowUp />
        </Button>
      </div>
      {!voiceSupported && (
        <p className="px-1 text-[11px] text-muted-foreground">
          Voice input isn't available in this browser (for example Firefox). Use Chrome, Edge or Safari to ask by
          voice. Reading answers aloud still works.
        </p>
      )}
    </div>
  )
}
