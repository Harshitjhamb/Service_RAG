'use client'

import toast from 'react-hot-toast'
import { Copy } from 'lucide-react'
import { Button } from '@/components/ui/button'

/** The recovery code, which the server can show only once */
export function RecoveryCode({ code }: { code: string }) {
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code)
      toast.success('Recovery code copied')
    } catch {
      toast.error('Could not copy. Please write the code down.')
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 rounded-md border bg-muted p-3">
        <code id="recovery-code" className="flex-1 select-all break-all font-mono text-sm">{code}</code>
        <Button type="button" variant="ghost" size="icon" aria-label="Copy recovery code" onClick={copy}>
          <Copy size={16} />
        </Button>
      </div>
      <p className="text-sm text-muted-foreground">
        If you forget your password, this code lets you set a new one. It is shown only now and works once,
        so keep it somewhere safe. Any earlier code no longer works.
      </p>
    </div>
  )
}
