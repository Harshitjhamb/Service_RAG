'use client'

import { useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import { useAuth } from '@/components/auth/auth-gate'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { conversationsApi, type Conversation } from '@/lib/api'
import { cn, parseUtc } from '@/lib/utils'
import {
  MessageSquare,
  FileText,
  Settings,
  Search,
  Plus,
  ChevronLeft,
  ChevronRight,
  LogOut,
  Trash2,
} from 'lucide-react'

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
  const { username, logout } = useAuth()
  const [isCollapsed, setIsCollapsed] = useState(false)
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

  return (
    <aside
      className={cn(
        'flex flex-col border-r bg-background transition-all duration-300',
        isCollapsed ? 'w-16' : 'w-64'
      )}
    >
      {/* Header */}
      <div className="flex h-16 items-center justify-between border-b px-4">
        {!isCollapsed && (
          <h2 className="text-lg font-semibold">Service_RAG</h2>
        )}
        <Button
          variant="ghost"
          size="icon"
          onClick={() => setIsCollapsed(!isCollapsed)}
        >
          {isCollapsed ? <ChevronRight size={18} /> : <ChevronLeft size={18} />}
        </Button>
      </div>

      {/* New Chat Button */}
      <div className="p-4">
        <Button
          className={cn('w-full justify-start', isCollapsed && 'justify-center')}
          onClick={() => onOpenChat(null)}
        >
          <Plus size={18} className={cn(!isCollapsed && 'mr-2')} />
          {!isCollapsed && 'New Chat'}
        </Button>
      </div>

      {/* View Switcher */}
      <div className="flex gap-2 px-4 pb-4">
        <Button
          variant={currentView === 'chat' ? 'default' : 'outline'}
          size="sm"
          className={cn('flex-1', isCollapsed && 'px-0')}
          onClick={() => onViewChange('chat')}
        >
          <MessageSquare size={16} className={cn(!isCollapsed && 'mr-2')} />
          {!isCollapsed && 'Chat'}
        </Button>
        <Button
          variant={currentView === 'documents' ? 'default' : 'outline'}
          size="sm"
          className={cn('flex-1', isCollapsed && 'px-0')}
          onClick={() => onViewChange('documents')}
        >
          <FileText size={16} className={cn(!isCollapsed && 'mr-2')} />
          {!isCollapsed && 'Docs'}
        </Button>
      </div>

      {/* Search */}
      {!isCollapsed && (
        <div className="px-4 pb-4">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              placeholder="Search conversations..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="pl-9"
            />
          </div>
        </div>
      )}

      {/* Conversations List */}
      <div className="flex-1 overflow-y-auto scrollbar-thin px-4">
        {!isCollapsed && conversations && filteredConversations.length === 0 && (
          <p className="text-sm text-muted-foreground">
            {searchQuery ? 'No chats found.' : 'Your chats will appear here.'}
          </p>
        )}
        {!isCollapsed ? (
          Object.entries(groupedConversations).map(([group, convos]) => {
            if (convos.length === 0) return null
            return (
              <div key={group} className="mb-4">
                <h3 className="mb-2 text-xs font-semibold text-muted-foreground">
                  {group}
                </h3>
                <div className="space-y-1">
                  {convos.map((convo) => (
                    <div
                      key={convo.id}
                      className={cn(
                        'group flex items-center rounded-md text-sm hover:bg-accent',
                        convo.id === activeChat && 'bg-accent'
                      )}
                    >
                      <button
                        className="flex min-w-0 flex-1 items-center gap-2 px-2 py-2 text-left"
                        title={convo.title}
                        aria-current={convo.id === activeChat}
                        onClick={() => onOpenChat(convo.id)}
                      >
                        <MessageSquare size={14} className="shrink-0 text-muted-foreground" />
                        <span className="truncate font-medium">{convo.title}</span>
                      </button>
                      <button
                        className="shrink-0 p-2 text-muted-foreground opacity-0 hover:text-destructive focus-visible:opacity-100 group-hover:opacity-100"
                        aria-label={`Delete chat: ${convo.title}`}
                        onClick={() => setChatToDelete(convo)}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )
          })
        ) : (
          <div className="space-y-2">
            {filteredConversations.slice(0, 5).map((convo) => (
              <Button
                key={convo.id}
                variant="ghost"
                size="icon"
                className={cn('w-full', convo.id === activeChat && 'bg-accent')}
                title={convo.title}
                aria-label={convo.title}
                onClick={() => onOpenChat(convo.id)}
              >
                <MessageSquare size={18} />
              </Button>
            ))}
          </div>
        )}
      </div>

      {/* Bottom Actions */}
      <div className="border-t p-4">
        <Button
          variant="ghost"
          className={cn('w-full justify-start', isCollapsed && 'justify-center')}
          onClick={onSettingsClick}
        >
          <Settings size={18} className={cn(!isCollapsed && 'mr-2')} />
          {!isCollapsed && 'Settings'}
        </Button>
        <Button
          variant="ghost"
          className={cn('w-full justify-start', isCollapsed && 'justify-center')}
          title={`Logged in as ${username}`}
          aria-label="Log out"
          onClick={() => logout().catch((error) => toast.error(error.message))}
        >
          <LogOut size={18} className={cn('shrink-0', !isCollapsed && 'mr-2')} />
          {!isCollapsed && <span className="truncate">Log out ({username})</span>}
        </Button>
      </div>

      <AlertDialog open={!!chatToDelete} onOpenChange={(open) => !open && setChatToDelete(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this chat?</AlertDialogTitle>
            <AlertDialogDescription>
              &quot;{chatToDelete?.title}&quot; and its answers will be deleted. This action cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => chatToDelete && deleteChat(chatToDelete)}
              className="bg-red-500 hover:bg-red-600 focus:ring-red-500"
            >
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </aside>
  )
}