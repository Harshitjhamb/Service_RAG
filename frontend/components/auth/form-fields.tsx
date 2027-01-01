'use client'

import { useEffect, useState } from 'react'
import { Eye, EyeOff } from 'lucide-react'
import { Input } from '@/components/ui/input'
import { authApi, type SignUpCheck } from '@/lib/api'
import { cn } from '@/lib/utils'

const MIN_PASSWORD = 8 // also enforced by the settings service
const PAUSE_MS = 300 // without typing, before asking the server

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
  isOk?: boolean // shows a tick
  problem?: string | false // what is wrong, while typing
  button?: React.ReactNode // at the end of the field
}

export function Field({ id, label, isOk, problem, button, ...input }: FieldProps) {
  return (
    <div className="space-y-2">
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      <div className="relative">
        <Input
          id={id}
          required
          aria-invalid={!!problem}
          aria-describedby={problem ? `${id}-problem` : undefined}
          className={cn(
            'h-11 text-base transition-colors hover:border-ring sm:text-sm',
            (button || isOk) && 'pr-11',
            problem && 'border-destructive hover:border-destructive',
          )}
          {...input}
        />
        <div className="pointer-events-none absolute inset-y-0 right-0 flex w-11 items-center justify-center">
          {button ?? (isOk && !problem && <Tick className="h-4 w-4 text-primary" />)}
        </div>
      </div>
      {problem && <p id={`${id}-problem`} role="status" className="rise text-xs text-destructive">{problem}</p>}
    </div>
  )
}

/** A password the user already has */
export function PasswordField(props: FieldProps) {
  const [isVisible, setIsVisible] = useState(false)
  return (
    <Field
      type={isVisible ? 'text' : 'password'}
      autoComplete="current-password"
      maxLength={128}
      button={<ShowButton isVisible={isVisible} onClick={() => setIsVisible(!isVisible)} />}
      {...props}
    />
  )
}

function ShowButton({ isVisible, onClick }: { isVisible: boolean; onClick: () => void }) {
  const Icon = isVisible ? EyeOff : Eye
  return (
    <button
      type="button"
      aria-label={isVisible ? 'Hide password' : 'Show password'}
      onClick={onClick}
      className="pointer-events-auto rounded p-2 text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Icon key={String(isVisible)} size={16} className="ink" />
    </button>
  )
}

interface NewPasswordProps {
  label: string
  password: string
  repeated: string
  check: SignUpCheck | null // from useSignUpCheck
  onPassword: (value: string) => void
  onRepeated: (value: string) => void
}

export function NewPasswordFields({ label, password, repeated, check, onPassword, onRepeated }: NewPasswordProps) {
  const [isVisible, setIsVisible] = useState(false)
  const missing = MIN_PASSWORD - password.length
  const isEasy = missing <= 0 && check?.easy_to_guess
  const shared = { type: isVisible ? 'text' : 'password', autoComplete: 'new-password', maxLength: 128 }

  return (
    <>
      <div className="space-y-2">
        <Field
          id="new-password"
          label={label}
          value={password}
          onChange={(e) => onPassword(e.target.value)}
          problem={isEasy && 'Too easy to guess. Try a few unrelated words.'}
          button={<ShowButton isVisible={isVisible} onClick={() => setIsVisible(!isVisible)} />}
          {...shared}
        />
        <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground">
          <Rule isMet={missing <= 0}>
            {password && missing > 0
              ? `${missing} more ${missing === 1 ? 'character' : 'characters'}`
              : `At least ${MIN_PASSWORD} characters`}
          </Rule>
          <Rule isMet={isGoodPassword(password, check)}>Hard to guess</Rule>
        </ul>
      </div>
      <Field
        id="repeated"
        label={`Repeat ${label.toLowerCase()}`}
        value={repeated}
        onChange={(e) => onRepeated(e.target.value)}
        isOk={!!repeated && repeated === password}
        problem={!password.startsWith(repeated) && 'This is not the same password.'}
        {...shared}
      />
    </>
  )
}

function Rule({ isMet, children }: { isMet: boolean; children: React.ReactNode }) {
  return (
    <li className={cn('flex items-center gap-1.5 transition-colors', isMet && 'text-foreground')}>
      <span
        className={cn(
          'grid h-4 w-4 place-items-center rounded-full border border-input transition-colors',
          isMet && 'border-primary bg-primary text-primary-foreground',
        )}
      >
        {isMet && <Tick className="h-2.5 w-2.5" />}
      </span>
      {children}
      {isMet && <span className="sr-only">(done)</span>}
    </li>
  )
}

function Tick({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2.5" className={className} aria-hidden>
      <path className="tick" pathLength={1} d="M2.5 8.5l3.5 3.5 7.5-8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

interface SecurityQuestionProps {
  question: string
  answer: string
  onQuestion: (value: string) => void
  onAnswer: (value: string) => void
  autoFocus?: boolean
}

/** A list of questions. Choosing one folds the others away and asks for the answer. */
export function SecurityQuestionFields({ question, answer, onQuestion, onAnswer, autoFocus }: SecurityQuestionProps) {
  const choose = (text: string) => {
    onQuestion(text === question ? '' : text)
    onAnswer('')
  }

  return (
    <div className="space-y-2">
      <div role="group" aria-label="Security question" className="overflow-hidden rounded-md border border-input">
        {QUESTIONS.map((text, index) => {
          const isChosen = text === question
          return (
            <div
              key={text}
              className={cn(
                'grid transition-[grid-template-rows,visibility] duration-300 ease-out',
                question && !isChosen ? 'invisible grid-rows-[0fr]' : 'grid-rows-[1fr]',
              )}
            >
              <div className="overflow-hidden">
                <button
                  type="button"
                  autoFocus={autoFocus && index === 0}
                  aria-expanded={isChosen}
                  onClick={() => choose(text)}
                  className={cn(
                    'flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left text-sm transition-colors hover:bg-accent focus-visible:bg-accent focus-visible:outline-none',
                    isChosen && 'font-medium',
                    !question && index > 0 && 'border-t',
                  )}
                >
                  {text}
                  {isChosen && <span className="ink text-xs font-normal text-primary">Change</span>}
                </button>
              </div>
            </div>
          )
        })}
        {question && (
          <div className="rise px-3 pb-3 pt-1">
            <Input
              id="answer"
              aria-label="Your answer"
              placeholder="Your answer"
              value={answer}
              onChange={(e) => onAnswer(e.target.value)}
              className="h-11 text-base sm:text-sm"
              autoComplete="off"
              maxLength={128}
              required
              autoFocus
            />
          </div>
        )}
      </div>
      {question && <p className="rise text-xs text-muted-foreground">Give an answer that others cannot guess.</p>}
    </div>
  )
}

export function FormError({ message }: { message: string }) {
  return message ? <p role="alert" className="shake text-sm text-destructive">{message}</p> : null
}

/** What the server says about a username and a new password while they are typed */
export function useSignUpCheck(username: string, password: string) {
  const [check, setCheck] = useState<SignUpCheck | null>(null)
  const finished = password.length >= MIN_PASSWORD ? password : '' // a shorter one is not sent

  useEffect(() => {
    if (!username.trim()) return
    let isOld = false
    const timer = setTimeout(async () => {
      try {
        const result = await authApi.checkSignUp(username, finished)
        if (!isOld) setCheck({ ...result, easy_to_guess: finished ? result.easy_to_guess : undefined })
      } catch {
        // Only a help while typing. Sending the form checks again.
      }
    }, PAUSE_MS)
    return () => {
      isOld = true
      clearTimeout(timer)
    }
  }, [username, finished])

  return check
}

export function isGoodPassword(password: string, check: SignUpCheck | null) {
  return password.length >= MIN_PASSWORD && check?.easy_to_guess === false
}

/** Throws if a new password is too short or was not repeated correctly */
export function checkNewPassword(password: string, repeated: string) {
  if (password.length < MIN_PASSWORD) throw new Error(`Use a password of at least ${MIN_PASSWORD} characters.`)
  if (password !== repeated) throw new Error('The passwords do not match.')
}

/** Runs a form's request and keeps its error, until something changes in the form, and its busy state */
export function useSubmit(action: () => Promise<void>) {
  const [error, setError] = useState('')
  const [isBusy, setIsBusy] = useState(false)

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = event.currentTarget
    setError('')
    setIsBusy(true)
    try {
      await action()
    } catch (e: any) {
      setError(e.message)
      form.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
    } finally {
      setIsBusy(false)
    }
  }
  return { error, isBusy, form: { onSubmit: submit, onChange: () => setError('') } }
}
