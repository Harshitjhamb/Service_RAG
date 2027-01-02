'use client'

import { useState } from 'react'
import { AlertCircle } from 'lucide-react'
import { PageStrip } from '@/components/page-strip'
import type { Citation } from '@/lib/api'
import { cn, formatPages, formatTime } from '@/lib/utils'
import type { Reading } from './page-reader'
import { CopyButton } from './copy-button'
import { Markdown, OpenPages } from './markdown'

const MAX_SOURCES = 5 // shown before "Show more"
const LONG_QUESTION = 140 // characters, from which a question is set smaller

export interface Message {
  id: string
  role: 'user' | 'assistant' | 'system' // system is an error
  content: string
  timestamp: Date
  cost?: number
  cached?: boolean
  citations?: Citation[]
}

interface ChatMessageProps {
  message: Message
  pages?: number // in the document the chat is about
  onRead?: (reading: Reading) => void // opens pages of the document
}

export function ChatMessage({ message, pages, onRead }: ChatMessageProps) {
  if (message.role === 'user') return <Question message={message} />
  if (message.role === 'assistant') return <Answer message={message} pages={pages} onRead={onRead} />
  return (
    <div role="alert" className="rise mt-5 flex gap-3 rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm">
      <AlertCircle size={18} className="shrink-0 text-destructive" />
      <p className="min-w-0 break-words">{message.content}</p>
    </div>
  )
}

/** A question is the heading of its answer */
function Question({ message }: { message: Message }) {
  const isLong = message.content.length > LONG_QUESTION
  return (
    <h2
      className={cn(
        'rise mt-12 whitespace-pre-wrap break-words border-t pt-10 font-serif font-semibold first:mt-0 first:border-0 first:pt-0',
        isLong ? 'text-lg leading-relaxed' : 'text-2xl leading-snug',
      )}
      title={formatTime(message.timestamp)}
    >
      {message.content}
    </h2>
  )
}

function Answer({ message, pages = 0, onRead }: ChatMessageProps) {
  const [activeId, setActiveId] = useState<string | null>(null)
  const citations = message.citations ?? []
  const ranges = citations.map(toRange)
  const open = onRead && ((start: number, end: number) => {
    onRead({ start, end: Math.max(start, end), answer: message.content, ranges })
  })

  return (
    <div className="mt-4">
      {citations.length > 0 && <PageStrip pages={pages} ranges={ranges} activeId={activeId} className="mb-6" />}
      <OpenPages.Provider value={open ? { pages, open } : null}>
        <Markdown>{message.content}</Markdown>
      </OpenPages.Provider>
      <Sources citations={citations} onHover={setActiveId} onOpen={open} />
      <div className="mt-3 flex items-center gap-2 text-xs text-muted-foreground">
        <CopyButton text={message.content} label="Copy answer" className="-ml-1.5" />
        <span>{formatTime(message.timestamp)}</span>
        {message.cached ? <span>· Saved answer, no cost</span> : !!message.cost && <span>· ${message.cost.toFixed(3)}</span>}
      </div>
    </div>
  )
}

const toRange = ({ node_id, start_page, end_page }: Citation) => ({ id: node_id, start: start_page, end: end_page })

interface SourcesProps {
  citations: Citation[]
  onHover: (id: string | null) => void
  onOpen?: (start: number, end: number) => void
}

/** The sections and pages an answer came from, set like a table of contents */
function Sources({ citations, onHover, onOpen }: SourcesProps) {
  const [showAll, setShowAll] = useState(false)
  if (citations.length === 0) return null

  const visible = showAll ? citations : citations.slice(0, MAX_SOURCES)
  return (
    <div className="mt-8">
      <h3 className="mb-1 text-sm font-semibold">Sources</h3>
      <ul className="text-sm">
        {visible.map(({ node_id, section, start_page, end_page }) => (
          <li key={node_id}>
            <button
              className="group -mx-2 flex w-[calc(100%+1rem)] items-baseline gap-2 rounded-md px-2 py-1.5 text-left hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none"
              disabled={!onOpen || !(start_page > 0)} // the pages of a source can be unknown
              title="Open in the document"
              onClick={() => onOpen?.(start_page, end_page)}
              onMouseEnter={() => onHover(node_id)}
              onMouseLeave={() => onHover(null)}
              onFocus={() => onHover(node_id)}
              onBlur={() => onHover(null)}
            >
              <span className="min-w-0 break-words">{section}</span>
              <span className="leader" />
              <span className="shrink-0 tabular-nums text-muted-foreground group-hover:text-foreground">
                {formatPages(start_page, end_page)}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {visible.length < citations.length && (
        <button className="py-1.5 text-sm font-medium text-primary hover:underline" onClick={() => setShowAll(true)}>
          Show {citations.length - visible.length} more
        </button>
      )}
    </div>
  )
}
