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

/** Three blank books, for an empty library */
export function BookFan() {
  return (
    <div aria-hidden className="flex items-end justify-center pb-4">
      {['-rotate-12 translate-x-8 translate-y-2', 'z-10 -translate-y-1', 'rotate-12 -translate-x-8 translate-y-2'].map((place, index) => (
        <div key={place} className="rise" style={{ animationDelay: `${index * 90}ms` }}>
          <div className={cn('book relative w-24', place)} style={cloth([1, 0, 2][index])}>
            <div className="book-paper" />
            <div className="book-front" />
          </div>
        </div>
      ))}
    </div>
  )
}
