import { BookOpen, MessageSquare, Trash2 } from 'lucide-react'
import { BookCover, BookIcon } from '@/components/book-cover'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import type { Document } from '@/lib/api'
import { cn, formatBytes, formatDate, parseUtc, withoutPdf } from '@/lib/utils'

interface DocumentItemProps {
  doc: Document
  isList: boolean
  progress?: number // while it is being prepared
  failure?: string // why it could not be prepared
  onPrepare: () => void
  onOpenContents: () => void
  onChat: () => void
  onDelete: () => void
}

/** One document, as a book or as a row */
export function DocumentItem(props: DocumentItemProps) {
  const { doc, isList, progress, failure, onPrepare, onOpenContents, onChat, onDelete } = props
  const isPreparing = progress !== undefined
  const isReady = doc.status === 'indexed'
  const details = [
    isList && doc.page_count && `${doc.page_count} ${doc.page_count === 1 ? 'page' : 'pages'}`,
    formatBytes(doc.size, 1),
    formatDate(parseUtc(doc.created_at)),
  ].filter(Boolean).join(' · ')

  const status = isPreparing ? (
    <>
      <p role="status" className="text-xs font-medium">Preparing{progress > 0 && `, ${Math.round(progress)}%`}</p>
      <Progress value={progress} className="h-1" aria-label={`Preparing ${doc.filename}`} />
    </>
  ) : failure && !isReady ? (
    <p role="alert" className="break-words text-xs text-destructive">Could not be prepared. {failure}</p>
  ) : (
    <p className="text-xs text-muted-foreground">{isReady ? details : 'Not prepared yet'}</p>
  )

  const buttons = (
    <>
      {isReady ? (
        <Button size="sm" className="flex-1" onClick={onChat}>
          <MessageSquare size={14} className={cn('mr-2', !isList && 'max-sm:hidden')} />
          Chat
        </Button>
      ) : (
        <Button size="sm" className="flex-1" disabled={isPreparing} onClick={onPrepare}>
          {failure ? 'Try again' : 'Prepare'}
        </Button>
      )}
      {isReady && (
        <IconButton label={`Contents of ${doc.filename}`} title="Contents" onClick={onOpenContents}>
          <BookOpen size={16} />
        </IconButton>
      )}
      <IconButton label={`Delete ${doc.filename}`} title="Delete" className="hover:text-destructive" onClick={onDelete}>
        <Trash2 size={16} />
      </IconButton>
    </>
  )

  if (isList) {
    return (
      <li className="rise flex flex-wrap items-center gap-x-4 gap-y-3 rounded-md border bg-card p-3">
        <BookIcon documentId={doc.id} className="h-10 w-7" />
        <div className="min-w-0 flex-1 basis-40 space-y-1">
          <p className="truncate text-sm font-medium" title={doc.filename}>{withoutPdf(doc.filename)}</p>
          {status}
        </div>
        <div className="flex items-center gap-1 max-sm:w-full">{buttons}</div>
      </li>
    )
  }
  return (
    <li className="book-item rise flex flex-col gap-3">
      <BookCover documentId={doc.id} filename={doc.filename} pages={doc.page_count} isBusy={isPreparing} />
      <div className="space-y-1.5">{status}</div>
      <div className="mt-auto flex items-center gap-1">{buttons}</div>
    </li>
  )
}

interface IconButtonProps {
  label: string
  title: string
  className?: string
  onClick: () => void
  children: React.ReactNode
}

function IconButton({ label, title, className, onClick, children }: IconButtonProps) {
  return (
    <Button
      size="sm"
      variant="ghost"
      className={cn('shrink-0 px-2.5 text-muted-foreground', className)}
      aria-label={label}
      title={title}
      onClick={onClick}
    >
      {children}
    </Button>
  )
}
