'use client'

import { isValidElement, memo } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter'
import { oneDark } from 'react-syntax-highlighter/dist/esm/styles/prism'
import { CopyButton } from './copy-button'

const components: Components = {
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

/** An answer, formatted */
export const Markdown = memo(function Markdown({ children }: { children: string }) {
  return (
    <div className="prose prose-sm max-w-none dark:prose-invert break-words leading-relaxed prose-blockquote:font-normal prose-blockquote:not-italic prose-p:first:mt-0 prose-p:last:mb-0 [&_blockquote_p]:before:content-none [&_blockquote_p]:after:content-none">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>{children}</ReactMarkdown>
    </div>
  )
})
