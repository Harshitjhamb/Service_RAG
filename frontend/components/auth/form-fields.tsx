'use client'

import { useState } from 'react'
import { ChevronDown } from 'lucide-react'
import { Input } from '@/components/ui/input'

const MIN_PASSWORD = 8 // also enforced by the settings service

const QUESTIONS = [
  'What was the name of your first pet?',
  'What was the name of your first school?',
  'What was your childhood nickname?',
  'Who was your favourite teacher?',
  'What was the model of your first phone?',
  'In which city did your parents meet?',
]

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
      <div className="space-y-1">
        <Field
          id="new-password"
          label={label}
          type="password"
          value={password}
          onChange={(e) => onPassword(e.target.value)}
          autoComplete="new-password"
          maxLength={128}
        />
        <p className="text-xs text-muted-foreground">
          At least {MIN_PASSWORD} characters, and not a common password such as Password123.
        </p>
      </div>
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

interface SecurityQuestionProps {
  question: string
  answer: string
  onQuestion: (value: string) => void
  onAnswer: (value: string) => void
}

export function SecurityQuestionFields({ question, answer, onQuestion, onAnswer }: SecurityQuestionProps) {
  return (
    <>
      <div className="space-y-2">
        <label htmlFor="question" className="text-sm font-medium">Security question</label>
        <div className="relative">
          <select
            id="question"
            value={question}
            onChange={(e) => onQuestion(e.target.value)}
            className="h-10 w-full appearance-none rounded-md border border-input bg-background pl-3 pr-9 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            required
          >
            <option value="" disabled>Choose a question</option>
            {QUESTIONS.map((text) => <option key={text}>{text}</option>)}
          </select>
          <ChevronDown size={16} className="pointer-events-none absolute right-3 top-3 text-muted-foreground" />
        </div>
      </div>
      <div className="space-y-1">
        <Field
          id="answer"
          label="Your answer"
          value={answer}
          onChange={(e) => onAnswer(e.target.value)}
          autoComplete="off"
          maxLength={128}
        />
        <p className="text-xs text-muted-foreground">
          You need it if you forget your password. Choose something others cannot guess.
        </p>
      </div>
    </>
  )
}

export function FormError({ message }: { message: string }) {
  return message ? <p role="alert" className="text-sm text-destructive">{message}</p> : null
}

/** Throws if a new password is too short or was not repeated correctly */
export function checkNewPassword(password: string, repeated: string) {
  if (password.length < MIN_PASSWORD) throw new Error(`Use a password of at least ${MIN_PASSWORD} characters.`)
  if (password !== repeated) throw new Error('The passwords do not match.')
}

/** Runs a form's request, keeping its error and busy state */
export function useSubmit(action: () => Promise<void>) {
  const [error, setError] = useState('')
  const [isBusy, setIsBusy] = useState(false)

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setError('')
    setIsBusy(true)
    try {
      await action()
    } catch (e: any) {
      setError(e.message)
    } finally {
      setIsBusy(false)
    }
  }
  return { error, isBusy, submit }
}
