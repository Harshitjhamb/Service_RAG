'use client'

import { useState } from 'react'
import { AuthGate } from '@/components/auth/auth-gate'
import { Sidebar } from '@/components/sidebar'
import { ChatInterface } from '@/components/chat/chat-interface'
import { DocumentsPanel } from '@/components/documents/documents-panel'
import { SettingsDialog } from '@/components/settings/settings-dialog'

export default function Page() {
  return <AuthGate><Home /></AuthGate>
}

function Home() {
  const [currentView, setCurrentView] = useState<'chat' | 'documents'>('chat')
  const [selectedDocument, setSelectedDocument] = useState<string | null>(null)
  const [draft, setDraft] = useState('') // a question the next chat starts with
  const [isSettingsOpen, setIsSettingsOpen] = useState(false)
  const [activeChat, setActiveChat] = useState<number | null>(null) // null is a new, unsaved chat
  const [chatKey, setChatKey] = useState(0) // a new key gives the chat screen a fresh start
  const [chatsVersion, setChatsVersion] = useState(0) // a new number reloads the chat list

  const openChat = (id: number | null, question = '') => {
    setActiveChat(id)
    setDraft(question)
    setChatKey((key) => key + 1)
    setCurrentView('chat')
  }

  const startChat = (docId: string, question?: string) => {
    setSelectedDocument(docId)
    openChat(null, question)
  }

  return (
    <div className="flex h-dvh bg-background">
      {/* Sidebar */}
      <Sidebar
        currentView={currentView}
        onViewChange={setCurrentView}
        activeChat={activeChat}
        chatsVersion={chatsVersion}
        onOpenChat={openChat}
        onSettingsClick={() => setIsSettingsOpen(true)}
      />

      {/* Main Content Area */}
      <main className="min-w-0 flex-1 overflow-hidden">
        {currentView === 'chat' ? (
          <ChatInterface
            key={chatKey}
            conversationId={activeChat}
            selectedDocument={selectedDocument}
            draft={draft}
            onOtherDocument={startChat}
            onConversationCreated={setActiveChat}
            onQuestionSaved={() => setChatsVersion((version) => version + 1)}
            onNavigateToDocuments={() => setCurrentView('documents')}
          />
        ) : (
          <DocumentsPanel onStartChat={startChat} />
        )}
      </main>

      {/* Settings Dialog */}
      <SettingsDialog
        open={isSettingsOpen}
        onOpenChange={setIsSettingsOpen}
      />
    </div>
  )
}