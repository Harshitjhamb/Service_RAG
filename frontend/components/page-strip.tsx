import { cn } from '@/lib/utils'

export interface PageRange {
  id: string
  start: number
  end: number
}

interface PageStripProps {
  pages: number // in the whole document
  ranges: PageRange[]
  activeId?: string | null // stands out from the others
  isSearching?: boolean
  isNew?: boolean // draws the marks one after the other
  className?: string
  children?: React.ReactNode // on top of the strip
}

/** The whole document from its first to its last page, with the pages that matter marked */
export function PageStrip({ pages, ranges, activeId, isSearching, isNew, className, children }: PageStripProps) {
  if (pages < 2) return null
  const known = ranges.filter(({ start }) => start > 0) // the page of a source can be "?"
  const percent = (count: number) => `${(100 * count) / pages}%`

  return (
    // The strip is hidden from screen readers, because the same pages are always listed as text
    <div className={cn('flex items-center gap-2.5 text-xs tabular-nums text-muted-foreground', className)}>
      <span aria-hidden>1</span>
      <div className="relative flex-1">
        <div aria-hidden className="page-strip relative h-3.5 overflow-hidden rounded-[3px]">
          {isSearching && <span className="page-strip-sweep absolute inset-y-0 w-[30%]" />}
          {known.map(({ id, start, end }, index) => (
            <span
              key={id}
              className={cn(
                'page-strip-mark absolute inset-y-0 min-w-[5px]',
                isNew && 'page-strip-mark-new',
                activeId && activeId !== id && 'opacity-25',
              )}
              style={{ left: percent(start - 1), width: percent(end - start + 1), animationDelay: `${index * 90}ms` }}
            />
          ))}
        </div>
        {children}
      </div>
      <span aria-hidden>{pages}</span>
    </div>
  )
}
