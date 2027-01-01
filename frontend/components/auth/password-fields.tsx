'use client'

import { Input } from '@/components/ui/input'

const MIN_PASSWORD = 8 // also enforced by the settings service

interface FieldProps extends React.InputHTMLAttributes<HTMLInputElement> {
  id: string
  label: string
}

export function Field({ id, label, ...input }: FieldProps) {
  return (
    <div className="space-y-2">
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      <Input id={id} required {...input} />
    </div>
  )
}

interface NewPasswordProps {
  label: string
  password: string
  repeated: string
  onPassword: (value: string) => void
  onRepeated: (value: string) => void
}

export function NewPasswordFields({ label, password, repeated, onPassword, onRepeated }: NewPasswordProps) {
  return (
    <>
      <Field
        id="new-password"
        label={label}
        type="password"
        value={password}
        onChange={(e) => onPassword(e.target.value)}
        autoComplete="new-password"
        maxLength={128}
      />
      <Field
        id="repeated"
        label={`Repeat ${label.toLowerCase()}`}
        type="password"
        value={repeated}
        onChange={(e) => onRepeated(e.target.value)}
        autoComplete="new-password"
        maxLength={128}
      />
    </>
  )
}

/** What is wrong with a new password, or an empty string */
export function newPasswordProblem(password: string, repeated: string): string {
  if (password.length < MIN_PASSWORD) return `Use a password of at least ${MIN_PASSWORD} characters.`
  if (password !== repeated) return 'The passwords do not match.'
  return ''
}
