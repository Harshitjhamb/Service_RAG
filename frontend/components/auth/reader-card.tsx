import { cn } from '@/lib/utils'

const ROW_HEIGHT = 68 // pixels
const MAX_LARGE = 20 // characters that fit on one line in large letters

interface ReaderCardProps {
  username: string
  passwordLength: number
  question: string
  isDone: { username: boolean; password: boolean; question: boolean }
}

/**
 * A library card that fills in while someone signs up. Every finished line gets a date stamp, and the card comes further
 * out of its pocket. Hidden from screen readers, because it only repeats the form.
 */
export function ReaderCard({ username, passwordLength, question, isDone }: ReaderCardProps) {
  const rows = [
    { label: 'Username', value: username, isDone: isDone.username },
    { label: 'Password', value: '•'.repeat(Math.min(passwordLength, MAX_LARGE)), isDone: isDone.password },
    { label: 'Security question', value: question, isDone: isDone.question },
  ]
  const done = rows.filter((row) => row.isDone).length
  const today = new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })

  return (
    <div aria-hidden className="relative max-w-md overflow-hidden px-3 pt-4">
      <div
        className={cn('reader-card px-6 pt-5', done === rows.length && 'reader-card-finished')}
        style={{ '--in-pocket': `${Math.max(0, rows.length - 1 - done) * ROW_HEIGHT}px` } as React.CSSProperties}
      >
        <p className="flex items-baseline justify-between border-b-2 border-[#22406b]/60 pb-2.5">
          <span className="font-serif text-xl font-semibold">Reader&apos;s card</span>
          <span className="text-xs font-medium text-[#4e564e]">Service_RAG</span>
        </p>
        {rows.map(({ label, value, isDone }, index) => (
          <div key={label} className="flex items-center gap-4 border-b border-[#22406b]/20" style={{ height: ROW_HEIGHT }}>
            <div className="min-w-0 flex-1">
              <p className="text-xs font-medium text-[#4e564e]">{label}</p>
              <p
                className={cn(
                  'font-serif italic',
                  value.length > MAX_LARGE
                    ? 'line-clamp-2 whitespace-pre-wrap break-words text-sm leading-[1.125rem]'
                    : 'h-7 whitespace-pre text-lg',
                )}
              >
                {Array.from(value).map((letter, place) => <span key={place} className="ink">{letter}</span>)}
              </p>
            </div>
            {isDone && <p className="stamp" style={{ rotate: `${[-6, 4, -3][index]}deg` }}>{today}</p>}
          </div>
        ))}
        <div className="h-10" />
      </div>
      <div className="reader-card-pocket" />
    </div>
  )
}
