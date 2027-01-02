'use client'

import { createContext, isValidElement, memo, useContext } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter'
import { oneDark } from 'react-syntax-highlighter/dist/esm/styles/prism'
import { cn } from '@/lib/utils'
import { CopyButton } from './copy-button'

interface OpenPagesValue {
  pages: number // in the document
  open: (start: number, end: number) => void
}

/** Without it, the pages an answer names are plain text */
export const OpenPages = createContext<OpenPagesValue | null>(null)

const PAGES = /\bpages? (\d+)(?: ?(?:-|–|to) ?(\d+))?/gi // "page 7" and "pages 7-9"
const PAGES_LINK = /^#pages-(\d+)-(\d+)$/

interface TextNode {
  type: string
  value?: string
  url?: string
  children?: TextNode[]
}

/** Turns the pages an answer names into links */
function linkPages() {
  const visit = (node: TextNode) => {
    if (node.type === 'link') return
    node.children = node.children?.flatMap((child) => {
      visit(child)
      if (child.type !== 'text' || !child.value) return [child]
      const parts: TextNode[] = []
      let end = 0
      for (const match of Array.from(child.value.matchAll(PAGES))) {
        const url = `#pages-${match[1]}-${match[2] ?? match[1]}`
        parts.push({ type: 'text', value: child.value.slice(end, match.index) })
        parts.push({ type: 'link', url, children: [{ type: 'text', value: match[0] }] })
        end = match.index! + match[0].length
      }
      return [...parts, { type: 'text', value: child.value.slice(end) }]
    })
  }
  return visit
}

function Link({ href, children }: { href?: string; children?: React.ReactNode }) {
  const book = useContext(OpenPages)
  const match = PAGES_LINK.exec(href ?? '')
  if (!match) return <a href={href}>{children}</a>
  const [start, end] = [Number(match[1]), Number(match[2])]
  if (!book || start < 1 || start > book.pages) return <>{children}</>
  return (
    // Not a button, which could not share a line break with the text around it
    <a
      href={href}
      title="Open in the document"
      onClick={(event) => {
        event.preventDefault()
        book.open(start, end)
      }}
      className="rounded-sm underline decoration-highlight-edge decoration-2 underline-offset-4 transition-colors hover:bg-highlight/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {children}
    </a>
  )
}

const components: Components = {
  a: ({ href, children }) => <Link href={href}>{children}</Link>,
  // A code block is a <pre> that holds one <code className="language-...">
  pre({ children }) {
    if (!isValidElement<{ className?: string; children?: React.ReactNode }>(children)) return <pre>{children}</pre>
    const { className = '', children: code } = children.props
    return <CodeBlock language={/language-(\w+)/.exec(className)?.[1]} code={String(code).replace(/\n$/, '')} />
  },
  table({ children }) {
    return (
      <div className="my-4 overflow-x-auto rounded-md border">
        <table className="m-0">{children}</table>
      </div>
    )
  },
  th({ children }) {
    return <th className="bg-muted px-3 py-2 text-left text-foreground">{children}</th>
  },
  td({ children }) {
    return <td className="px-3 py-2">{children}</td>
  },
}

function CodeBlock({ language, code }: { language?: string; code: string }) {
  return (
    <div className="not-prose relative my-4">
      <SyntaxHighlighter
        style={oneDark}
        language={language ?? 'text'}
        PreTag="div"
        customStyle={{ margin: 0, borderRadius: 'var(--radius)', fontSize: '0.8125rem' }}
      >
        {code}
      </SyntaxHighlighter>
      <CopyButton text={code} label="Copy code" className="absolute right-1.5 top-1.5 text-gray-400 hover:bg-white/10 hover:text-white" />
    </div>
  )
}

/** An answer, formatted. isWriting marks the place where more text is coming. */
export const Markdown = memo(function Markdown({ children, isWriting }: { children: string; isWriting?: boolean }) {
  return (
    <div
      className={cn(
        'prose max-w-none break-words font-serif leading-[1.7] prose-headings:font-semibold prose-h1:text-xl prose-h2:text-xl prose-h3:text-lg prose-blockquote:font-normal prose-blockquote:not-italic prose-table:font-sans prose-p:first:mt-0 prose-p:last:mb-0 [&_blockquote_p]:before:content-none [&_blockquote_p]:after:content-none',
        isWriting && 'is-writing',
      )}
    >
      <ReactMarkdown remarkPlugins={[remarkGfm, linkPages]} components={components}>{children}</ReactMarkdown>
    </div>
  )
})
