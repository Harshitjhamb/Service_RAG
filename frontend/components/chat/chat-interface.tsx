'use client'

import { useState, useRef, useEffect } from 'react'
import { flushSync } from 'react-dom'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { BookIcon } from '@/components/book-cover'
import { ContentsSheet } from '@/components/documents/contents-sheet'
import { PageStrip } from '@/components/page-strip'
import { Markdown } from './markdown'
import { ChatMessage, type Message } from './message'
import { NewChat, NoDocuments } from './new-chat'
import { PageReader, type Reading } from './page-reader'
import { ArrowUp, BookOpen, Loader2 } from 'lucide-react'
import { findSection, useOutline } from '@/hooks/use-outline'
import { cn, parseUtc, truncate, withoutPdf } from '@/lib/utils'
import {
  documentsApi,
  conversationsApi,
  type Document,
  type Message as SavedMessage,
  type Section,
} from '@/lib/api'
import { useWebSocket, type QueryErrorEvent } from '@/lib/websocket'
import toast from 'react-hot-toast'

const MAX_INPUT_HEIGHT = 160 // px, then the question box scrolls
const NEAR_BOTTOM = 120 // px, within which the chat follows an answer being written

const fromSaved = (saved: SavedMessage): Message => ({
  id: saved.id.toString(),
  role: saved.role,
  content: saved.content,
  timestamp: parseUtc(saved.created_at),
  cost: saved.cost ?? undefined,
  cached: saved.metadata?.cached,
  citations: saved.metadata?.citations,
})

interface ChatInterfaceProps {
  conversationId: number | null // null starts a new chat, saved with its first question
  selectedDocument: string | null // the document a new chat starts with
  draft: string // a question to start with, not sent yet
  onOtherDocument: (docId: string) => void // a saved chat keeps its document, so this starts a new one
  onConversationCreated: (id: number) => void
  onQuestionSaved: () => void
  onNavigateToDocuments: () => void
}

/** One chat. Give it a new key to switch to another one. */
export function ChatInterface({
  conversationId,
  selectedDocument,
  draft,
  onOtherDocument,
  onConversationCreated,
  onQuestionSaved,
  onNavigateToDocuments,
}: ChatInterfaceProps) {
  const [messages, setMessages] = useState<Message[]>([])
  const [loadingChat, setLoadingChat] = useState(conversationId !== null)
  const [input, setInput] = useState(draft)
  const [isLoading, setIsLoading] = useState(false)
  const [documents, setDocuments] = useState<Document[]>([])
  const [selectedDocId, setSelectedDocId] = useState<string>('')
  const [loadingDocs, setLoadingDocs] = useState(true)
  const [streamedThinking, setStreamedThinking] = useState<string>('')
  const [streamedNodes, setStreamedNodes] = useState<string[]>([])
  const [streamedAnswer, setStreamedAnswer] = useState<string>('')
  const [isContentsOpen, setIsContentsOpen] = useState(false)
  const [shownSection, setShownSection] = useState<string | null>(null) // the contents open at this one
  const [reading, setReading] = useState<Reading | null>(null) // the pages open beside the chat
  const readFromRef = useRef<HTMLElement | null>(null) // what opened them
  const outline = useOutline(selectedDocId ? parseInt(selectedDocId) : null)

  // A ref, because answers can arrive for a chat that was open before this one
  const conversationRef = useRef(conversationId)
  const onQuestionSavedRef = useRef(onQuestionSaved)
  onQuestionSavedRef.current = onQuestionSaved
  const scrollRef = useRef<HTMLDivElement>(null)
  const isFollowingRef = useRef(true) // stays at the end of the chat, until the reader scrolls up
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // WebSocket connection
  const { isConnected, connectionStatus, sendQuery, on, off } = useWebSocket()

  useEffect(() => {
    if (isFollowingRef.current) scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight })
  }, [messages, streamedThinking, streamedNodes, streamedAnswer])

  const handleScroll = ({ currentTarget: area }: React.UIEvent) => {
    isFollowingRef.current = area.scrollHeight - area.scrollTop - area.clientHeight < NEAR_BOTTOM
  }

  // Let the question box grow with its text
  useEffect(() => {
    const box = inputRef.current
    if (!box) return
    box.style.height = 'auto'
    box.style.height = `${Math.min(box.scrollHeight, MAX_INPUT_HEIGHT)}px`
  }, [input])

  // A draft waits for the rest of the question
  useEffect(() => {
    if (draft && selectedDocId) inputRef.current?.focus()
  }, [draft, selectedDocId])

  // Load the documents and the saved messages on mount
  useEffect(() => {
    load()
  }, [])

  // Setup WebSocket event listeners for real-time streaming
  useEffect(() => {
    const isThisChat = (data: { conversation_id: number }) => data.conversation_id === conversationRef.current

    const handleThinkingStream = (data: any) => {
      if (!isThisChat(data)) return
      setStreamedThinking((prev) => prev + data.chunk)
    }

    const handleNodes = (data: any) => {
      if (!isThisChat(data)) return
      setStreamedNodes(data.node_list)
    }

    const handleAnswerStream = (data: any) => {
      if (!isThisChat(data)) return
      setStreamedAnswer((prev) => prev + data.chunk)
    }

    const handleAnswerComplete = (data: any) => {
      if (!isThisChat(data)) return

      const assistantMessage: Message = {
        id: (data.message_id ?? Date.now() + 1).toString(),
        role: 'assistant',
        content: data.answer,
        timestamp: new Date(),
        cost: data.cost,
        cached: data.cached,
        citations: data.citations,
      }

      // A chat reopened while it was being answered has already loaded this message
      setMessages((prev) => (
        prev.some((message) => message.id === assistantMessage.id) ? prev : [...prev, assistantMessage]
      ))
      setIsLoading(false)
      if (data.message_id === null) {
        toast.error('This answer could not be saved to your chats')
      }

      // Clear streaming state
      setStreamedThinking('')
      setStreamedNodes([])
      setStreamedAnswer('')
    }

    const handleQueryError = (data: QueryErrorEvent) => {
      if (!isThisChat(data)) return
      console.error('Query error:', data)

      const errorMessage: Message = {
        id: (Date.now() + 1).toString(),
        role: 'system',
        content: data.message,
        timestamp: new Date(),
      }

      setMessages((prev) => [...prev, errorMessage])
      setIsLoading(false)
      setStreamedThinking('')
      setStreamedNodes([])
      setStreamedAnswer('')
    }

    const handleQueryStarted = (data: any) => {
      onQuestionSavedRef.current()
      if (!isThisChat(data)) return
      // Reset streaming state
      setStreamedThinking('')
      setStreamedNodes([])
      setStreamedAnswer('')
    }

    const handleQueryCompleted = (data: any) => {
      if (isThisChat(data)) setIsLoading(false)
    }

    on('query:thinking_stream', handleThinkingStream)
    on('query:nodes', handleNodes)
    on('query:answer_stream', handleAnswerStream)
    on('query:answer_complete', handleAnswerComplete)
    on('query:error', handleQueryError)
    on('query:started', handleQueryStarted)
    on('query:completed', handleQueryCompleted)

    return () => {
      off('query:thinking_stream', handleThinkingStream)
      off('query:nodes', handleNodes)
      off('query:answer_stream', handleAnswerStream)
      off('query:answer_complete', handleAnswerComplete)
      off('query:error', handleQueryError)
      off('query:started', handleQueryStarted)
      off('query:completed', handleQueryCompleted)
    }
  }, [on, off])

  const load = async () => {
    const [docs, chat] = await Promise.all([loadDocuments(), loadChat()])
    // A saved chat keeps its own document. A new one starts with the chosen or first document.
    const wanted = chat ? chat.doc_id?.toString() : selectedDocument
    const doc = docs.find((d) => d.id.toString() === wanted) ?? (chat ? null : docs[0])
    setSelectedDocId(doc ? doc.id.toString() : '')
  }

  const loadDocuments = async (): Promise<Document[]> => {
    try {
      setLoadingDocs(true)
      // Only indexed documents can answer questions
      const docs = (await documentsApi.getAll()).filter(d => d.status === 'indexed')
      setDocuments(docs)
      return docs
    } catch (error) {
      console.error('Error loading documents:', error)
      toast.error('Failed to load documents')
      return []
    } finally {
      setLoadingDocs(false)
    }
  }

  const loadChat = async () => {
    if (conversationId === null) return null
    try {
      const chat = await conversationsApi.getById(conversationId)
      setMessages(chat.messages.map(fromSaved))
      return chat
    } catch (error) {
      console.error('Error loading chat:', error)
      toast.error('Could not open this chat')
      conversationRef.current = null // the next question starts a new chat
      return null
    } finally {
      setLoadingChat(false)
    }
  }

  const ask = async (text: string) => {
    const question = text.trim()
    if (!question || isLoading) return

    if (!selectedDocId) {
      toast.error('Please select a document first')
      return
    }

    if (!isConnected) {
      toast.error('Not connected to chat service. Please check your connection.')
      return
    }

    const documentId = parseInt(selectedDocId)
    setIsLoading(true)

    if (conversationRef.current === null) {
      try {
        const chat = await conversationsApi.create(truncate(question, 80), documentId)
        conversationRef.current = chat.id
        onConversationCreated(chat.id)
      } catch (error) {
        console.error('Error creating conversation:', error)
        toast.error('Could not start a new chat. Please try again.')
        setIsLoading(false)
        return
      }
    }

    isFollowingRef.current = true
    setMessages((prev) => [
      ...prev,
      { id: `question-${Date.now()}`, role: 'user', content: question, timestamp: new Date() },
    ])
    setInput('')

    // Send query via WebSocket
    sendQuery({
      question,
      document_id: documentId,
      conversation_id: conversationRef.current,
      use_cache: true,
      include_citations: true,
    })
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    // Enter also confirms a word while typing in some languages
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      ask(input)
    }
  }

  const chooseDocument = (docId: string) => {
    if (conversationRef.current === null) {
      setSelectedDocId(docId)
      setReading(null)
    } else if (docId !== selectedDocId) onOtherDocument(docId)
  }

  const openContents = (sectionId: string | null = null) => {
    setShownSection(sectionId)
    setIsContentsOpen(true)
  }

  const read = (next: Reading) => {
    if (!reading && document.activeElement instanceof HTMLElement) readFromRef.current = document.activeElement
    setReading(next)
  }

  // Right away, because the chat cannot get the focus while it is hidden behind the pages
  const hideReader = () => flushSync(() => setReading(null))

  const closeReader = () => {
    hideReader()
    readFromRef.current?.focus({ preventScroll: true })
  }

  const askAbout = (title: string) => {
    hideReader()
    setInput(`About "${title}": `)
    inputRef.current?.focus()
  }

  const selectedDoc = documents.find((d) => d.id.toString() === selectedDocId)
  const pages = selectedDoc?.page_count ?? 0
  const canAsk = !!selectedDocId && isConnected && !isLoading && !loadingChat
  const isNewChat = messages.length === 0 && !isLoading && !loadingChat && !loadingDocs

  return (
    <div className="flex h-full">
      <div className={cn('flex min-w-0 flex-1 flex-col', reading && 'max-sm:invisible')}>
        <header className="flex h-16 shrink-0 items-center gap-2 border-b px-4 md:px-6">
          {documents.length > 0 ? (
            <Select value={selectedDocId} onValueChange={chooseDocument}>
              <SelectTrigger
                className="-ml-2 w-auto min-w-0 max-w-lg gap-2 border-transparent bg-transparent px-2 font-medium hover:bg-accent"
                aria-label="Document to ask about"
              >
                <SelectValue placeholder="Choose a document" />
              </SelectTrigger>
              <SelectContent>
                {documents.map((doc) => (
                  <SelectItem key={doc.id} value={doc.id.toString()}>
                    <span className="flex min-w-0 items-center gap-2.5">
                      <BookIcon documentId={doc.id} />
                      <span className="truncate">{withoutPdf(doc.filename)}</span>
                    </span>
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          ) : (
            <h1 className="text-base font-semibold">Chat</h1>
          )}
          <ConnectionStatus status={connectionStatus.status} />
          {selectedDoc && (
            <Button variant="ghost" size="sm" className="shrink-0 text-muted-foreground" aria-label="Contents" title="Contents" onClick={() => openContents()}>
              <BookOpen size={16} className="md:mr-2" />
              <span className="max-md:hidden">Contents</span>
            </Button>
          )}
        </header>

        <div ref={scrollRef} className="flex-1 overflow-y-auto scrollbar-thin" onScroll={handleScroll}>
          {isNewChat && documents.length === 0 && <NoDocuments onNavigateToDocuments={onNavigateToDocuments} />}
          {isNewChat && selectedDoc && (
            <NewChat
              document={selectedDoc}
              canAsk={canAsk}
              onAsk={ask}
            />
          )}
          {!isNewChat && (
            <div className="mx-auto max-w-2xl px-4 py-10 md:px-6">
              {loadingChat && <p className="text-sm text-muted-foreground">Loading chat...</p>}
              {messages.map((message) => (
                <ChatMessage
                  key={message.id}
                  message={message}
                  pages={pages}
                  onRead={selectedDoc && read}
                />
              ))}
              {isLoading && (
                <AnswerInProgress
                  pages={pages}
                  sections={streamedNodes.flatMap((id) => findSection(outline.sections ?? [], id).slice(-1))}
                  sectionCount={streamedNodes.length}
                  thinking={streamedThinking}
                  answer={streamedAnswer}
                />
              )}
            </div>
          )}
        </div>

        <div className="shrink-0 px-4 pb-4 md:px-6">
          <div className="mx-auto max-w-2xl">
            <div className="flex items-end gap-2 rounded-xl border border-input bg-card p-2 shadow-sm transition-shadow focus-within:border-ring focus-within:shadow-md focus-within:ring-1 focus-within:ring-ring">
              <textarea
                ref={inputRef}
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                aria-label="Your question"
                placeholder={selectedDocId ? 'Ask about this document' : 'Choose a document first'}
                disabled={!selectedDocId || loadingChat}
                className="flex-1 resize-none border-0 bg-transparent px-2 py-1.5 leading-6 placeholder:text-muted-foreground focus:outline-none focus:ring-0 disabled:cursor-not-allowed scrollbar-thin"
              />
              <Button
                size="icon"
                className="h-9 w-9 shrink-0"
                aria-label="Send"
                title="Send"
                disabled={!input.trim() || !canAsk}
                onClick={() => ask(input)}
              >
                {isLoading ? <Loader2 size={18} className="animate-spin" /> : <ArrowUp size={18} />}
              </Button>
            </div>
            <p className="mt-2 text-center text-xs text-muted-foreground max-md:hidden">
              Enter to send, Shift+Enter for a new line
            </p>
          </div>
        </div>
      </div>

      {selectedDoc && reading && (
        <PageReader
          document={selectedDoc}
          reading={reading}
          sections={outline.sections ?? []}
          onShowContents={(sectionId) => openContents(sectionId ?? null)}
          onClose={closeReader}
        />
      )}
      {selectedDoc && (
        <ContentsSheet
          open={isContentsOpen}
          onOpenChange={setIsContentsOpen}
          document={selectedDoc}
          outline={outline}
          shownSection={shownSection}
          onAsk={askAbout}
          onRead={({ id, start, end }) => read({ start, end, ranges: [{ id, start, end }] })}
        />
      )}
    </div>
  )
}

/** Visible only while there is a problem */
function ConnectionStatus({ status }: { status: 'connected' | 'disconnected' | 'error' }) {
  return (
    <p role="status" className="ml-auto shrink-0 text-xs text-muted-foreground">
      {status === 'connected' && <span className="sr-only">Connected</span>}
      {status === 'disconnected' && 'Connecting...'}
      {status === 'error' && <span className="text-destructive">Not connected. Reload the page.</span>}
    </p>
  )
}

interface AnswerInProgressProps {
  pages: number
  sections: Section[] // the ones being read
  sectionCount: number // known even if the outline did not load
  thinking: string
  answer: string
}

/** The three steps of an answer: find the sections, read them, write */
function AnswerInProgress({ pages, sections, sectionCount, thinking, answer }: AnswerInProgressProps) {
  const reading = `Reading ${sectionCount} ${sectionCount === 1 ? 'section' : 'sections'}...`
  return (
    <div className="rise mt-4">
      <PageStrip pages={pages} ranges={sections} isSearching={sectionCount === 0} isNew className="mb-6" />
      {answer ? <Markdown isWriting>{answer}</Markdown> : (
        <>
          <p role="status" className="text-sm font-medium">
            {sectionCount ? reading : 'Finding the right sections...'}
          </p>
          {thinking && <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{thinking}</p>}
        </>
      )}
    </div>
  )
}
