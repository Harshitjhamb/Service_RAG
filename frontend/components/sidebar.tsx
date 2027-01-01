'use client'

import { useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import { useAuth } from '@/components/auth/auth-gate'
import { BookIcon } from '@/components/book-cover'
import { Brand } from '@/components/brand'
import { ThemeToggle } from '@/components/theme-toggle'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Input } from '@/components/ui/input'
import { conversationsApi, type Conversation } from '@/lib/api'
import { cn, parseUtc } from '@/lib/utils'
import {
  MessageSquare,
  FileText,
  Settings,
  Search,
  Plus,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Trash2,
} from 'lucide-react'

const isSmallScreen = () => window.innerWidth < 768

const VIEWS = [
  { id: 'chat', label: 'Chat', Icon: MessageSquare },
  { id: 'documents', label: 'Documents', Icon: FileText },
] as const

interface SidebarProps {
  currentView: 'chat' | 'documents'
  onViewChange: (view: 'chat' | 'documents') => void
  activeChat: number | null
  chatsVersion: number
  onOpenChat: (id: number | null) => void
  onSettingsClick: () => void
}

export function Sidebar({
  currentView,
  onViewChange,
  activeChat,
  chatsVersion,
  onOpenChat,
  onSettingsClick,
}: SidebarProps) {
  const { user, askToLogOut } = useAuth()
  const [isCollapsed, setIsCollapsed] = useState(isSmallScreen)
  const [searchQuery, setSearchQuery] = useState('')
  const [conversations, setConversations] = useState<Conversation[] | null>(null)
  const [chatToDelete, setChatToDelete] = useState<Conversation | null>(null)

  useEffect(() => {
    let isCurrent = true
    conversationsApi.getAll()
      .then((loaded) => isCurrent && setConversations(loaded))
      .catch((error) => isCurrent && toast.error(error.message))
    return () => {
      isCurrent = false
    }
  }, [chatsVersion])

  const deleteChat = async (chat: Conversation) => {
    try {
      await conversationsApi.delete(chat.id)
      setConversations((current) => current && current.filter((other) => other.id !== chat.id))
      if (chat.id === activeChat) onOpenChat(null)
      toast.success('Chat deleted')
    } catch {
      toast.error('Could not delete the chat')
    }
  }

  const groupConversationsByDate = (convos: Conversation[]) => {
    const today = new Date()
    const yesterday = new Date(today)
    yesterday.setDate(yesterday.getDate() - 1)
    const lastWeek = new Date(today)
    lastWeek.setDate(lastWeek.getDate() - 7)

    const groups: { [key: string]: Conversation[] } = {
      Today: [],
      Yesterday: [],
      'Last 7 Days': [],
      Older: [],
    }

    convos.forEach((convo) => {
      const convoDate = parseUtc(convo.updated_at)
      if (convoDate.toDateString() === today.toDateString()) {
        groups['Today'].push(convo)
      } else if (convoDate.toDateString() === yesterday.toDateString()) {
        groups['Yesterday'].push(convo)
      } else if (convoDate > lastWeek) {
        groups['Last 7 Days'].push(convo)
      } else {
        groups['Older'].push(convo)
      }
    })

    return groups
  }

  const filteredConversations = (conversations ?? []).filter((convo) =>
    convo.title.toLowerCase().includes(searchQuery.toLowerCase())
  )

  const groupedConversations = groupConversationsByDate(filteredConversations)

  /** On a small screen the open sidebar covers the page, so close it after a choice */
  const choose = (action: () => void) => {
    action()
    if (isSmallScreen()) setIsCollapsed(true)
  }

  const row = cn('w-full', isCollapsed ? 'px-0' : 'justify-start px-3') // a full-width button
  const label = cn('ml-3 truncate', isCollapsed && 'hidden')
  const footerButton = 'h-9 w-9 shrink-0 text-muted-foreground'

  return (
    <>
      {!isCollapsed && (
        <div className="fixed inset-0 z-30 bg-black/50 md:hidden" onClick={() => setIsCollapsed(true)} />
      )}
      <aside
        className={cn(
          'flex shrink-0 flex-col border-r bg-sidebar',
          isCollapsed ? 'w-16' : 'w-72 max-md:fixed max-md:inset-y-0 max-md:left-0 max-md:z-40 max-md:shadow-xl'
        )}
      >
        <div className={cn('flex h-16 shrink-0 items-center px-3', isCollapsed ? 'justify-center' : 'justify-between')}>
          {!isCollapsed && <Brand />}
          <Button
            variant="ghost"
            size="icon"
            className="text-muted-foreground"
            aria-label={isCollapsed ? 'Open sidebar' : 'Close sidebar'}
            title={isCollapsed ? 'Open sidebar' : 'Close sidebar'}
            onClick={() => setIsCollapsed(!isCollapsed)}
          >
            {isCollapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </Button>
        </div>

        <div className="space-y-1 px-3 pb-3">
          <Button
            className={cn(row, 'mb-2')}
            aria-label="New chat"
            title="New chat"
            onClick={() => choose(() => onOpenChat(null))}
          >
            <Plus size={18} className="shrink-0" />
            <span className={label}>New chat</span>
          </Button>
          {VIEWS.map(({ id, label: name, Icon }) => (
            <Button
              key={id}
              variant="ghost"
              className={cn(row, currentView === id ? 'bg-accent' : 'text-muted-foreground')}
              aria-label={name}
              aria-current={currentView === id ? 'page' : undefined}
              title={name}
              onClick={() => choose(() => onViewChange(id))}
            >
              <Icon size={18} className={cn('shrink-0', currentView === id && 'text-primary')} />
              <span className={label}>{name}</span>
            </Button>
          ))}
        </div>

        {/* Saved chats */}
        <div className={cn('flex min-h-0 flex-1 flex-col border-t pt-3', isCollapsed && 'invisible')}>
          <div className="relative mx-3 mb-3">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              placeholder="Search chats"
              aria-label="Search chats"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="h-9 bg-card pl-9"
            />
          </div>
          <div className="flex-1 overflow-y-auto px-3 scrollbar-thin">
            {conversations && filteredConversations.length === 0 && (
              <p className="px-3 text-sm text-muted-foreground">
                {searchQuery ? 'No chats found.' : 'Your chats will appear here.'}
              </p>
            )}
            {Object.entries(groupedConversations).map(([group, convos]) => convos.length > 0 && (
              <section key={group} className="mb-4">
                <h3 className="mb-1 px-3 text-xs font-medium text-muted-foreground">{group}</h3>
                {convos.map((convo) => {
                  const isOpen = currentView === 'chat' && convo.id === activeChat
                  return (
                    <div
                      key={convo.id}
                      className={cn('group flex items-center rounded-md text-sm hover:bg-accent', isOpen && 'bg-accent font-medium')}
                    >
                      <button
                        className="flex min-w-0 flex-1 items-center gap-2.5 rounded-md py-2 pl-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        title={convo.title}
                        aria-current={isOpen}
                        onClick={() => choose(() => onOpenChat(convo.id))}
                      >
                        {convo.doc_id !== null && <BookIcon documentId={convo.doc_id} className="h-4 w-3" />}
                        <span className="truncate">{convo.title}</span>
                      </button>
                      <button
                        className="shrink-0 rounded-md p-2 text-muted-foreground hover:text-destructive focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring group-hover:opacity-100 md:opacity-0"
                        aria-label={`Delete chat: ${convo.title}`}
                        title="Delete chat"
                        onClick={() => setChatToDelete(convo)}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  )
                })}
              </section>
            ))}
          </div>
        </div>

        <div className={cn('flex shrink-0 items-center gap-1 border-t p-3', isCollapsed && 'flex-col')}>
          {!isCollapsed && (
            <>
              <span aria-hidden className="ml-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary text-sm font-semibold uppercase text-primary-foreground">
                {user.username[0]}
              </span>
              <span className="ml-1.5 min-w-0 flex-1 truncate text-sm font-medium" title={`Logged in as ${user.username}`}>
                {user.username}
              </span>
            </>
          )}
          <ThemeToggle size="icon" className={footerButton} />
          <Button
            variant="ghost"
            size="icon"
            className={footerButton}
            aria-label="Settings"
            title="Settings"
            onClick={() => choose(onSettingsClick)}
          >
            <Settings size={18} />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            className={footerButton}
            aria-label={`Log out (${user.username})`}
            title="Log out"
            onClick={askToLogOut}
          >
            <LogOut size={18} />
          </Button>
        </div>
      </aside>

      <ConfirmDialog
        open={!!chatToDelete}
        title="Delete this chat?"
        description={<>&quot;{chatToDelete?.title}&quot; and its answers will be deleted. This cannot be undone.</>}
        action="Delete"
        isDestructive
        onConfirm={() => chatToDelete && deleteChat(chatToDelete)}
        onClose={() => setChatToDelete(null)}
      />
    </>
  )
}
