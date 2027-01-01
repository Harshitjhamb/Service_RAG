'use client'

import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { authApi } from '@/lib/api'

const MIN_PASSWORD = 8 // also enforced by the settings service

interface LoginFormProps {
  isSetup: boolean
  onSuccess: (username: string) => void
}

export function LoginForm({ isSetup, onSuccess }: LoginFormProps) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [repeated, setRepeated] = useState('')
  const [error, setError] = useState('')
  const [isBusy, setIsBusy] = useState(false)

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (isSetup && password.length < MIN_PASSWORD) {
      setError(`Use a password of at least ${MIN_PASSWORD} characters.`)
      return
    }
    if (isSetup && password !== repeated) {
      setError('The passwords do not match.')
      return
    }
    setError('')
    setIsBusy(true)
    try {
      const user = await (isSetup ? authApi.setup : authApi.login)(username, password)
      onSuccess(user.username)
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
          <CardTitle>{isSetup ? 'Create your account' : 'Log in'}</CardTitle>
          {isSetup && (
            <CardDescription>
              It protects your documents and your OpenAI key. Only one account can be created.
            </CardDescription>
          )}
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="space-y-4">
            <div className="space-y-2">
              <label htmlFor="username" className="text-sm font-medium">Username</label>
              <Input
                id="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
                autoCapitalize="none"
                maxLength={64}
                autoFocus
                required
              />
            </div>
            <div className="space-y-2">
              <label htmlFor="password" className="text-sm font-medium">Password</label>
              <Input
                id="password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={isSetup ? 'new-password' : 'current-password'}
                maxLength={128}
                required
              />
            </div>
            {isSetup && (
              <div className="space-y-2">
                <label htmlFor="repeated" className="text-sm font-medium">Repeat password</label>
                <Input
                  id="repeated"
                  type="password"
                  value={repeated}
                  onChange={(e) => setRepeated(e.target.value)}
                  autoComplete="new-password"
                  maxLength={128}
                  required
                />
              </div>
            )}
            {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
            <Button type="submit" className="w-full" disabled={isBusy}>
              {isSetup ? 'Create account' : 'Log in'}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
