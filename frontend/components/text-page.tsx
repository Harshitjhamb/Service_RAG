import { Brand } from '@/components/brand'
import { ThemeToggle } from '@/components/theme-toggle'

const QUESTIONS = 'https://github.com/Harshitjhamb/Service_RAG/issues'

interface TextPageProps {
  title: string
  updated: string
  children: React.ReactNode
}

/** A page to read, which needs no login. Google asks for these before an app may open Google Drive. */
export function TextPage({ title, updated, children }: TextPageProps) {
  return (
    <div className="mx-auto min-h-dvh max-w-2xl px-5 py-6">
      <header className="flex items-center justify-between">
        <a href="/" className="rounded-md"><Brand /></a>
        <ThemeToggle size="icon" className="text-muted-foreground" />
      </header>
      <main className="prose mt-12 max-w-none prose-headings:font-serif prose-headings:font-semibold prose-headings:tracking-tight prose-h1:mb-2 prose-h1:text-3xl prose-h2:mt-10 prose-h2:text-xl">
        <h1>{title}</h1>
        <p className="mt-0 text-sm text-muted-foreground">Last updated {updated}</p>
        {children}
        <h2>Questions</h2>
        <p>
          Ask whoever gave you this site&apos;s address, or <a href={QUESTIONS}>open an issue on GitHub</a>. Everyone can
          read those issues, so leave out anything private.
        </p>
      </main>
      <footer className="mt-12 border-t py-6"><TextPageLinks /></footer>
    </div>
  )
}

export function TextPageLinks() {
  return (
    <nav aria-label="About this site" className="flex justify-center gap-6 text-sm text-muted-foreground">
      <a href="/privacy" className="hover:text-foreground hover:underline">Privacy</a>
      <a href="/terms" className="hover:text-foreground hover:underline">Terms</a>
    </nav>
  )
}
