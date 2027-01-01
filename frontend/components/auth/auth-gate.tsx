'use client'

import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { LoginForm } from '@/components/auth/login-form'
import { RecoveryCode } from '@/components/auth/recovery-code'
import { AUTH_EXPIRED, authApi, type AuthStatus } from '@/lib/api'
import { wsManager } from '@/lib/websocket'

interface Auth {
  username: string
  logout: () => Promise<void>
}

const AuthContext = createContext<Auth | null>(null)

export function useAuth(): Auth {
  const auth = useContext(AuthContext)
  if (!auth) throw new Error('useAuth must be used inside AuthGate')
  return auth
}

/** Shows the app only to a logged-in user, so nothing loads before that. */
export function AuthGate({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<AuthStatus | null>(null)
  const [recoveryCode, setRecoveryCode] = useState<string | null>(null)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      setStatus(await authApi.getStatus())
    } catch (e: any) {
      setError(e.message)
    }
  }, [])

  const showLogin = useCallback(() => {
    wsManager.disconnect()
    setRecoveryCode(null)
    setStatus({ setup_needed: false, username: null })
  }, [])

  useEffect(() => {
    load()
    window.addEventListener(AUTH_EXPIRED, showLogin)
    return () => window.removeEventListener(AUTH_EXPIRED, showLogin)
  }, [load, showLogin])

  const logout = useCallback(async () => {
    await authApi.logout()
    showLogin()
  }, [showLogin])

  if (error) {
    return (
      <div className="flex h-screen flex-col items-center justify-center gap-4 p-4 text-center">
        <p role="alert">{error}</p>
        <Button onClick={load}>Try again</Button>
      </div>
    )
  }
  if (!status) return null
  if (!status.username) {
    return (
      <LoginForm
        isSetup={status.setup_needed}
        onSuccess={({ username, recovery_code }) => {
          setRecoveryCode(recovery_code)
          setStatus({ setup_needed: false, username })
        }}
      />
    )
  }
  if (recoveryCode) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-muted p-4">
        <Card className="w-full max-w-sm">
          <CardHeader>
            <p className="text-sm font-semibold text-muted-foreground">Service_RAG</p>
            <CardTitle>Save your recovery code</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <RecoveryCode code={recoveryCode} />
            <Button className="w-full" onClick={() => setRecoveryCode(null)}>I have saved it</Button>
          </CardContent>
        </Card>
      </div>
    )
  }
  return (
    <AuthContext.Provider value={{ username: status.username, logout }}>
      {children}
    </AuthContext.Provider>
  )
}
