'use client'

import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, NewPasswordFields, newPasswordProblem } from '@/components/auth/password-fields'
import { authApi, type LoggedIn } from '@/lib/api'

const SCREENS = {
  setup: {
    title: 'Create your account',
    description: 'It protects your documents and your OpenAI key. Only one account can be created.',
    button: 'Create account',
  },
  login: { title: 'Log in', description: '', button: 'Log in' },
  recover: {
    title: 'Reset your password',
    description: 'Enter the recovery code you saved and choose a new password. This logs you out on every other device.',
    button: 'Reset password',
  },
}

interface LoginFormProps {
  isSetup: boolean
  onSuccess: (user: LoggedIn) => void
}

export function LoginForm({ isSetup, onSuccess }: LoginFormProps) {
  const [isRecovering, setIsRecovering] = useState(false)
  const [username, setUsername] = useState('')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [repeated, setRepeated] = useState('')
  const [error, setError] = useState('')
  const [isBusy, setIsBusy] = useState(false)

  const mode = isSetup ? 'setup' : isRecovering ? 'recover' : 'login'
  const screen = SCREENS[mode]

  const switchTo = (recovering: boolean) => {
    setIsRecovering(recovering)
    setPassword('')
    setRepeated('')
    setError('')
  }

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    const problem = mode === 'login' ? '' : newPasswordProblem(password, repeated)
    setError(problem)
    if (problem) return

    setIsBusy(true)
    try {
      onSuccess(mode === 'recover'
        ? await authApi.recover(code, password)
        : await authApi[mode](username, password))
    } catch (e: any) {
      setError(e.message)
      setIsBusy(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-muted p-4">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <p className="text-sm font-semibold text-muted-foreground">Service_RAG</p>
          <CardTitle>{screen.title}</CardTitle>
          {screen.description && <CardDescription>{screen.description}</CardDescription>}
        </CardHeader>
        <CardContent>
          <form key={mode} onSubmit={submit} className="space-y-4">
            {mode === 'recover' ? (
              <Field
                id="code"
                label="Recovery code"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="XXXX-XXXX-XXXX-XXXX-XXXX"
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                autoFocus
              />
            ) : (
              <Field
                id="username"
                label="Username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
                autoCapitalize="none"
                maxLength={64}
                autoFocus
              />
            )}
            {mode === 'login' ? (
              <Field
                id="password"
                label="Password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                maxLength={128}
              />
            ) : (
              <NewPasswordFields
                label={mode === 'setup' ? 'Password' : 'New password'}
                password={password}
                repeated={repeated}
                onPassword={setPassword}
                onRepeated={setRepeated}
              />
            )}
            {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
            <Button type="submit" className="w-full" disabled={isBusy}>{screen.button}</Button>
            {mode === 'login' && (
              <Button type="button" variant="link" className="w-full" onClick={() => switchTo(true)}>
                Forgot password?
              </Button>
            )}
            {mode === 'recover' && (
              <>
                <p className="text-xs text-muted-foreground">
                  No code? On the computer running Service_RAG, run{' '}
                  <code className="break-all">docker exec -it service_rag-settings python reset_password.py</code>
                </p>
                <Button type="button" variant="link" className="w-full" onClick={() => switchTo(false)}>
                  Back to log in
                </Button>
              </>
            )}
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
