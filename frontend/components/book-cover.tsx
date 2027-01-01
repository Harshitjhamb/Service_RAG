import type { Document } from '@/lib/api'
import { cn, withoutPdf } from '@/lib/utils'

const CLOTHS = ['#1f5a45', '#7a2431', '#22406b', '#85560f', '#5b2f5e', '#155e63', '#9a3f1d', '#3e4c59']

/** Every document keeps one colour, so you recognise it in the library, the chat list and the chat */
function cloth(documentId: number): React.CSSProperties {
  return { '--cloth': CLOTHS[documentId % CLOTHS.length] } as React.CSSProperties
}

interface BookCoverProps {
  documentId: number
  filename: string
  pages?: number
  isBusy?: boolean // being read, so a page keeps turning
}

/** A document as a book. Inside a .book-item it opens a little under the mouse. */
export function BookCover({ documentId, filename, pages, isBusy }: BookCoverProps) {
  return (
    <div className={cn('book', isBusy && 'book-busy')} style={cloth(documentId)}>
      <div className="book-paper" />
      {isBusy && <div className="book-leaf" />}
      <div className="book-front flex flex-col justify-between p-[7%] pl-[16%] text-left">
        <p className="book-title line-clamp-5 break-words font-serif font-semibold leading-snug" title={filename}>
          {withoutPdf(filename)}
        </p>
        {!!pages && <p className="text-xs text-white/90">{pages} {pages === 1 ? 'page' : 'pages'}</p>}
      </div>
    </div>
  )
}

/** The same book, small enough to stand beside a line of text */
export function BookIcon({ documentId, className }: { documentId: number; className?: string }) {
  return (
    <span
      className={cn('book-icon inline-block h-5 w-3.5 shrink-0 rounded-[2px]', className)}
      style={cloth(documentId)}
      aria-hidden
    />
  )
}

interface BookFanProps {
  front?: Pick<Document, 'id' | 'filename' | 'page_count'> // without it, all three books are blank
  className?: string
  bookClassName?: string
}

/** Three books that come up one after another and stand like a fan */
export function BookFan({ front, className, bookClassName = 'w-24' }: BookFanProps) {
  const colour = front?.id ?? 0
  const blank = (offset: number) => (
    <div className="book" style={cloth(colour + offset)}>
      <div className="book-paper" />
      <div className="book-front" />
    </div>
  )
  const books = [
    { place: '-rotate-12 translate-x-1/3 translate-y-2', book: blank(1) },
    {
      place: 'book-item -translate-y-1',
      book: front ? <BookCover documentId={front.id} filename={front.filename} pages={front.page_count} /> : blank(0),
    },
    { place: 'rotate-12 -translate-x-1/3 translate-y-2', book: blank(2) },
  ]
  return (
    <div className={cn('flex items-end justify-center pb-4', className)}>
      {books.map(({ place, book }, index) => (
        <div key={place} className={cn('rise relative shrink-0', index === 1 && 'z-10')} style={{ animationDelay: `${index * 90}ms` }}>
          <div className={cn(bookClassName, place)}>{book}</div>
        </div>
      ))}
    </div>
  )
}
