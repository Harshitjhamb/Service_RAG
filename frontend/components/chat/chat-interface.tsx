'use client'

import { useState, useRef, useEffect } from 'react'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Markdown } from './markdown'
import { AssistantRow, MessageBubble, type Message } from './message-bubble'
import { ArrowUp, FileText, Loader2 } from 'lucide-react'
import { cn, parseUtc, truncate } from '@/lib/utils'
import {
  documentsApi,
  conversationsApi,
  type Document,
  type Message as SavedMessage,
} from '@/lib/api'
import { useWebSocket, type QueryErrorEvent } from '@/lib/websocket'
import toast from 'react-hot-toast'

const SUGGESTIONS = [
  'Summarise this document',
  'What are the most important points?',
  'Which topics does it cover?',
]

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
  onConversationCreated: (id: number) => void
  onQuestionSaved: () => void
  onNavigateToDocuments: () => void
}

/** One chat. Give it a new key to switch to another one. */
export function ChatInterface({
  conversationId,
  selectedDocument,
  onConversationCreated,
  onQuestionSaved,
  onNavigateToDocuments,
}: ChatInterfaceProps) {
  const [messages, setMessages] = useState<Message[]>([])
  const [loadingChat, setLoadingChat] = useState(conversationId !== null)
  const [input, setInput] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [documents, setDocuments] = useState<Document[]>([])
  const [selectedDocId, setSelectedDocId] = useState<string>('')
  const [loadingDocs, setLoadingDocs] = useState(true)
  const [streamedThinking, setStreamedThinking] = useState<string>('')
  const [streamedNodes, setStreamedNodes] = useState<string[]>([])
  const [streamedAnswer, setStreamedAnswer] = useState<string>('')

  // A ref, because answers can arrive for a chat that was open before this one
  const conversationRef = useRef(conversationId)
  const onQuestionSavedRef = useRef(onQuestionSaved)
  onQuestionSavedRef.current = onQuestionSaved
  const scrollRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // WebSocket connection
  const { isConnected, sendQuery, on, off } = useWebSocket()

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight })
  }, [messages])

  // Follow an answer being written, unless the reader has scrolled up
  useEffect(() => {
    const area = scrollRef.current
    if (area && area.scrollHeight - area.scrollTop - area.clientHeight < NEAR_BOTTOM) {
      area.scrollTo({ top: area.scrollHeight })
    }
  }, [streamedThinking, streamedNodes, streamedAnswer])

  // Let the question box grow with its text
  useEffect(() => {
    const box = inputRef.current
    if (!box) return
    box.style.height = 'auto'
    box.style.height = `${Math.min(box.scrollHeight, MAX_INPUT_HEIGHT)}px`
  }, [input])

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

  const selectedDoc = documents.find((d) => d.id.toString() === selectedDocId)
  const canAsk = !!selectedDocId && isConnected && !isLoading && !loadingChat
  const isNewChat = messages.length === 0 && !isLoading && !loadingChat && !loadingDocs

  return (
    <div className="flex h-full flex-col">
      <header className="flex h-16 shrink-0 items-center justify-between gap-4 border-b px-4 md:px-6">
        {documents.length > 0 ? (
          <Select value={selectedDocId} onValueChange={setSelectedDocId}>
            <SelectTrigger className="min-w-0 max-w-sm" aria-label="Document to ask about">
              <SelectValue placeholder="Choose a document" />
            </SelectTrigger>
            <SelectContent>
              {documents.map((doc) => (
                <SelectItem key={doc.id} value={doc.id.toString()}>
                  <span className="flex min-w-0 items-center gap-2">
                    <FileText className="h-4 w-4 shrink-0 text-muted-foreground" />
                    <span className="truncate">{doc.filename}</span>
                  </span>
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : (
          <h1 className="text-base font-semibold">Chat</h1>
        )}
        <div role="status" className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
          <span className={cn('h-2 w-2 rounded-full', isConnected ? 'bg-green-500' : 'bg-red-500')} />
          <span className={cn(isConnected && 'max-md:sr-only')}>{isConnected ? 'Connected' : 'Disconnected'}</span>
        </div>
      </header>

      <div ref={scrollRef} className="flex-1 overflow-y-auto scrollbar-thin">
        {isNewChat ? (
          <NewChat
            documentName={selectedDoc?.filename}
            hasDocuments={documents.length > 0}
            canAsk={canAsk}
            onAsk={ask}
            onNavigateToDocuments={onNavigateToDocuments}
          />
        ) : (
          <div className="mx-auto max-w-3xl space-y-8 px-4 py-8 md:px-6">
            {loadingChat && <p className="text-sm text-muted-foreground">Loading chat...</p>}
            {messages.map((message) => (
              <MessageBubble key={message.id} message={message} />
            ))}
            {isLoading && (
              <AnswerInProgress thinking={streamedThinking} sectionCount={streamedNodes.length} answer={streamedAnswer} />
            )}
          </div>
        )}
      </div>

      <div className="shrink-0 px-4 pb-4 md:px-6">
        <div className="mx-auto max-w-3xl">
          <div className="flex items-end gap-2 rounded-xl border border-input bg-card p-2 shadow-sm focus-within:border-ring focus-within:ring-1 focus-within:ring-ring">
            <textarea
              ref={inputRef}
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              aria-label="Your question"
              placeholder={selectedDocId ? 'Ask about this document' : 'Choose a document first'}
              disabled={!selectedDocId || loadingChat}
              className="flex-1 resize-none border-0 bg-transparent px-2 py-1.5 text-sm leading-6 placeholder:text-muted-foreground focus:outline-none focus:ring-0 disabled:cursor-not-allowed scrollbar-thin"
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
  )
}

interface NewChatProps {
  documentName?: string
  hasDocuments: boolean
  canAsk: boolean
  onAsk: (question: string) => void
  onNavigateToDocuments: () => void
}

/** What a chat shows before its first question */
function NewChat({ documentName, hasDocuments, canAsk, onAsk, onNavigateToDocuments }: NewChatProps) {
  return (
    <div className="mx-auto flex min-h-full max-w-xl flex-col items-center justify-center px-4 py-8 text-center">
      <h2 className="text-2xl font-semibold tracking-tight">
        {hasDocuments ? 'What would you like to know?' : 'Add a document to start'}
      </h2>
      <p className="mt-2 max-w-full break-words text-sm text-muted-foreground">
        {!hasDocuments && 'Upload a PDF and generate its tree. Then you can ask questions about it here.'}
        {hasDocuments && (documentName
          ? <>Answers come from <span className="font-medium text-foreground">{documentName}</span>, with the pages they are based on.</>
          : 'Choose a document above first.')}
      </p>
      {hasDocuments ? (
        <div className="mt-6 flex flex-wrap justify-center gap-2">
          {SUGGESTIONS.map((question) => (
            <Button key={question} variant="outline" size="sm" disabled={!canAsk} onClick={() => onAsk(question)}>
              {question}
            </Button>
          ))}
        </div>
      ) : (
        <Button className="mt-6" onClick={onNavigateToDocuments}>Go to documents</Button>
      )}
    </div>
  )
}

interface AnswerInProgressProps {
  thinking: string
  sectionCount: number
  answer: string
}

/** The three steps of an answer: find the sections, read them, write */
function AnswerInProgress({ thinking, sectionCount, answer }: AnswerInProgressProps) {
  const reading = `Reading ${sectionCount} ${sectionCount === 1 ? 'section' : 'sections'}...`
  return (
    <AssistantRow>
      {answer ? <Markdown>{answer}</Markdown> : (
        <>
          <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 size={14} className="animate-spin" />
            {sectionCount ? reading : 'Finding the right sections...'}
          </p>
          {thinking && <p className="mt-2 border-l-2 pl-3 text-sm text-muted-foreground">{thinking}</p>}
        </>
      )}
    </AssistantRow>
  )
}
