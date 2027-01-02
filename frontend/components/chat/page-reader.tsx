'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { BookOpen, ChevronLeft, ChevronRight, ExternalLink, Highlighter, Loader2, X, ZoomIn, ZoomOut } from 'lucide-react'
import { PageStrip, type PageRange } from '@/components/page-strip'
import { Button } from '@/components/ui/button'
import { sectionAt } from '@/hooks/use-outline'
import { documentsApi, type Document, type Passage, type Section } from '@/lib/api'
import { cn, withoutPdf } from '@/lib/utils'

const WIDTHS = [800, 1200, 1600, 2400] // pixels; a few sizes, so that the browser can reuse images
const PAUSE_MS = 120 // on a page, before its image is loaded
const SWIPE = 50 // pixels

/** What to show. A new object turns to its pages, even if they are the same as before. */
export interface Reading {
  start: number
  end: number
  answer?: string // its closest lines on these pages get marked
  ranges: PageRange[] // marked on the strip
}

interface PageReaderProps {
  document: Document
  reading: Reading
  sections: Section[]
  onShowContents: (sectionId?: string) => void
  onClose: () => void
}

interface Sheet {
  page: number
  src: string
}

/** The pages of the PDF, beside the chat on large screens and over it on small ones */
export function PageReader({ document: doc, reading, sections, onShowContents, onClose }: PageReaderProps) {
  const pages = doc.page_count ?? reading.end
  const [page, setPage] = useState<number | null>(null) // null while looking for the passage
  const [passages, setPassages] = useState<Passage[] | null>(null) // null without an answer, or until they are found
  const [isMarking, setIsMarking] = useState(true)
  const [isZoomed, setIsZoomed] = useState(false)
  const panelRef = useRef<HTMLElement>(null)

  // Opens at the closest line, or at the first page if there is none
  useEffect(() => {
    let isCurrent = true
    const { start, end, answer } = reading
    setPassages(null)
    setIsZoomed(false)
    if (!answer) {
      setPage(start)
      return
    }
    documentsApi.findPassages(doc.id, { text: answer, start, end })
      .catch((): Passage[] => [])
      .then((found) => {
        if (!isCurrent) return
        setPassages(found)
        setPage(found.find((passage) => passage.is_best)?.page ?? start)
      })
    return () => {
      isCurrent = false
    }
  }, [doc.id, reading])

  useEffect(() => {
    panelRef.current?.focus({ preventScroll: true }) // so that the arrow keys turn pages
  }, [reading])

  const turnTo = useCallback((next: number) => setPage(Math.min(Math.max(next, 1), pages)), [pages])

  const handleKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') onClose()
    if (event.target instanceof HTMLInputElement || page === null) return
    if (event.key === 'ArrowLeft') turnTo(page - 1)
    if (event.key === 'ArrowRight') turnTo(page + 1)
  }

  const shown = page ?? reading.start
  const section = sectionAt(sections, shown)
  const marks = (passages ?? [])
    .filter((passage) => passage.page === page)
    .sort((a, b) => Number(b.is_best) - Number(a.is_best)) // the first one comes into view
    .flatMap((passage) => passage.marks)
  const passagePages = Array.from(new Set(passages?.map((passage) => passage.page)))

  return (
    <aside
      ref={panelRef}
      tabIndex={-1}
      aria-label="Pages of the document"
      onKeyDown={handleKeyDown}
      className="page-reader fixed inset-y-0 right-0 z-40 flex w-full max-w-2xl flex-col border-l bg-background shadow-xl focus:outline-none xl:static xl:z-auto xl:w-[46%] xl:max-w-none xl:shrink-0 xl:shadow-none"
    >
      <div className="flex h-16 shrink-0 items-center gap-1 border-b pl-5 pr-3">
        <div className="mr-auto min-w-0">
          <p key={section?.id} className="rise truncate font-medium leading-tight">{section?.title ?? withoutPdf(doc.filename)}</p>
          <p className="text-xs tabular-nums text-muted-foreground">Page {shown} of {pages}</p>
        </div>
        <ToolButton label="Show in contents" icon={BookOpen} onClick={() => onShowContents(section?.id)} />
        <Button asChild variant="ghost" size="icon" className="h-9 w-9 shrink-0 text-muted-foreground">
          <a href={documentsApi.file(doc, shown)} target="_blank" rel="noreferrer" aria-label="Open the PDF in a new tab" title="Open the PDF in a new tab">
            <ExternalLink size={17} />
          </a>
        </Button>
        <ToolButton label="Close" icon={X} onClick={onClose} />
      </div>

      <div className="shrink-0 space-y-3 px-5 pb-3 pt-4">
        <PageStrip pages={pages} ranges={reading.ranges}>
          <span
            aria-hidden
            className="absolute -inset-y-1 w-1 -translate-x-1/2 rounded-full bg-foreground ring-2 ring-background transition-[left] duration-200"
            style={{ left: `${(100 * (shown - 0.5)) / pages}%` }}
          />
          <input
            type="range"
            min={1}
            max={pages}
            value={shown}
            onChange={(event) => turnTo(Number(event.target.value))}
            aria-label="Page"
            className="page-slider"
          />
        </PageStrip>
        {reading.answer && (
          <div role="status" className="flex min-h-7 flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
            {passages === null && 'Looking for the lines behind the answer…'}
            {passages?.length === 0 && 'No line here is close to the wording of the answer.'}
            {passagePages.length > 0 && (
              <>
                <span className="mr-1">Closest to the answer</span>
                {passagePages.map((number) => (
                  <button
                    key={number}
                    type="button"
                    aria-pressed={number === page}
                    onClick={() => turnTo(number)}
                    className="rise rounded-full border border-input px-2.5 py-1 font-medium tabular-nums text-foreground transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring aria-pressed:border-transparent aria-pressed:bg-highlight aria-pressed:text-black"
                  >
                    p. {number}
                  </button>
                ))}
              </>
            )}
          </div>
        )}
      </div>

      <Pages
        document={doc}
        page={page}
        marks={isMarking ? marks : []}
        isZoomed={isZoomed}
        onZoom={setIsZoomed}
        onTurn={(step) => turnTo(shown + step)}
      />

      <div className="flex shrink-0 items-center gap-1 border-t px-3 py-2">
        <ToolButton label="Previous page" icon={ChevronLeft} disabled={shown <= 1} onClick={() => turnTo(shown - 1)} />
        <ToolButton label="Next page" icon={ChevronRight} disabled={shown >= pages} onClick={() => turnTo(shown + 1)} />
        <p className="ml-2 mr-auto text-xs text-muted-foreground max-sm:hidden">Click the page to zoom. Use ← and → to turn it.</p>
        {passagePages.length > 0 && (
          <ToolButton label="Mark the lines" icon={Highlighter} isOn={isMarking} onClick={() => setIsMarking(!isMarking)} className="max-sm:ml-auto" />
        )}
        <ToolButton label={isZoomed ? 'Zoom out' : 'Zoom in'} icon={isZoomed ? ZoomOut : ZoomIn} onClick={() => setIsZoomed(!isZoomed)} />
      </div>
    </aside>
  )
}

interface PagesProps {
  document: Document
  page: number | null
  marks: Passage['marks']
  isZoomed: boolean
  onZoom: (isZoomed: boolean) => void
  onTurn: (step: number) => void
}

/** One page at a time. The next one is turned like a page of a book, once its image is there. */
function Pages({ document: doc, page, marks, isZoomed, onZoom, onTurn }: PagesProps) {
  const [sheet, setSheet] = useState<Sheet | null>(null)
  const sheetRef = useRef<Sheet | null>(null) // the same, for when an image has loaded
  const [left, setLeft] = useState<Sheet | null>(null) // the page before, while it is being turned
  const [failed, setFailed] = useState<number | null>(null)
  const [attempt, setAttempt] = useState(0)
  const areaRef = useRef<HTMLDivElement>(null)
  const markRef = useRef<HTMLSpanElement>(null)
  const zoomPointRef = useRef({ x: 0.5, y: 0 }) // the part of the page to zoom into
  const touchRef = useRef<number | null>(null)

  useEffect(() => {
    if (page === null) return
    let isCurrent = true
    setFailed(null)
    const pixels = (areaRef.current?.clientWidth ?? 600) * window.devicePixelRatio * (isZoomed ? 2 : 1)
    const width = WIDTHS.find((size) => size >= pixels) ?? WIDTHS[WIDTHS.length - 1]
    const timer = setTimeout(async () => {
      const image = new Image()
      image.src = documentsApi.pageImage(doc, page, width)
      try {
        await image.decode()
      } catch {
        if (isCurrent) setFailed(page)
        return
      }
      if (!isCurrent) return
      const old = sheetRef.current
      const isOther = !!old && old.page !== page
      if (isOther) areaRef.current?.scrollTo({ top: 0 })
      setLeft(isOther ? old : null)
      sheetRef.current = { page, src: image.src }
      setSheet(sheetRef.current)
      if (page < (doc.page_count ?? 0)) new Image().src = documentsApi.pageImage(doc, page + 1, width) // likely the next one
    }, PAUSE_MS)
    return () => {
      isCurrent = false
      clearTimeout(timer)
    }
  }, [doc, page, isZoomed, attempt])

  // The marked lines come into view, and zooming keeps the place that was clicked
  useEffect(() => {
    markRef.current?.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'smooth' })
  }, [sheet?.page, left, marks.length])

  useEffect(() => {
    const area = areaRef.current
    if (!area || !isZoomed) return
    const { x, y } = zoomPointRef.current
    area.scrollTo({ left: area.scrollWidth * x - area.clientWidth / 2, top: area.scrollHeight * y - area.clientHeight / 2 })
  }, [isZoomed])

  const zoomAt = (event: React.MouseEvent) => {
    const box = event.currentTarget.getBoundingClientRect()
    zoomPointRef.current = { x: (event.clientX - box.left) / box.width, y: (event.clientY - box.top) / box.height }
    onZoom(!isZoomed)
  }

  const endSwipe = (x: number) => {
    const moved = touchRef.current === null ? 0 : x - touchRef.current
    touchRef.current = null
    if (!isZoomed && Math.abs(moved) > SWIPE) onTurn(moved < 0 ? 1 : -1)
  }

  const isForward = !!left && !!sheet && left.page < sheet.page
  const under = left && !isForward ? left : sheet // the page that lies still
  const turning = left && (isForward ? left : sheet)
  const turn = `${left?.page}-${sheet?.page}` // every turn is a new element, so that its animation starts anew
  const isLoading = page !== null && sheet?.page !== page

  return (
    <div className="relative min-h-0 flex-1 bg-muted">
      <div
        ref={areaRef}
        className="h-full overflow-auto p-4 scrollbar-thin"
        onTouchStart={(event) => { touchRef.current = event.touches.length === 1 ? event.touches[0].clientX : null }}
        onTouchEnd={(event) => endSwipe(event.changedTouches[0].clientX)}
      >
        <div
          onClick={sheet ? zoomAt : undefined}
          className={cn(
            'relative mx-auto bg-white shadow-md',
            isZoomed ? 'w-[200%] cursor-zoom-out' : 'w-full max-w-3xl cursor-zoom-in',
            !sheet && 'aspect-[3/4]',
          )}
        >
          {under && <img src={under.src} alt={`Page ${under.page}`} className="block w-full select-none" draggable={false} />}
          {!left && sheet?.page === page && marks.map(([x, y, width, height], index) => (
            <span
              key={`${page}-${index}`}
              ref={index === 0 ? markRef : undefined}
              className="page-mark"
              style={{
                left: `${x * 100}%`, top: `${y * 100}%`, width: `${width * 100}%`, height: `${height * 100}%`,
                animationDelay: `${index * 120}ms`,
              }}
            />
          ))}
          {turning && (
            <div key={turn} className={cn('turning', isForward ? 'turning-forward' : 'turning-back')}>
              <img src={turning.src} alt="" onAnimationEnd={() => setLeft(null)} />
            </div>
          )}
        </div>
      </div>

      {failed !== null && failed === page ? (
        <div role="alert" className="absolute inset-x-0 top-1/3 mx-auto w-fit space-y-3 rounded-lg border bg-card p-5 text-center text-sm shadow-md">
          <p>Page {page} could not be shown.</p>
          <Button size="sm" onClick={() => setAttempt(attempt + 1)}>Try again</Button>
        </div>
      ) : isLoading && (
        <p className="ink absolute right-7 top-7 rounded-full bg-black/70 p-2 text-white [animation-delay:300ms]">
          <Loader2 size={16} className="animate-spin" aria-label="Loading the page" />
        </p>
      )}
    </div>
  )
}

interface ToolButtonProps {
  label: string
  icon: React.ElementType
  onClick: () => void
  disabled?: boolean
  isOn?: boolean // for a button that stays pressed
  className?: string
}

function ToolButton({ label, icon: Icon, onClick, disabled, isOn, className }: ToolButtonProps) {
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={label}
      title={label}
      aria-pressed={isOn}
      disabled={disabled}
      onClick={onClick}
      className={cn('h-9 w-9 shrink-0 text-muted-foreground', isOn && 'bg-accent text-foreground', className)}
    >
      <Icon size={17} />
    </Button>
  )
}
