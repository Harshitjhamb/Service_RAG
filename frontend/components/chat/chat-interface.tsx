'use client'

import { useState, useRef, useEffect } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { MessageBubble } from './message-bubble'
import { Send, StopCircle, FileText, AlertCircle, Bot } from 'lucide-react'
import { cn, parseUtc, truncate } from '@/lib/utils'
import {
  documentsApi,
  conversationsApi,
  type Document,
  type Message as SavedMessage,
} from '@/lib/api'
import { useWebSocket, type QueryErrorEvent } from '@/lib/websocket'
import toast from 'react-hot-toast'

interface Message {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  timestamp: Date
  isStreaming?: boolean
  documentContext?: string
  cost?: number
  tokens?: number
  cached?: boolean
  citations?: Array<{
    node_id: string
    section: string
    start_page: number
    end_page: number
  }>
}

const GREETING = 'Hello! I\'m your RAG assistant powered by PageIndex. I can help you understand and query your documents using two-stage reasoning-based retrieval. Select a document above to get started!'

const fromSaved = (saved: SavedMessage): Message => ({
  id: saved.id.toString(),
  role: saved.role,
  content: saved.content,
  timestamp: parseUtc(saved.created_at),
  cost: saved.cost ?? undefined,
  tokens: saved.tokens ?? undefined,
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
  const [messages, setMessages] = useState<Message[]>(conversationId ? [] : [
    { id: 'greeting', role: 'assistant', content: GREETING, timestamp: new Date() },
  ])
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
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  // WebSocket connection
  const { isConnected, sendQuery, on, off } = useWebSocket()

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }

  useEffect(() => {
    scrollToBottom()
  }, [messages])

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
        tokens: data.tokens_used,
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

      // Show toast with cost info
      if (data.cached) {
        toast.success('Answer retrieved from cache (no cost)')
      } else {
        toast.success(`Query completed: ${data.tokens_used} tokens ($${data.cost.toFixed(4)})`)
      }
    }

    const handleQueryError = (data: QueryErrorEvent) => {
      if (!isThisChat(data)) return
      console.error('Query error:', data)

      const errorMessage: Message = {
        id: (Date.now() + 1).toString(),
        role: 'system',
        content: `Error: ${data.message}`,
        timestamp: new Date(),
      }

      setMessages((prev) => [...prev, errorMessage])
      setIsLoading(false)
      setStreamedThinking('')
      setStreamedNodes([])
      setStreamedAnswer('')
      toast.error(`Query failed: ${data.message}`)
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

  const handleDocumentChange = (value: string) => {
    setSelectedDocId(value)
    const doc = documents.find(d => d.id.toString() === value)
    if (doc) {
      toast.success(`Switched to ${doc.filename}`)
    }
  }

  const handleSend = async () => {
    if (!input.trim() || isLoading) return

    if (!selectedDocId) {
      toast.error('Please select a document first')
      return
    }

    if (!isConnected) {
      toast.error('Not connected to chat service. Please check your connection.')
      return
    }

    const question = input.trim()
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

  const handleKeyPress = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <div className="flex items-center justify-between border-b px-6 py-4">
        <div className="flex items-center gap-4 flex-1">
          <h1 className="text-xl font-semibold">Chat</h1>

          {/* Document Selector */}
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-muted-foreground" />
            {loadingDocs ? (
              <span className="text-sm text-muted-foreground">Loading...</span>
            ) : documents.length === 0 ? (
              <div className="flex items-center gap-2">
                <AlertCircle className="h-4 w-4 text-amber-500" />
                <span className="text-sm text-muted-foreground">No indexed documents</span>
                <Button variant="link" size="sm" onClick={onNavigateToDocuments} className="h-auto p-0 text-xs">
                  Index a document
                </Button>
              </div>
            ) : (
              <Select value={selectedDocId} onValueChange={handleDocumentChange}>
                <SelectTrigger className="w-[300px]">
                  <SelectValue placeholder="Select a document..." />
                </SelectTrigger>
                <SelectContent>
                  {documents.map((doc) => (
                    <SelectItem key={doc.id} value={doc.id.toString()}>
                      <div className="flex items-center gap-2">
                        <FileText className="h-4 w-4" />
                        <span className="truncate">{doc.filename}</span>
                        {doc.page_count && (
                          <span className="text-xs text-muted-foreground">
                            ({doc.page_count} pages)
                          </span>
                        )}
                      </div>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          </div>
        </div>

        <div className="flex items-center gap-3">
          {/* Connection Status */}
          <div className="flex items-center gap-2">
            <div className={cn(
              "h-2 w-2 rounded-full",
              isConnected ? "bg-green-500" : "bg-red-500"
            )} />
            <span className="text-xs text-muted-foreground">
              {isConnected ? 'Connected' : 'Disconnected'}
            </span>
          </div>
          <span className="text-sm text-muted-foreground">Model: GPT-4o</span>
        </div>
      </div>

      {/* Messages Area */}
      <div className="flex-1 overflow-y-auto p-6 scrollbar-thin">
        <div className="mx-auto max-w-4xl space-y-4">
          {loadingChat && <p className="text-sm text-muted-foreground">Loading chat...</p>}
          {messages.map((message) => (
            <MessageBubble key={message.id} message={message} />
          ))}
          {isLoading && (
            <div className="flex justify-start gap-3">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground">
                <Bot size={16} />
              </div>
              <div className="max-w-[80%] rounded-lg bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 shadow-sm px-4 py-3">
                {streamedThinking || streamedNodes.length > 0 || streamedAnswer ? (
                  <div className="space-y-3">
                    {streamedThinking && (
                      <div className="text-sm text-gray-700 dark:text-gray-300 font-mono">
                        <span className="text-blue-600 dark:text-blue-400 font-semibold">&quot;thinking&quot;:</span>{' '}
                        <span className="italic">&quot;{streamedThinking}<span className="animate-pulse">|</span>&quot;</span>
                      </div>
                    )}

                    {streamedNodes.length > 0 && (
                      <div className="text-sm text-gray-700 dark:text-gray-300 font-mono">
                        <span className="text-blue-600 dark:text-blue-400 font-semibold">&quot;node_list&quot;:</span>{' '}
                        <span>[{streamedNodes.map(n => `"${n}"`).join(', ')}]</span>
                      </div>
                    )}

                    {streamedAnswer && (
                      <div className="text-sm text-gray-700 dark:text-gray-300 prose dark:prose-invert max-w-none">
                        {streamedAnswer}<span className="animate-pulse">|</span>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="flex items-center gap-2">
                    <div className="h-2 w-2 rounded-full bg-blue-600 animate-pulse" />
                    <div className="h-2 w-2 rounded-full bg-blue-600 animate-pulse animation-delay-200" />
                    <div className="h-2 w-2 rounded-full bg-blue-600 animate-pulse animation-delay-400" />
                    <span className="ml-2 text-sm text-gray-700 dark:text-gray-300">Processing query...</span>
                  </div>
                )}
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>
      </div>

      {/* Input Area */}
      <div className="border-t px-6 py-4">
        <div className="mx-auto max-w-4xl">
          <div className="flex gap-2">
            <Input
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyPress={handleKeyPress}
              placeholder={selectedDocId ? "Ask about your document..." : "Select a document first..."}
              disabled={isLoading || loadingChat || !selectedDocId || !isConnected}
              className="flex-1"
            />
            <Button
              onClick={handleSend}
              disabled={!input.trim() || isLoading || !selectedDocId || !isConnected}
              size="icon"
            >
              <Send size={18} />
            </Button>
          </div>
          <p className="mt-2 text-xs text-muted-foreground">
            Press Enter to send, Shift+Enter for new line • PageIndex two-stage retrieval
          </p>
        </div>
      </div>
    </div>
  )
}
