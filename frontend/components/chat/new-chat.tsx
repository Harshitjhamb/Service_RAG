import { BookCover, BookFan } from '@/components/book-cover'
import { Button } from '@/components/ui/button'
import type { Document, Section } from '@/lib/api'
import { formatPages } from '@/lib/utils'

const SUGGESTIONS = [
  'Summarise this document',
  'What are the most important points?',
  'Which topics does it cover?',
]

const MAX_CHAPTERS = 5

/** The longest chapters, which leaves out covers, prefaces and indexes */
function mainChapters(sections: Section[]): Section[] {
  const chapters = sections.length === 1 && sections[0].sections.length > 0 ? sections[0].sections : sections
  const longest = new Set(
    [...chapters].sort((a, b) => (b.end - b.start) - (a.end - a.start)).slice(0, MAX_CHAPTERS),
  )
  return chapters.filter((chapter) => longest.has(chapter))
}

interface NewChatProps {
  document: Document
  sections: Section[] | null // null while they load
  canAsk: boolean
  onAsk: (question: string) => void
  onOpenContents: () => void
}

/** What a chat shows before its first question */
export function NewChat({ document, sections, canAsk, onAsk, onOpenContents }: NewChatProps) {
  const chapters = mainChapters(sections ?? [])
  return (
    <div className="mx-auto grid min-h-full max-w-3xl content-center gap-x-12 gap-y-7 px-4 py-10 md:grid-cols-[12.5rem_1fr] md:px-6">
      <div key={document.id} className="book-item rise w-32 md:w-full">
        <BookCover documentId={document.id} filename={document.filename} pages={document.page_count} />
      </div>
      <div className="min-w-0">
        <h2 className="font-serif text-3xl font-semibold leading-tight tracking-tight">What would you like to know?</h2>
        <p className="mt-2 text-muted-foreground">Every answer shows the pages it is based on.</p>
        <div className="mt-5 flex flex-wrap gap-2">
          {SUGGESTIONS.map((question) => (
            <Button key={question} variant="outline" size="sm" className="bg-card" disabled={!canAsk} onClick={() => onAsk(question)}>
              {question}
            </Button>
          ))}
        </div>
        {chapters.length > 0 && (
          <div className="rise mt-7">
            <h3 className="mb-1 text-sm font-semibold">Or pick a section to summarise</h3>
            <ul className="text-sm">
              {chapters.map(({ id, title, start, end }) => (
                <li key={id}>
                  <button
                    className="group -mx-2 flex w-[calc(100%+1rem)] items-baseline gap-2 rounded-md px-2 py-1.5 text-left hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none"
                    disabled={!canAsk}
                    onClick={() => onAsk(`Summarise "${title}"`)}
                  >
                    <span className="min-w-0 break-words">{title}</span>
                    <span className="leader" />
                    <span className="shrink-0 tabular-nums text-muted-foreground group-hover:text-foreground">
                      {formatPages(start, end)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            <button className="py-1.5 text-sm font-medium text-primary hover:underline" onClick={onOpenContents}>
              See all contents
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

/** What the chat shows while there is no document to ask about */
export function NoDocuments({ onNavigateToDocuments }: { onNavigateToDocuments: () => void }) {
  return (
    <div className="mx-auto flex min-h-full max-w-md flex-col items-center justify-center px-4 py-10 text-center">
      <BookFan />
      <h2 className="mt-6 font-serif text-3xl font-semibold leading-tight tracking-tight">Add a document to start</h2>
      <p className="mt-2 text-muted-foreground">
        Upload a PDF, from a one-page letter to a 1,000-page book. Then ask questions about it here.
      </p>
      <Button className="mt-6" onClick={onNavigateToDocuments}>Go to documents</Button>
    </div>
  )
}
