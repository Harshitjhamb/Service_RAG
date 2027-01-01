'use client'

import { useState } from 'react'
import { AlertCircle, BookOpen, Library } from 'lucide-react'
import { CopyButton } from './copy-button'
import { Markdown } from './markdown'
import type { Citation } from '@/lib/api'
import { formatTime } from '@/lib/utils'

const MAX_SOURCES = 4 // shown before "Show more"

export interface Message {
  id: string
  role: 'user' | 'assistant' | 'system' // system is an error
  content: string
  timestamp: Date
  cost?: number
  cached?: boolean
  citations?: Citation[]
}

export function MessageBubble({ message }: { message: Message }) {
  if (message.role === 'user') {
    return (
      <div className="message-fade-in flex justify-end">
        <div
          className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-sm leading-relaxed text-primary-foreground"
          title={formatTime(message.timestamp)}
        >
          {message.content}
        </div>
      </div>
    )
  }
  if (message.role === 'system') {
    return (
      <div role="alert" className="message-fade-in flex gap-3 rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm">
        <AlertCircle size={18} className="shrink-0 text-destructive" />
        <p className="min-w-0 break-words">{message.content}</p>
      </div>
    )
  }
  return (
    <AssistantRow>
      <Markdown>{message.content}</Markdown>
      <Sources citations={message.citations ?? []} />
      <div className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
        <CopyButton text={message.content} label="Copy answer" className="-ml-1.5" />
        <span>{formatTime(message.timestamp)}</span>
        {message.cached ? <span>· Saved answer, no cost</span> : !!message.cost && <span>· ${message.cost.toFixed(3)}</span>}
      </div>
    </AssistantRow>
  )
}

/** The assistant's side of the chat, for finished answers and for one being written */
export function AssistantRow({ children }: { children: React.ReactNode }) {
  return (
    <div className="message-fade-in flex gap-3">
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
        <Library size={16} />
      </div>
      <div className="min-w-0 flex-1 pt-1">{children}</div>
    </div>
  )
}

/** The sections and pages an answer came from */
function Sources({ citations }: { citations: Citation[] }) {
  const [showAll, setShowAll] = useState(false)
  if (citations.length === 0) return null

  const visible = showAll ? citations : citations.slice(0, MAX_SOURCES)
  return (
    <div className="mt-4">
      <h4 className="mb-2 text-xs font-medium text-muted-foreground">Sources</h4>
      <ul className="flex flex-wrap gap-2">
        {visible.map(({ node_id, section, start_page, end_page }) => (
          <li key={node_id} className="flex max-w-full items-center gap-2 rounded-md border bg-card px-2.5 py-1.5 text-xs">
            <BookOpen size={12} className="shrink-0 text-primary" />
            <span className="truncate" title={section}>{section}</span>
            <span className="shrink-0 text-muted-foreground">
              {start_page === end_page ? `p. ${start_page}` : `pp. ${start_page}–${end_page}`}
            </span>
          </li>
        ))}
        {visible.length < citations.length && (
          <li>
            <button className="px-2 py-1.5 text-xs font-medium text-primary hover:underline" onClick={() => setShowAll(true)}>
              Show {citations.length - visible.length} more
            </button>
          </li>
        )}
      </ul>
    </div>
  )
}
