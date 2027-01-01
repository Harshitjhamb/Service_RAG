import { Plus } from 'lucide-react'
import { BookFan } from '@/components/book-cover'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { cn, withoutPdf } from '@/lib/utils'

interface AddButtonsProps {
  onChooseFiles: () => void
  onChooseFromDrive?: () => void // missing when Google Drive is not set up
}

/** The places a document can come from, beside the documents that are there */
export function AddTile({ isList, onChooseFiles, onChooseFromDrive }: AddButtonsProps & { isList: boolean }) {
  const button = cn(
    'flex flex-1 items-center justify-center gap-2 rounded-md border-2 border-dashed border-input text-sm font-medium text-muted-foreground transition-colors hover:border-primary hover:bg-primary/5 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
    !isList && 'flex-col',
  )
  return (
    <li>
      <div className={cn('flex gap-2', isList ? 'h-14' : 'aspect-[3/4] flex-col')}>
        <button className={button} onClick={onChooseFiles}>
          <Plus size={isList ? 18 : 24} />
          Add PDFs
        </button>
        {onChooseFromDrive && (
          <button className={button} onClick={onChooseFromDrive}>
            <DriveLogo className={isList ? 'h-4' : 'h-5'} />
            Google Drive
          </button>
        )}
      </div>
    </li>
  )
}

/** What the page shows before the first upload */
export function EmptyLibrary({ maxUploadMb, onChooseFiles, onChooseFromDrive }: AddButtonsProps & { maxUploadMb: number }) {
  return (
    <div className="mx-auto flex min-h-full max-w-md flex-col items-center justify-center px-4 py-10 text-center">
      <BookFan />
      <h2 className="mt-6 font-serif text-3xl font-semibold leading-tight tracking-tight">Upload your first document</h2>
      <p className="mt-2 text-muted-foreground">
        Drop a PDF anywhere on this page, or choose one. Each file can be up to {maxUploadMb} MB.
      </p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        <Button onClick={onChooseFiles}>
          <Plus size={16} className="mr-2" />
          Choose PDFs
        </Button>
        {onChooseFromDrive && (
          <Button variant="outline" className="bg-card" onClick={onChooseFromDrive}>
            <DriveLogo className="mr-2 h-4" />
            Google Drive
          </Button>
        )}
      </div>
    </div>
  )
}

export interface UploadProgress {
  step: 'download' | 'upload' // a file from Google Drive is downloaded first
  percent: number
}

interface UploadTileProps {
  name: string
  progress?: UploadProgress // missing while it waits for the files before it
  isList: boolean
}

/** A file on its way to the library */
export function UploadTile({ name, progress, isList }: UploadTileProps) {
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
      <p role="status" className="text-xs text-muted-foreground">{describe(progress)}</p>
      <Progress value={progress?.percent ?? 0} className="h-1" aria-label={`Upload of ${name}`} />
    </li>
  )
}

function describe(progress?: UploadProgress): string {
  if (!progress) return 'Waiting'
  if (progress.step === 'download') return `Getting it from Drive, ${progress.percent}%`
  return progress.percent < 100 ? `Uploading, ${progress.percent}%` : 'Saving'
}

function DriveLogo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 87.3 78" className={cn('w-auto shrink-0', className)} aria-hidden>
      <path fill="#0066da" d="m6.6 66.85 3.85 6.65c.8 1.4 1.95 2.5 3.3 3.3l13.75-23.8h-27.5c0 1.55.4 3.1 1.2 4.5z" />
      <path fill="#00ac47" d="m43.65 25-13.75-23.8c-1.35.8-2.5 1.9-3.3 3.3l-25.4 44a9.06 9.06 0 0 0-1.2 4.5h27.5z" />
      <path fill="#ea4335" d="m73.55 76.8c1.35-.8 2.5-1.9 3.3-3.3l1.6-2.75 7.65-13.25c.8-1.4 1.2-2.95 1.2-4.5h-27.502l5.852 11.5z" />
      <path fill="#00832d" d="m43.65 25 13.75-23.8c-1.35-.8-2.9-1.2-4.5-1.2h-18.5c-1.6 0-3.15.45-4.5 1.2z" />
      <path fill="#2684fc" d="m59.8 53h-32.3l-13.75 23.8c1.35.8 2.9 1.2 4.5 1.2h50.8c1.6 0 3.15-.45 4.5-1.2z" />
      <path fill="#ffba00" d="m73.4 26.5-12.7-22c-.8-1.4-1.95-2.5-3.3-3.3l-13.75 23.8 16.15 28h27.45c0-1.55-.4-3.1-1.2-4.5z" />
    </svg>
  )
}
