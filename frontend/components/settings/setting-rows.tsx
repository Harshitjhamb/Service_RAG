'use client'

import { useId } from 'react'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Slider } from '@/components/ui/slider'
import { Switch } from '@/components/ui/switch'

interface RowProps {
  label: string
  hint: string
}

function RowText({ id, label, hint }: RowProps & { id: string }) {
  return (
    <div className="min-w-0">
      <p id={id} className="text-sm font-medium">{label}</p>
      <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>
    </div>
  )
}

interface SliderRowProps extends RowProps {
  value: number
  onChange: (value: number) => void
  min: number
  max: number
  step?: number
  format?: (value: number) => string
}

export function SliderRow({
  label,
  hint,
  value,
  onChange,
  format = (number) => number.toLocaleString(),
  ...range
}: SliderRowProps) {
  const id = useId()
  return (
    <div className="space-y-3 py-4 first:pt-0">
      <div className="flex items-start justify-between gap-4">
        <RowText id={id} label={label} hint={hint} />
        <span className="shrink-0 text-sm font-medium tabular-nums">{format(value)}</span>
      </div>
      <Slider aria-labelledby={id} value={[value]} onValueChange={([next]) => onChange(next)} {...range} />
    </div>
  )
}

interface SwitchRowProps extends RowProps {
  checked: boolean
  onChange: (checked: boolean) => void
}

export function SwitchRow({ label, hint, checked, onChange }: SwitchRowProps) {
  const id = useId()
  return (
    <div className="flex items-center justify-between gap-4 py-4">
      <RowText id={id} label={label} hint={hint} />
      <Switch aria-labelledby={id} checked={checked} onCheckedChange={onChange} />
    </div>
  )
}

interface SelectRowProps<T extends string> extends RowProps {
  value: T
  onChange: (value: T) => void
  options: { value: T; label: string }[]
}

export function SelectRow<T extends string>({ label, hint, value, onChange, options }: SelectRowProps<T>) {
  const id = useId()
  return (
    <div className="space-y-3 py-4 first:pt-0">
      <RowText id={id} label={label} hint={hint} />
      <Select value={value} onValueChange={(next) => onChange(next as T)}>
        <SelectTrigger aria-labelledby={id}><SelectValue /></SelectTrigger>
        <SelectContent>
          {options.map((option) => <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>)}
        </SelectContent>
      </Select>
    </div>
  )
}
