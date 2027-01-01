'use client'

import { useCallback, useEffect, useState } from 'react'
import { useDropzone } from 'react-dropzone'
import {
  LayoutGrid,
  List,
  Loader2,
  Plus,
  RefreshCw,
  Search,
} from 'lucide-react'
import toast from 'react-hot-toast'
import { BookFan } from '@/components/book-cover'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { useOutline } from '@/hooks/use-outline'
import { documentsApi, treeApi, type Document } from '@/lib/api'
import { cn, withoutPdf } from '@/lib/utils'
import { useWebSocket, type TreeEvent } from '@/lib/websocket'
import { ContentsSheet } from './contents-sheet'
import { DocumentItem } from './document-item'

const MAX_UPLOAD_MB = 100 // also enforced by the Caddyfile

const VIEW_MODES = [
  { mode: 'grid', label: 'Grid view', Icon: LayoutGrid },
  { mode: 'list', label: 'List view', Icon: List },
] as const

interface Upload {
  file: File
  percent?: number // once it is being sent
}

/** A copy that leaves out one document */
function without<T>(current: Record<number, T>, docId: number): Record<number, T> {
  const { [docId]: _, ...others } = current
  return others
}

interface DocumentsPanelProps {
  onStartChat: (docId: string, draft?: string) => void
}

export function DocumentsPanel({ onStartChat }: DocumentsPanelProps) {
  const [documents, setDocuments] = useState<Document[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [uploads, setUploads] = useState<Upload[]>([])
  const [preparing, setPreparing] = useState<Record<number, number>>({}) // document ID to percentage
  const [failed, setFailed] = useState<Record<number, string>>({}) // document ID to reason
  const [viewMode, setViewMode] = useState<'grid' | 'list'>(() => (window.innerWidth < 640 ? 'list' : 'grid'))
  const [searchQuery, setSearchQuery] = useState('')
  const [documentToDelete, setDocumentToDelete] = useState<Document | null>(null)
  const [contentsOf, setContentsOf] = useState<Document | null>(null)
  const [isContentsOpen, setIsContentsOpen] = useState(false)
  const outline = useOutline(contentsOf?.id ?? null)
  const { on, off } = useWebSocket()

  const loadDocuments = useCallback(async () => {
    setIsLoading(true)
    try {
      setDocuments(await documentsApi.getAll())
    } catch (error) {
      console.error('Error loading documents:', error)
      toast.error('Could not load your documents')
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    loadDocuments()
  }, [loadDocuments])

  // The same news can come as the reply to the request and as a live update. The ID keeps it to one message.
  const showReady = (docId: number) => {
    const name = documents.find((doc) => doc.id === docId)?.filename ?? 'Your document'
    setPreparing((current) => without(current, docId))
    toast.success(`${withoutPdf(name)} is ready`, { id: `ready-${docId}` })
    loadDocuments()
  }

  const showFailed = (docId: number, reason: string) => {
    setPreparing((current) => without(current, docId))
    setFailed((current) => ({ ...current, [docId]: reason }))
  }

  // After every render, so the updates find the current documents
  useEffect(() => {
    const handleProgress = ({ doc_id, progress = 0 }: TreeEvent) => {
      setPreparing((current) => ({ ...current, [doc_id]: progress }))
    }
    const handleReady = ({ doc_id }: TreeEvent) => showReady(doc_id)
    const handleFailed = ({ doc_id, message }: TreeEvent) => showFailed(doc_id, message)
    on('tree:progress', handleProgress)
    on('tree:completed', handleReady)
    on('tree:error', handleFailed)
    return () => {
      off('tree:progress', handleProgress)
      off('tree:completed', handleReady)
      off('tree:error', handleFailed)
    }
  })

  const prepare = async (docId: number) => {
    setFailed((current) => without(current, docId))
    setPreparing((current) => ({ ...current, [docId]: 0 }))
    try {
      const { status } = await treeApi.generate(docId)
      if (status === 'completed') showReady(docId)
    } catch (error: any) {
      console.error('Error preparing document:', error)
      showFailed(docId, error.message)
    }
  }

  const upload = async (files: File[]) => {
    setUploads((current) => [...current, ...files.map((file) => ({ file }))])
    for (const file of files) {
      const showProgress = (percent: number) => {
        setUploads((current) => current.map((other) => (other.file === file ? { file, percent } : other)))
      }
      showProgress(0)
      try {
        await documentsApi.upload(file, showProgress)
        await loadDocuments()
      } catch (error: any) {
        console.error('Error uploading file:', error)
        toast.error(`${file.name} was not uploaded. ${error.message}`)
      }
      setUploads((current) => current.filter((other) => other.file !== file))
    }
  }

  const deleteDocument = async (doc: Document) => {
    try {
      await documentsApi.delete(doc.id)
      setDocuments((current) => current.filter((other) => other.id !== doc.id))
      toast.success('Document deleted')
    } catch (error: any) {
      console.error('Error deleting document:', error)
      toast.error(error.message || 'Could not delete the document')
    }
  }

  const { getRootProps, getInputProps, isDragActive, open: chooseFiles } = useDropzone({
    onDropAccepted: upload,
    onDropRejected: (rejected) => rejected.forEach(({ file }) => (
      toast.error(`${file.name} was not uploaded. Choose a PDF of up to ${MAX_UPLOAD_MB} MB.`)
    )),
    maxSize: MAX_UPLOAD_MB * 1024 * 1024,
    accept: { 'application/pdf': ['.pdf'] },
    noClick: true,
    noKeyboard: true,
  })

  const isList = viewMode === 'list'
  const isEmpty = !isLoading && documents.length === 0 && uploads.length === 0
  const found = documents.filter((doc) => doc.filename.toLowerCase().includes(searchQuery.toLowerCase()))

  return (
    <div {...getRootProps()} className="relative flex h-full flex-col">
      <input {...getInputProps()} />
      <header className="flex h-16 shrink-0 items-center justify-between gap-4 border-b px-4 md:px-6">
        <h1 className="text-base font-semibold">
          Documents
          {documents.length > 0 && <span className="ml-2 font-normal text-muted-foreground">{documents.length}</span>}
        </h1>
        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            size="icon"
            className="text-muted-foreground"
            aria-label="Refresh"
            title="Refresh"
            onClick={loadDocuments}
            disabled={isLoading}
          >
            <RefreshCw size={16} className={cn(isLoading && 'animate-spin')} />
          </Button>
          <div className="flex rounded-md bg-muted p-1">
            {VIEW_MODES.map(({ mode, label, Icon }) => (
              <Button
                key={mode}
                variant="ghost"
                className={cn('h-8 w-9 p-0', viewMode === mode ? 'bg-background shadow-sm hover:bg-background' : 'text-muted-foreground')}
                aria-label={label}
                aria-pressed={viewMode === mode}
                title={label}
                onClick={() => setViewMode(mode)}
              >
                <Icon size={16} />
              </Button>
            ))}
          </div>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto scrollbar-thin">
        {isEmpty ? <EmptyLibrary onChooseFiles={chooseFiles} /> : (
          <div className="mx-auto max-w-6xl px-4 py-6 md:px-6">
            {documents.length > 0 && (
              <div className="relative mb-8 max-w-sm">
                <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  placeholder="Search documents"
                  aria-label="Search documents"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="bg-card pl-9"
                />
              </div>
            )}

            {isLoading && documents.length === 0 && uploads.length === 0 && (
              <Loader2 className="mx-auto h-6 w-6 animate-spin text-muted-foreground" />
            )}
            {documents.length > 0 && found.length === 0 && (
              <p className="text-sm text-muted-foreground">No documents match &quot;{searchQuery}&quot;.</p>
            )}

            <ul className={cn(isList ? 'space-y-2' : 'grid gap-x-4 gap-y-8 max-sm:grid-cols-2 sm:gap-x-7 sm:gap-y-10 sm:[grid-template-columns:repeat(auto-fill,minmax(10.5rem,1fr))]')}>
              {!searchQuery && !(isLoading && documents.length === 0) && (
                <li>
                  <button
                    className={cn(
                      'flex w-full items-center justify-center gap-2 rounded-md border-2 border-dashed border-input text-sm font-medium text-muted-foreground transition-colors hover:border-primary hover:bg-primary/5 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                      isList ? 'h-14' : 'aspect-[3/4] flex-col',
                    )}
                    onClick={chooseFiles}
                  >
                    <Plus size={isList ? 18 : 24} />
                    Add PDFs
                  </button>
                </li>
              )}
              {!searchQuery && uploads.map(({ file, percent }, index) => (
                <UploadTile key={`${file.name}-${index}`} name={file.name} percent={percent} isList={isList} />
              ))}
              {found.map((doc) => (
                <DocumentItem
                  key={doc.id}
                  doc={doc}
                  isList={isList}
                  progress={preparing[doc.id]}
                  failure={failed[doc.id]}
                  onPrepare={() => prepare(doc.id)}
                  onOpenContents={() => {
                    setContentsOf(doc)
                    setIsContentsOpen(true)
                  }}
                  onChat={() => onStartChat(String(doc.id))}
                  onDelete={() => setDocumentToDelete(doc)}
                />
              ))}
            </ul>
          </div>
        )}
      </div>

      {isDragActive && (
        <div className="absolute inset-3 z-20 flex items-center justify-center rounded-xl border-2 border-dashed border-primary bg-background/90 font-serif text-2xl font-semibold">
          Drop the PDFs here
        </div>
      )}

      <ConfirmDialog
        open={!!documentToDelete}
        title="Delete this document?"
        description={<>&quot;{documentToDelete?.filename}&quot; will be deleted. This cannot be undone.</>}
        action="Delete"
        isDestructive
        onConfirm={() => documentToDelete && deleteDocument(documentToDelete)}
        onClose={() => setDocumentToDelete(null)}
      />

      {contentsOf && (
        <ContentsSheet
          open={isContentsOpen}
          onOpenChange={setIsContentsOpen}
          document={contentsOf}
          outline={outline}
          onAsk={(title) => onStartChat(String(contentsOf.id), `About "${title}": `)}
        />
      )}
    </div>
  )
}

/** What the page shows before the first upload */
function EmptyLibrary({ onChooseFiles }: { onChooseFiles: () => void }) {
  return (
    <div className="mx-auto flex min-h-full max-w-md flex-col items-center justify-center px-4 py-10 text-center">
      <BookFan />
      <h2 className="mt-6 font-serif text-3xl font-semibold leading-tight tracking-tight">Upload your first document</h2>
      <p className="mt-2 text-muted-foreground">
        Drop a PDF anywhere on this page, or choose one. Each file can be up to {MAX_UPLOAD_MB} MB.
      </p>
      <Button className="mt-6" onClick={onChooseFiles}>
        <Plus size={16} className="mr-2" />
        Choose PDFs
      </Button>
    </div>
  )
}

/** A file on its way to the library */
function UploadTile({ name, percent, isList }: { name: string; percent?: number; isList: boolean }) {
  const label = percent === undefined ? 'Waiting' : percent < 100 ? `Uploading, ${percent}%` : 'Saving'
  return (
    <li
      className={cn(
        'flex flex-col justify-end gap-2 rounded-md border-2 border-dashed border-input p-4',
        isList ? 'min-h-14' : 'aspect-[3/4]',
      )}
    >
      <p className={cn('break-words font-serif font-semibold leading-snug', isList ? 'truncate' : 'mb-auto line-clamp-5')} title={name}>
        {withoutPdf(name)}
      </p>
      <p role="status" className="text-xs text-muted-foreground">{label}</p>
      <Progress value={percent ?? 0} className="h-1" aria-label={`Upload of ${name}`} />
    </li>
  )
}
