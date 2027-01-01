'use client'

import { useState } from 'react'
import { Brand } from '@/components/brand'
import { TextPageLinks } from '@/components/text-page'
import { ThemeToggle } from '@/components/theme-toggle'
import { Button } from '@/components/ui/button'
import { WelcomePanel } from '@/components/auth/welcome-panel'
import {
  checkNewPassword,
  Field,
  FormError,
  NewPasswordFields,
  SecurityQuestionFields,
  useSubmit,
} from '@/components/auth/form-fields'
import { authApi, type User } from '@/lib/api'

type Screen = 'login' | 'signup' | 'forgot'

interface AuthFormsProps {
  initialScreen: Screen
  needsCode: boolean // signing up needs an invite code
  onSuccess: (user: User) => void
}

/** Everything a visitor can do before logging in */
export function AuthForms({ initialScreen, needsCode, onSuccess }: AuthFormsProps) {
  const [screen, setScreen] = useState<Screen>(initialScreen)
  const [username, setUsername] = useState('') // kept when switching screens
  const props = { username, onUsername: setUsername, onSuccess, onSwitch: setScreen }

  if (screen === 'signup') return <SignUpForm {...props} needsCode={needsCode} />
  if (screen === 'forgot') return <ForgotPasswordForm {...props} />
  return <LogInForm {...props} />
}

interface FormProps {
  username: string
  onUsername: (username: string) => void
  onSuccess: (user: User) => void
  onSwitch: (screen: Screen) => void
}

function LogInForm({ username, onUsername, onSuccess, onSwitch }: FormProps) {
  const [password, setPassword] = useState('')
  const { error, isBusy, submit } = useSubmit(async () => onSuccess(await authApi.login(username, password)))

  return (
    <AuthCard title="Log in">
      <form onSubmit={submit} className="space-y-4">
        <UsernameField value={username} onChange={onUsername} />
        <Field
          id="password"
          label="Password"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="current-password"
          maxLength={128}
        />
        <FormError message={error} />
        <Button type="submit" className="w-full" disabled={isBusy}>Log in</Button>
        <Button type="button" variant="link" className="w-full" onClick={() => onSwitch('forgot')}>
          Forgot password?
        </Button>
      </form>
      <SwitchLink text="New here?" link="Create an account" onClick={() => onSwitch('signup')} />
    </AuthCard>
  )
}

function SignUpForm({ username, needsCode, onUsername, onSuccess, onSwitch }: FormProps & { needsCode: boolean }) {
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [repeated, setRepeated] = useState('')
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState('')
  const { error, isBusy, submit } = useSubmit(async () => {
    checkNewPassword(password, repeated)
    onSuccess(await authApi.signUp({ username, password, question, answer, code }))
  })

  return (
    <AuthCard title="Create an account" description="Your documents and chats are visible only to you.">
      <form onSubmit={submit} className="space-y-4">
        <UsernameField value={username} onChange={onUsername} />
        <NewPasswordFields
          label="Password"
          password={password}
          repeated={repeated}
          onPassword={setPassword}
          onRepeated={setRepeated}
        />
        <SecurityQuestionFields
          question={question}
          answer={answer}
          onQuestion={setQuestion}
          onAnswer={setAnswer}
        />
        {needsCode && (
          <Field
            id="code"
            label="Invite code"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            autoComplete="off"
            autoCapitalize="none"
            maxLength={128}
          />
        )}
        <FormError message={error} />
        <Button type="submit" className="w-full" disabled={isBusy}>Sign up</Button>
      </form>
      <SwitchLink text="Already have an account?" link="Log in" onClick={() => onSwitch('login')} />
    </AuthCard>
  )
}

function ForgotPasswordForm({ username, onUsername, onSuccess, onSwitch }: FormProps) {
  const [question, setQuestion] = useState('') // empty until the username is known
  const [answer, setAnswer] = useState('')
  const [password, setPassword] = useState('')
  const [repeated, setRepeated] = useState('')
  const { error, isBusy, submit } = useSubmit(async () => {
    if (!question) {
      setQuestion(await authApi.getSecurityQuestion(username))
      return
    }
    checkNewPassword(password, repeated)
    onSuccess(await authApi.resetPassword({ username, answer, password }))
  })

  return (
    <AuthCard
      title="Reset your password"
      description={question
        ? 'Answer your security question and choose a new password.'
        : 'Enter your username to see your security question.'}
    >
      <form onSubmit={submit} className="space-y-4">
        {question ? (
          <>
            <Field
              id="answer"
              label={question}
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
              autoComplete="off"
              maxLength={128}
              autoFocus
            />
            <NewPasswordFields
              label="New password"
              password={password}
              repeated={repeated}
              onPassword={setPassword}
              onRepeated={setRepeated}
            />
          </>
        ) : (
          <UsernameField value={username} onChange={onUsername} />
        )}
        <FormError message={error} />
        <Button type="submit" className="w-full" disabled={isBusy}>{question ? 'Reset password' : 'Continue'}</Button>
      </form>
      <SwitchLink text="Remember it?" link="Log in" onClick={() => onSwitch('login')} />
    </AuthCard>
  )
}

interface FirstQuestionProps {
  onSaved: () => void
  onLogout: () => void
}

/** For accounts that have no security question yet */
export function FirstSecurityQuestion({ onSaved, onLogout }: FirstQuestionProps) {
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState('')
  const { error, isBusy, submit } = useSubmit(async () => {
    await authApi.setSecurityQuestion({ question, answer })
    onSaved()
  })

  return (
    <AuthCard title="Choose a security question">
      <form onSubmit={submit} className="space-y-4">
        <SecurityQuestionFields
          question={question}
          answer={answer}
          onQuestion={setQuestion}
          onAnswer={setAnswer}
        />
        <FormError message={error} />
        <Button type="submit" className="w-full" disabled={isBusy}>Save and continue</Button>
      </form>
      <SwitchLink text="Not now?" link="Log out" onClick={onLogout} />
    </AuthCard>
  )
}

interface AuthCardProps {
  title: string
  description?: string
  children: React.ReactNode
}

function AuthCard({ title, description, children }: AuthCardProps) {
  return (
    <div className="flex min-h-dvh">
      <WelcomePanel />
      <div className="relative flex min-w-0 flex-1 flex-col items-center justify-center px-5 py-16">
        <ThemeToggle size="icon" className="absolute right-4 top-4 text-muted-foreground" />
        <div className="w-full max-w-sm">
          <div className="mb-10 lg:hidden"><Brand /></div>
          <h1 className="font-serif text-3xl font-semibold tracking-tight">{title}</h1>
          {description && <p className="mt-2 text-sm text-muted-foreground">{description}</p>}
          <div className="mt-7">{children}</div>
        </div>
        <div className="absolute inset-x-0 bottom-5"><TextPageLinks /></div>
      </div>
    </div>
  )
}

function UsernameField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <Field
      id="username"
      label="Username"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      autoComplete="username"
      autoCapitalize="none"
      maxLength={64}
      autoFocus
    />
  )
}

function SwitchLink({ text, link, onClick }: { text: string; link: string; onClick: () => void }) {
  return (
    <p className="mt-5 border-t pt-5 text-center text-sm text-muted-foreground">
      {text}{' '}
      <Button type="button" variant="link" className="h-auto p-0" onClick={onClick}>{link}</Button>
    </p>
  )
}
