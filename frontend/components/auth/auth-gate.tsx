'use client'

import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { LoginForm } from '@/components/auth/login-form'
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
        onSuccess={(username) => setStatus({ setup_needed: false, username })}
      />
    )
  }
  return (
    <AuthContext.Provider value={{ username: status.username, logout }}>
      {children}
    </AuthContext.Provider>
  )
}
