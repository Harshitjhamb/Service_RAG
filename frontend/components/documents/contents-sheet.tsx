'use client'

import { useEffect, useRef, useState } from 'react'
import * as DialogPrimitive from '@radix-ui/react-dialog'
import { BookOpen, ChevronRight, Loader2, MessageSquare, X } from 'lucide-react'
import { BookIcon } from '@/components/book-cover'
import { PageStrip } from '@/components/page-strip'
import { Button } from '@/components/ui/button'
import { Dialog, DialogDescription, DialogOverlay, DialogPortal, DialogTitle } from '@/components/ui/dialog'
import { findSection, type Outline } from '@/hooks/use-outline'
import type { Document, Section } from '@/lib/api'
import { cn, formatPages, withoutPdf } from '@/lib/utils'

interface ContentsSheetProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  document: Document
  outline: Outline
  shownSection?: string | null // opens at this section
  onAsk: (title: string) => void // called once the sheet has closed
  onRead?: (section: Section) => void // called once the sheet has closed
}

/** The table of contents of a document, beside the page */
export function ContentsSheet({ open, onOpenChange, document: doc, outline, shownSection, onAsk, onRead }: ContentsSheetProps) {
  const openerRef = useRef<Element | null>(null)
  const nextRef = useRef<(() => void) | null>(null) // what to do once it has closed

  const handleClosed = (event: Event) => {
    event.preventDefault()
    if (nextRef.current) nextRef.current()
    else if (openerRef.current instanceof HTMLElement) openerRef.current.focus()
    nextRef.current = null
  }

  const closeAnd = (next: () => void) => {
    nextRef.current = next
    onOpenChange(false)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogPortal>
        <DialogOverlay className="bg-black/40" />
        <DialogPrimitive.Content
          className="fixed inset-y-0 right-0 z-50 flex w-full max-w-lg flex-col border-l bg-background shadow-xl duration-300 focus:outline-none data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:slide-out-to-right data-[state=open]:slide-in-from-right"
          onOpenAutoFocus={() => { openerRef.current = document.activeElement }}
          onCloseAutoFocus={handleClosed}
        >
          <div className="flex h-16 shrink-0 items-center gap-3 border-b px-5">
            <BookIcon documentId={doc.id} className="h-8 w-6" />
            <div className="min-w-0 flex-1">
              <DialogTitle className="text-base leading-tight">Contents</DialogTitle>
              <DialogDescription className="truncate">{withoutPdf(doc.filename)}</DialogDescription>
            </div>
            <DialogPrimitive.Close asChild>
              <Button variant="ghost" size="icon" className="-mr-2 text-muted-foreground" aria-label="Close" title="Close">
                <X size={18} />
              </Button>
            </DialogPrimitive.Close>
          </div>
          {outline.sections ? (
            <Contents
              pages={doc.page_count ?? 0}
              sections={outline.sections}
              shownSection={shownSection}
              onAsk={(title) => closeAnd(() => onAsk(title))}
              onRead={onRead && ((section) => closeAnd(() => onRead(section)))}
            />
          ) : outline.error ? (
            <div role="alert" className="m-auto space-y-3 p-6 text-center text-sm">
              <p>The contents could not be loaded.</p>
              <Button size="sm" onClick={outline.reload}>Try again</Button>
            </div>
          ) : <Loader2 className="m-auto h-6 w-6 animate-spin text-muted-foreground" />}
        </DialogPrimitive.Content>
      </DialogPortal>
    </Dialog>
  )
}

const idsOf = (sections: Section[]): string[] => sections.flatMap(({ id, sections: inside }) => [id, ...idsOf(inside)])

interface ContentsProps {
  pages: number
  sections: Section[]
  shownSection?: string | null
  onAsk: (title: string) => void
  onRead?: (section: Section) => void
}

/** Mounted each time the sheet opens, so it starts at the section to show */
function Contents({ pages, sections, shownSection, onAsk, onRead }: ContentsProps) {
  const path = shownSection ? findSection(sections, shownSection) : []
  const [selected, setSelected] = useState<Section | undefined>(path[path.length - 1])
  const [hovered, setHovered] = useState<Section | null>(null)
  const [openIds, setOpenIds] = useState(() => new Set(path.map(({ id }) => id)))
  const selectedRef = useRef<HTMLLIElement>(null)

  useEffect(() => {
    selectedRef.current?.scrollIntoView({ block: 'center' })
  }, [])

  /** The first click on a section shows it. The next one closes it again. */
  const choose = (section: Section) => {
    const isOpen = selected === section && openIds.has(section.id)
    setSelected(section)
    setOpenIds((current) => {
      const next = new Set(current)
      if (isOpen) next.delete(section.id)
      else next.add(section.id)
      return next
    })
  }

  const marked = hovered ?? selected
  const canExpand = sections.some((section) => section.sections.length > 0)

  const renderSections = (list: Section[], depth: number) => (
    <ul>
      {list.map((section) => {
        const isOpen = openIds.has(section.id)
        const isSelected = selected === section
        const hasSections = section.sections.length > 0
        return (
          <li key={section.id} ref={isSelected ? selectedRef : undefined}>
            <div className={cn('rounded-md', isSelected && 'bg-accent')}>
              <button
                className="flex w-full items-baseline gap-2 rounded-md py-2 pr-3 text-left text-sm hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
                style={{ paddingLeft: `${depth * 1.125 + 0.25}rem` }}
                aria-expanded={hasSections ? isOpen : undefined}
                aria-current={isSelected || undefined}
                onClick={() => choose(section)}
                onMouseEnter={() => setHovered(section)}
                onMouseLeave={() => setHovered(null)}
              >
                <ChevronRight
                  size={14}
                  className={cn('shrink-0 self-center text-muted-foreground transition-transform', isOpen && 'rotate-90', !hasSections && 'invisible')}
                />
                <span className={cn('min-w-0 break-words', depth === 0 && 'font-medium')}>{section.title}</span>
                <span className="leader" />
                <span className="shrink-0 tabular-nums text-muted-foreground">{formatPages(section.start, section.end)}</span>
              </button>
              {isSelected && (
                <div className="pb-3 pr-3" style={{ paddingLeft: `${depth * 1.125 + 1.625}rem` }}>
                  {section.summary && (
                    <p className="mb-3 font-serif text-sm leading-relaxed text-muted-foreground">{section.summary}</p>
                  )}
                  <div className="flex flex-wrap gap-2">
                    {onRead && (
                      <Button size="sm" variant="outline" className="h-8" onClick={() => onRead(section)}>
                        <BookOpen size={14} className="mr-2" />
                        Read this section
                      </Button>
                    )}
                    <Button size="sm" variant="outline" className="h-8" onClick={() => onAsk(section.title)}>
                      <MessageSquare size={14} className="mr-2" />
                      Ask about this section
                    </Button>
                  </div>
                </div>
              )}
            </div>
            {hasSections && isOpen && renderSections(section.sections, depth + 1)}
          </li>
        )
      })}
    </ul>
  )

  return (
    <>
      <div className="flex min-h-14 shrink-0 items-center gap-4 border-b px-5 py-3">
        <PageStrip
          pages={pages}
          ranges={marked ? [{ id: marked.id, start: marked.start, end: marked.end }] : []}
          className="flex-1"
        />
        {canExpand && (
          <Button
            variant="ghost"
            size="sm"
            className="-mr-2 ml-auto h-8 shrink-0 px-2 text-muted-foreground"
            onClick={() => setOpenIds(new Set(openIds.size > 0 ? [] : idsOf(sections)))}
          >
            {openIds.size > 0 ? 'Collapse all' : 'Expand all'}
          </Button>
        )}
      </div>
      <div className="flex-1 overflow-y-auto px-3 py-3 scrollbar-thin">
        {sections.length > 0 ? renderSections(sections, 0) : (
          <p className="p-3 text-sm text-muted-foreground">No sections were found in this document.</p>
        )}
      </div>
    </>
  )
}
