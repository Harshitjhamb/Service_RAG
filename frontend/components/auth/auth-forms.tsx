'use client'

import { useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Brand } from '@/components/brand'
import { TextPageLinks } from '@/components/text-page'
import { ThemeToggle } from '@/components/theme-toggle'
import { Button } from '@/components/ui/button'
import { ExampleAnswer } from '@/components/auth/example-answer'
import { ReaderCard } from '@/components/auth/reader-card'
import { WelcomePanel, type Welcome } from '@/components/auth/welcome-panel'
import {
  checkNewPassword,
  Field,
  FormError,
  isGoodPassword,
  NewPasswordFields,
  PasswordField,
  SecurityQuestionFields,
  useSignUpCheck,
  useSubmit,
} from '@/components/auth/form-fields'
import { authApi, type User } from '@/lib/api'

type Screen = 'login' | 'signup' | 'forgot'

const WELCOME: Record<Screen, Welcome> = {
  login: { greeting: 'Welcome back', text: 'Your books have missed you.' },
  signup: { greeting: 'Welcome', text: 'Every book has an answer. Just ask it.' },
  forgot: { greeting: 'No worries', text: 'You will be back with your books in a minute.' },
}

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
  const { error, isBusy, form } = useSubmit(async () => onSuccess(await authApi.login(username, password)))

  return (
    <AuthCard title="Log in" welcome={WELCOME.login} name={username}>
      <form {...form} className="space-y-5">
        <UsernameField value={username} onChange={onUsername} />
        <PasswordField id="password" label="Password" value={password} onChange={(e) => setPassword(e.target.value)} />
        <FormError message={error} />
        <SubmitButton isBusy={isBusy} busyText="Logging in…">Log in</SubmitButton>
        <Button type="button" variant="link" className="w-full" onClick={() => onSwitch('forgot')}>
          Forgot password?
        </Button>
      </form>
      <SwitchLink text="New here?" link="Create an account" onClick={() => onSwitch('signup')} />
    </AuthCard>
  )
}

/** Two short steps, while the library card beside them fills in */
function SignUpForm({ username, needsCode, onUsername, onSuccess, onSwitch }: FormProps & { needsCode: boolean }) {
  const [isLastStep, setIsLastStep] = useState(false)
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [repeated, setRepeated] = useState('')
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState('')
  const check = useSignUpCheck(username, password)
  const isDone = {
    username: !!username.trim() && check?.username_taken === false,
    password: isGoodPassword(password, check) && repeated === password,
    question: !!question && answer.trim().length > 1,
  }

  const { error, isBusy, form } = useSubmit(async () => {
    checkNewPassword(password, repeated)
    if (isLastStep) {
      onSuccess(await authApi.signUp({ username, password, question, answer, code }))
      return
    }
    // Asked again, because the last letters may be newer than the check
    const { username_taken, easy_to_guess } = await authApi.checkSignUp(username, password)
    if (username_taken) throw new Error('Choose another username to continue.')
    if (easy_to_guess) throw new Error('Choose another password to continue.')
    setIsLastStep(true)
  })

  return (
    <AuthCard
      welcome={WELCOME.signup}
      name={username}
      title={isLastStep ? 'Choose a security question' : 'Create an account'}
      description={isLastStep
        ? 'Your answer lets you set a new password if you forget yours.'
        : 'Your documents and chats are visible only to you.'}
      progress={<Progress step={isLastStep ? 2 : 1} done={Object.values(isDone).filter(Boolean).length} />}
      aside={<ReaderCard username={username} passwordLength={password.length} question={question} isDone={isDone} />}
    >
      <form {...form} className="space-y-5">
        {/* The first step stays in the page, so that password managers see what to save */}
        <div hidden={isLastStep} className="space-y-5 duration-300 animate-in fade-in-0 slide-in-from-left-6">
          <UsernameField
            value={username}
            onChange={onUsername}
            isOk={isDone.username}
            problem={!!username.trim() && check?.username_taken && 'This username is taken.'}
          />
          <NewPasswordFields
            label="Password"
            password={password}
            repeated={repeated}
            check={check}
            onPassword={setPassword}
            onRepeated={setRepeated}
          />
        </div>
        {isLastStep && (
          <div className="space-y-5 duration-300 animate-in fade-in-0 slide-in-from-right-6">
            <SecurityQuestionFields
              question={question}
              answer={answer}
              onQuestion={setQuestion}
              onAnswer={setAnswer}
              autoFocus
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
          </div>
        )}
        <FormError message={error} />
        <div className="flex gap-3">
          {isLastStep && (
            <Button type="button" variant="outline" className="h-11" onClick={() => setIsLastStep(false)}>
              <ArrowLeft size={16} className="mr-1.5" /> Back
            </Button>
          )}
          <SubmitButton isBusy={isBusy} busyText={isLastStep ? 'Signing up…' : 'Checking…'}>
            {isLastStep ? 'Sign up' : 'Continue'}
          </SubmitButton>
        </div>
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
  const check = useSignUpCheck(username, password)
  const { error, isBusy, form } = useSubmit(async () => {
    if (!question) {
      setQuestion(await authApi.getSecurityQuestion(username))
      return
    }
    checkNewPassword(password, repeated)
    onSuccess(await authApi.resetPassword({ username, answer, password }))
  })

  return (
    <AuthCard
      welcome={WELCOME.forgot}
      name={username}
      title="Reset your password"
      description={question
        ? 'Answer your security question and choose a new password.'
        : 'Enter your username to see your security question.'}
    >
      <form {...form} className="space-y-5">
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
              check={check}
              onPassword={setPassword}
              onRepeated={setRepeated}
            />
          </>
        ) : (
          <UsernameField value={username} onChange={onUsername} />
        )}
        <FormError message={error} />
        <SubmitButton isBusy={isBusy} busyText="One moment…">{question ? 'Reset password' : 'Continue'}</SubmitButton>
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
  const { error, isBusy, form } = useSubmit(async () => {
    await authApi.setSecurityQuestion({ question, answer })
    onSaved()
  })

  return (
    <AuthCard
      title="Choose a security question"
      description="Your answer lets you set a new password if you forget yours."
    >
      <form {...form} className="space-y-5">
        <SecurityQuestionFields
          question={question}
          answer={answer}
          onQuestion={setQuestion}
          onAnswer={setAnswer}
        />
        <FormError message={error} />
        <SubmitButton isBusy={isBusy} busyText="Saving…">Save and continue</SubmitButton>
      </form>
      <SwitchLink text="Not now?" link="Log out" onClick={onLogout} />
    </AuthCard>
  )
}

/** How far signing up is, as pages of a book */
function Progress({ step, done }: { step: 1 | 2; done: number }) {
  return (
    <div className="mb-6 flex items-center gap-3 text-xs text-muted-foreground">
      <div aria-hidden className="page-strip h-2.5 flex-1 overflow-hidden rounded-[3px]">
        <div
          className="page-strip-mark h-full origin-left transition-transform duration-500 ease-out"
          style={{ transform: `scaleX(${done / 3})` }}
        />
      </div>
      Step {step} of 2
    </div>
  )
}

interface AuthCardProps {
  welcome?: Welcome
  name?: string
  title: string
  description?: string
  progress?: React.ReactNode
  aside?: React.ReactNode // beside the form on large screens
  children: React.ReactNode
}

function AuthCard(props: AuthCardProps) {
  const { welcome = WELCOME.login, name = '', title, description, progress, aside = <ExampleAnswer />, children } = props
  return (
    <div className="flex min-h-dvh">
      <WelcomePanel {...welcome} name={name.trim()}>{aside}</WelcomePanel>
      <div className="relative flex min-w-0 flex-1 flex-col items-center justify-center overflow-x-clip px-5 py-16">
        <ThemeToggle size="icon" className="absolute right-4 top-4 text-muted-foreground" />
        <div className="w-full max-w-sm">
          <div className="mb-10 lg:hidden"><Brand /></div>
          {progress}
          <div key={title} className="rise">
            <h1 className="font-serif text-3xl font-semibold tracking-tight">{title}</h1>
            {description && <p className="mt-2 text-sm text-muted-foreground">{description}</p>}
          </div>
          <div className="mt-7">{children}</div>
        </div>
        <div className="absolute inset-x-0 bottom-5"><TextPageLinks /></div>
      </div>
    </div>
  )
}

interface UsernameProps {
  value: string
  onChange: (value: string) => void
  isOk?: boolean
  problem?: string | false
}

function UsernameField({ value, onChange, ...state }: UsernameProps) {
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
      {...state}
    />
  )
}

function SubmitButton({ isBusy, busyText, children }: { isBusy: boolean; busyText: string; children: React.ReactNode }) {
  return (
    <Button type="submit" className="h-11 w-full transition active:scale-[0.98]" disabled={isBusy}>
      {isBusy ? busyText : children}
    </Button>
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
