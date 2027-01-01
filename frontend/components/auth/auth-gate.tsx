'use client'

import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import { Button } from '@/components/ui/button'
import { AuthForms, FirstSecurityQuestion } from '@/components/auth/auth-forms'
import { AUTH_EXPIRED, authApi, type AuthStatus, type User } from '@/lib/api'
import { wsManager } from '@/lib/websocket'

interface Auth {
  user: User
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

  const showUser = (user: User) => setStatus({ has_accounts: true, user })

  const showLogin = useCallback(() => {
    wsManager.disconnect()
    setStatus({ has_accounts: true, user: null })
  }, [])

  useEffect(() => {
    load()
    window.addEventListener(AUTH_EXPIRED, showLogin)
    return () => window.removeEventListener(AUTH_EXPIRED, showLogin)
  }, [load, showLogin])

  const logout = useCallback(async () => {
    try {
      await authApi.logout()
      showLogin()
    } catch (e: any) {
      toast.error(e.message)
    }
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

  const { user, has_accounts } = status
  if (!user) return <AuthForms initialScreen={has_accounts ? 'login' : 'signup'} onSuccess={showUser} />
  if (!user.has_security_question) {
    return (
      <FirstSecurityQuestion
        onSaved={() => showUser({ ...user, has_security_question: true })}
        onLogout={logout}
      />
    )
  }
  return <AuthContext.Provider value={{ user, logout }}>{children}</AuthContext.Provider>
}
