import { BookFan } from '@/components/book-cover'
import { Button } from '@/components/ui/button'
import type { Document } from '@/lib/api'

const SUGGESTIONS = [
  'Summarise this document',
  'What are the most important points?',
  'Which topics does it cover?',
]

interface NewChatProps {
  document: Document
  canAsk: boolean
  onAsk: (question: string) => void
}

/** What a chat shows before its first question */
export function NewChat({ document, canAsk, onAsk }: NewChatProps) {
  return (
    <div className="mx-auto grid min-h-full max-w-4xl content-center gap-x-12 gap-y-7 px-4 py-10 md:px-6 lg:grid-cols-[18rem_1fr]">
      <BookFan key={document.id} front={document} className="-space-x-10 self-center lg:-space-x-12" bookClassName="w-28 lg:w-40" />
      <div className="min-w-0 self-center">
        <h2 className="font-serif text-3xl font-semibold leading-tight tracking-tight">What would you like to know?</h2>
        <p className="mt-2 text-muted-foreground">Every answer shows the pages it is based on.</p>
        <div className="mt-5 flex flex-wrap gap-2">
          {SUGGESTIONS.map((question) => (
            <Button key={question} variant="outline" size="sm" className="bg-card" disabled={!canAsk} onClick={() => onAsk(question)}>
              {question}
            </Button>
          ))}
        </div>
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
