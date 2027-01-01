'use client'

import { useState, useCallback, useEffect } from 'react'
import { useDropzone } from 'react-dropzone'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import {
  FileText,
  LayoutGrid,
  List,
  ListTree,
  Loader2,
  MessageSquare,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from 'lucide-react'
import { cn, formatBytes, formatDate, parseUtc } from '@/lib/utils'
import { documentsApi, treeApi } from '@/lib/api'
import { useDocumentUpdates } from '@/hooks/use-document-updates'
import { TreeViewer } from './tree-viewer'
import toast from 'react-hot-toast'

interface Document {
  id: number
  name: string
  size: number
  uploadDate: Date
  status: 'uploaded' | 'processing' | 'indexed' | 'error'
  pageCount?: number
  treeGenerated?: boolean
  progress?: number
}

const MAX_UPLOAD_MB = 100 // also enforced by the Caddyfile

const STATUS = {
  uploaded: { label: 'No tree yet', color: 'text-muted-foreground' },
  processing: { label: 'Processing', color: 'text-amber-700 dark:text-amber-400' },
  indexed: { label: 'Ready to chat', color: 'text-green-700 dark:text-green-400' },
  error: { label: 'Failed', color: 'text-destructive' },
}

const VIEW_MODES = [
  { mode: 'grid', label: 'Grid view', Icon: LayoutGrid },
  { mode: 'list', label: 'List view', Icon: List },
] as const

interface DocumentsPanelProps {
  selectedDocument: string | null
  onDocumentSelect: (docId: string) => void
  onStartChat: (docId: string) => void
}

export function DocumentsPanel({
  selectedDocument,
  onDocumentSelect,
  onStartChat,
}: DocumentsPanelProps) {
  const [documents, setDocuments] = useState<Document[]>([])
  const [viewMode, setViewMode] = useState<'grid' | 'list'>('grid')
  const [searchQuery, setSearchQuery] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [generatingTreeFor, setGeneratingTreeFor] = useState<Set<number>>(new Set())
  const [documentToDelete, setDocumentToDelete] = useState<Document | null>(null)
  const [treeViewerOpen, setTreeViewerOpen] = useState(false)
  const [treeViewerDocument, setTreeViewerDocument] = useState<{ id: number; name: string } | null>(null)

  // WebSocket for real-time updates
  useDocumentUpdates({
    onDocumentUpdate: (event) => {
      setDocuments((prev) =>
        prev.map((doc) =>
          doc.id === event.doc_id
            ? {
                ...doc,
                status: event.status,
                pageCount: event.num_pages || doc.pageCount,
                progress: event.progress,
              }
            : doc
        )
      )

      if (event.status === 'error') {
        toast.error(event.message || 'Document processing failed')
      }
    },
    onTreeGeneration: (event) => {
      const { doc_id, status, progress, message, num_nodes, num_pages } = event

      // Update progress
      setDocuments((prev) =>
        prev.map((doc) =>
          doc.id === doc_id
            ? {
                ...doc,
                progress,
                status: status === 'completed' ? 'indexed' : doc.status,
                treeGenerated: status === 'completed',
              }
            : doc
        )
      )

      // Show detailed progress messages
      if (status === 'started') {
        toast.loading(message || `Starting tree generation...`, {
          id: `tree-${doc_id}`,
        })
      } else if (status === 'processing') {
        const progressText = progress ? ` (${Math.round(progress)}%)` : ''
        toast.loading(message || `Generating tree${progressText}...`, {
          id: `tree-${doc_id}`,
        })
      } else if (status === 'completed') {
        setGeneratingTreeFor((prev) => {
          const newSet = new Set(prev)
          newSet.delete(doc_id)
          return newSet
        })
        const details = num_nodes ? ` (${num_nodes} nodes, ${num_pages} pages)` : ''
        toast.success(message || `Tree generated successfully${details}!`, {
          id: `tree-${doc_id}`,
        })
      } else if (status === 'error') {
        setGeneratingTreeFor((prev) => {
          const newSet = new Set(prev)
          newSet.delete(doc_id)
          return newSet
        })
        toast.error(message || 'Tree generation failed', {
          id: `tree-${doc_id}`,
        })
      }
    },
    onError: (error) => {
      console.error('WebSocket error:', error)
    },
  })

  // Load documents on mount
  useEffect(() => {
    loadDocuments()
  }, [])

  const loadDocuments = async () => {
    try {
      setIsLoading(true)
      const apiDocs = await documentsApi.getAll()
      const docs: Document[] = apiDocs.map((d) => ({
        id: d.id,
        name: d.filename,
        size: d.size,
        uploadDate: parseUtc(d.created_at),
        status: d.status,
        pageCount: d.page_count,
        treeGenerated: !!d.tree_id,
      }))
      setDocuments(docs)
    } catch (error) {
      console.error('Error loading documents:', error)
      toast.error('Failed to load documents')
    } finally {
      setIsLoading(false)
    }
  }

  const onDrop = useCallback(async (acceptedFiles: File[]) => {
    for (const file of acceptedFiles) {
      const uploadToast = toast.loading(`Uploading ${file.name}...`)

      try {
        // Upload file to backend
        await documentsApi.upload(file)

        toast.success(`${file.name} uploaded successfully!`, { id: uploadToast })
      } catch (error: any) {
        console.error('Error uploading file:', error)
        toast.error(error.message || `Failed to upload ${file.name}`, { id: uploadToast })
      }
    }

    // Reload documents list to show all uploaded documents
    await loadDocuments()
  }, [])

  const handleGenerateTree = async (docId: number) => {
    const treeToast = toast.loading('Generating tree...')
    setGeneratingTreeFor((prev) => new Set(prev).add(docId))

    try {
      const result = await treeApi.generate(docId)
      toast.success(result.message, { id: treeToast })
    } catch (error: any) {
      console.error('Error generating tree:', error)
      toast.error(error.message || 'Failed to generate tree', { id: treeToast })
      setGeneratingTreeFor((prev) => {
        const newSet = new Set(prev)
        newSet.delete(docId)
        return newSet
      })
    }
  }

  const deleteDocument = async (doc: Document) => {
    try {
      await documentsApi.delete(doc.id)
      setDocuments((prev) => prev.filter((other) => other.id !== doc.id))
      toast.success('Document deleted')
    } catch (error: any) {
      console.error('Error deleting document:', error)
      toast.error(error.message || 'Failed to delete document')
    }
  }

  const handleViewTree = (doc: Document) => {
    setTreeViewerDocument({ id: doc.id, name: doc.name })
    setTreeViewerOpen(true)
  }

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDropAccepted: onDrop,
    onDropRejected: (rejected) => rejected.forEach(({ file }) => (
      toast.error(`${file.name} was not uploaded. Choose a PDF of up to ${MAX_UPLOAD_MB} MB.`)
    )),
    maxSize: MAX_UPLOAD_MB * 1024 * 1024,
    accept: {
      'application/pdf': ['.pdf'],
    },
    multiple: true,
  })

  const filteredDocuments = documents.filter((doc) =>
    doc.name.toLowerCase().includes(searchQuery.toLowerCase())
  )

  return (
    <div className="flex h-full flex-col">
      <header className="flex h-16 shrink-0 items-center justify-between gap-4 border-b px-4 md:px-6">
        <h1 className="text-base font-semibold">
          Documents
          {documents.length > 0 && <span className="ml-2 font-normal text-muted-foreground">{documents.length}</span>}
        </h1>
        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            size="icon"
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
        <div className="mx-auto max-w-6xl space-y-6 px-4 py-6 md:px-6">
          <div
            {...getRootProps()}
            className={cn(
              'flex cursor-pointer items-center justify-center gap-4 rounded-lg border-2 border-dashed border-input px-6 text-center transition-colors hover:border-primary hover:bg-primary/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
              documents.length > 0 ? 'py-6' : 'flex-col py-16',
              isDragActive && 'border-primary bg-primary/5'
            )}
          >
            <input {...getInputProps()} />
            <Upload className="h-6 w-6 shrink-0 text-primary" />
            <div>
              <p className="text-sm font-medium">
                {isDragActive ? 'Drop the PDFs here' : 'Drop PDFs here, or click to choose files'}
              </p>
              {!isLoading && documents.length === 0 && (
                <p className="mt-1 text-sm text-muted-foreground">Upload your first document to start asking questions.</p>
              )}
            </div>
          </div>

          {documents.length > 0 && (
            <div className="relative max-w-sm">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                placeholder="Search documents"
                aria-label="Search documents"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="pl-9"
              />
            </div>
          )}

          {isLoading && documents.length === 0 && (
            <Loader2 className="mx-auto h-6 w-6 animate-spin text-muted-foreground" />
          )}
          {documents.length > 0 && filteredDocuments.length === 0 && (
            <p className="text-sm text-muted-foreground">No documents match &quot;{searchQuery}&quot;.</p>
          )}

          <ul className={cn(viewMode === 'grid' ? 'grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(min(100%,280px),1fr))]' : 'space-y-2')}>
            {filteredDocuments.map((doc) => (
              <DocumentItem
                key={doc.id}
                doc={doc}
                isList={viewMode === 'list'}
                isSelected={selectedDocument === String(doc.id)}
                isGenerating={generatingTreeFor.has(doc.id)}
                onSelect={() => onDocumentSelect(String(doc.id))}
                onGenerate={() => handleGenerateTree(doc.id)}
                onViewTree={() => handleViewTree(doc)}
                onChat={() => onStartChat(String(doc.id))}
                onDelete={() => setDocumentToDelete(doc)}
              />
            ))}
          </ul>
        </div>
      </div>

      <ConfirmDialog
        open={!!documentToDelete}
        title="Delete this document?"
        description={
          <>
            &quot;{documentToDelete?.name}&quot;{documentToDelete?.treeGenerated && ' and its tree'} will be deleted.
            This cannot be undone.
          </>
        }
        action="Delete"
        isDestructive
        onConfirm={() => documentToDelete && deleteDocument(documentToDelete)}
        onClose={() => setDocumentToDelete(null)}
      />

      {treeViewerDocument && (
        <TreeViewer
          open={treeViewerOpen}
          onOpenChange={setTreeViewerOpen}
          documentId={treeViewerDocument.id}
          documentName={treeViewerDocument.name}
        />
      )}
    </div>
  )
}

interface DocumentItemProps {
  doc: Document
  isList: boolean
  isSelected: boolean
  isGenerating: boolean
  onSelect: () => void
  onGenerate: () => void
  onViewTree: () => void
  onChat: () => void
  onDelete: () => void
}

/** One document, as a card or as a row */
function DocumentItem({
  doc,
  isList,
  isSelected,
  isGenerating,
  onSelect,
  onGenerate,
  onViewTree,
  onChat,
  onDelete,
}: DocumentItemProps) {
  const { label, color } = isGenerating ? { ...STATUS.processing, label: 'Generating tree' } : STATUS[doc.status]
  const details = [
    doc.pageCount && `${doc.pageCount} ${doc.pageCount === 1 ? 'page' : 'pages'}`,
    formatBytes(doc.size, 1),
    formatDate(doc.uploadDate),
  ].filter(Boolean).join(' · ')

  return (
    <li
      className={cn(
        'flex cursor-pointer gap-4 rounded-lg border bg-card p-4 transition-colors hover:border-input',
        isList ? 'flex-wrap items-center' : 'flex-col',
        isSelected && 'border-primary ring-1 ring-primary hover:border-primary'
      )}
      onClick={onSelect}
    >
      <div className={cn('flex min-w-0 flex-1 gap-3', isList && 'basis-64 items-center')}>
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
          <FileText size={20} />
        </span>
        <div className="min-w-0 flex-1">
          <p className={cn('break-words text-sm font-medium', isList ? 'truncate' : 'line-clamp-2')} title={doc.name}>
            {doc.name}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">{details}</p>
          <p className={cn('mt-1 text-xs font-medium', color)}>{label}</p>
          {isGenerating && doc.progress !== undefined && (
            <Progress value={doc.progress} className="mt-2 h-1" aria-label="Tree progress" />
          )}
        </div>
      </div>

      {/* A click on a button is not a click on the document */}
      <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
        {isGenerating ? (
          <Button size="sm" className="flex-1" disabled>
            <Loader2 size={14} className="mr-2 animate-spin" />
            Generating...
          </Button>
        ) : doc.treeGenerated ? (
          <>
            <Button size="sm" className="flex-1" onClick={onChat}>
              <MessageSquare size={14} className="mr-2" />
              Chat
            </Button>
            <Button size="sm" variant="outline" className="flex-1" onClick={onViewTree}>
              <ListTree size={14} className="mr-2" />
              View tree
            </Button>
          </>
        ) : (
          <Button size="sm" className="flex-1" onClick={onGenerate}>
            <ListTree size={14} className="mr-2" />
            {doc.status === 'error' ? 'Try again' : 'Generate tree'}
          </Button>
        )}
        <Button
          size="sm"
          variant="ghost"
          className="shrink-0 px-2.5 text-muted-foreground hover:text-destructive"
          aria-label={`Delete ${doc.name}`}
          title="Delete"
          onClick={onDelete}
        >
          <Trash2 size={16} />
        </Button>
      </div>
    </li>
  )
}
