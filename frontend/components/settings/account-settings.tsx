'use client'

import { useState } from 'react'
import toast from 'react-hot-toast'
import { useAuth } from '@/components/auth/auth-gate'
import {
  checkNewPassword,
  Field,
  FormError,
  NewPasswordFields,
  SecurityQuestionFields,
  useSubmit,
} from '@/components/auth/form-fields'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { authApi } from '@/lib/api'

export function AccountSettings() {
  return (
    <div className="space-y-4">
      <ChangePassword />
      <ChangeSecurityQuestion />
    </div>
  )
}

function ChangePassword() {
  const { user } = useAuth()
  const [current, setCurrent] = useState('')
  const [password, setPassword] = useState('')
  const [repeated, setRepeated] = useState('')

  const { error, isBusy, submit } = useSubmit(async () => {
    checkNewPassword(password, repeated)
    await authApi.changePassword(current, password)
    setCurrent('')
    setPassword('')
    setRepeated('')
    toast.success('Password changed')
  })

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Change password</CardTitle>
        <CardDescription>
          You are logged in as {user.username}. Changing the password logs you out on every other device.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="max-w-sm space-y-4">
          <CurrentPasswordField id="current-password" value={current} onChange={setCurrent} />
          <NewPasswordFields
            label="New password"
            password={password}
            repeated={repeated}
            onPassword={setPassword}
            onRepeated={setRepeated}
          />
          <FormError message={error} />
          <Button type="submit" disabled={isBusy}>Change password</Button>
        </form>
      </CardContent>
    </Card>
  )
}

function ChangeSecurityQuestion() {
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState('')
  const [password, setPassword] = useState('')

  const { error, isBusy, submit } = useSubmit(async () => {
    await authApi.setSecurityQuestion({ question, answer, password })
    setQuestion('')
    setAnswer('')
    setPassword('')
    toast.success('Security question changed')
  })

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Security question</CardTitle>
        <CardDescription>This replaces the question and answer you chose before.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="max-w-sm space-y-4">
          <SecurityQuestionFields
            question={question}
            answer={answer}
            onQuestion={setQuestion}
            onAnswer={setAnswer}
          />
          <CurrentPasswordField id="confirm-password" value={password} onChange={setPassword} />
          <FormError message={error} />
          <Button type="submit" disabled={isBusy}>Change question</Button>
        </form>
      </CardContent>
    </Card>
  )
}

interface CurrentPasswordProps {
  id: string
  value: string
  onChange: (value: string) => void
}

function CurrentPasswordField({ id, value, onChange }: CurrentPasswordProps) {
  return (
    <Field
      id={id}
      label="Current password"
      type="password"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      autoComplete="current-password"
      maxLength={128}
    />
  )
}
