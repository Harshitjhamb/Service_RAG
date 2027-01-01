'use client'

import { useState } from 'react'
import toast from 'react-hot-toast'
import { useAuth } from '@/components/auth/auth-gate'
import { Field, NewPasswordFields, newPasswordProblem } from '@/components/auth/password-fields'
import { RecoveryCode } from '@/components/auth/recovery-code'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { authApi } from '@/lib/api'

export function AccountSettings() {
  return (
    <>
      <ChangePassword />
      <NewRecoveryCode />
    </>
  )
}

/** Runs a form's request, keeping its error and busy state */
function useSubmit(action: () => Promise<void>) {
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

function ChangePassword() {
  const { username } = useAuth()
  const [current, setCurrent] = useState('')
  const [password, setPassword] = useState('')
  const [repeated, setRepeated] = useState('')

  const { error, isBusy, submit } = useSubmit(async () => {
    const problem = newPasswordProblem(password, repeated)
    if (problem) throw new Error(problem)
    await authApi.changePassword(current, password)
    setCurrent('')
    setPassword('')
    setRepeated('')
    toast.success('Password changed')
  })

  return (
    <Card>
      <CardHeader>
        <CardTitle>Change password</CardTitle>
        <CardDescription>
          You are logged in as {username}. Changing the password logs you out on every other device.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="max-w-sm space-y-4">
          <Field
            id="current-password"
            label="Current password"
            type="password"
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
            autoComplete="current-password"
            maxLength={128}
          />
          <NewPasswordFields
            label="New password"
            password={password}
            repeated={repeated}
            onPassword={setPassword}
            onRepeated={setRepeated}
          />
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <Button type="submit" disabled={isBusy}>Change password</Button>
        </form>
      </CardContent>
    </Card>
  )
}

function NewRecoveryCode() {
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')

  const { error, isBusy, submit } = useSubmit(async () => {
    setCode(await authApi.replaceRecoveryCode(password))
    setPassword('')
  })

  return (
    <Card>
      <CardHeader>
        <CardTitle>Recovery code</CardTitle>
        <CardDescription>
          You need it for &quot;Forgot password?&quot; on the login screen. Create a new one if you lost yours.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {code ? (
          <RecoveryCode code={code} />
        ) : (
          <form onSubmit={submit} className="max-w-sm space-y-4">
            <Field
              id="confirm-password"
              label="Current password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              maxLength={128}
            />
            {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
            <Button type="submit" variant="outline" disabled={isBusy}>Create new recovery code</Button>
          </form>
        )}
      </CardContent>
    </Card>
  )
}
