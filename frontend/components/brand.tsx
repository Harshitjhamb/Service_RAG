import { Library } from 'lucide-react'

export function Brand() {
  return (
    <span className="flex items-center gap-2.5 text-base font-semibold tracking-tight">
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground">
        <Library size={18} />
      </span>
      Service_RAG
    </span>
  )
}
