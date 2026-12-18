import { useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { Alert, Button, PasswordField, TextField, useAction } from '../components/ui'
import { api } from '../lib/api'
import type { Tokens } from '../lib/auth'

/**
 * Forgotten password: 1. ask for a code by email, 2. enter it with a new password.
 * Django answers step 1 the same way whether or not the email has an account, so the page can't
 * be used to find out who is registered.
 */
export default function ResetPassword() {
  const { user, signIn } = useAuth()
  const location = useLocation()
  const [email, setEmail] = useState((location.state as { email?: string } | null)?.email ?? '')
  const [sentTo, setSentTo] = useState<string | null>(null)
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const request = useAction()
  const confirm = useAction()

  // A successful reset signs the user in.
  if (user) return <Navigate to="/dashboard" replace />

  async function sendCode(event: FormEvent) {
    event.preventDefault()
    const address = email.trim().toLowerCase()
    const result = await request.run(() =>
      api<{ detail: string }>('/auth/password-reset/', { method: 'POST', body: { email: address }, auth: false }),
    )
    if (result) setSentTo(address)
  }

  async function reset(event: FormEvent) {
    event.preventDefault()
    const tokens = await confirm.run(() =>
      api<Tokens>('/auth/password-reset/confirm/', { method: 'POST', body: { email: sentTo, code, password }, auth: false }),
    )
    if (tokens) signIn(tokens)
  }

  if (!sentTo) {
    return (
      <main className="page narrow">
        <h1>Reset your password</h1>
        <p className="lead">Enter your account's email. We'll send you a 6-digit code.</p>
        <form onSubmit={sendCode} className="stack card">
          <TextField
            id="email" label="Email" type="email" autoComplete="email" required
            value={email} onChange={(e) => setEmail(e.target.value)} error={request.error?.fields.email}
          />
          {request.error && !request.error.fields.email && <Alert tone="error">{request.error.message}</Alert>}
          <Button type="submit" busy={request.busy}>Send code</Button>
          <p className="muted center"><Link to="/signin">Back to sign in</Link></p>
        </form>
      </main>
    )
  }

  return (
    <main className="page narrow">
      <h1>Choose a new password</h1>
      <p className="lead">
        If <b>{sentTo}</b> has a Kazi Connect account, we sent it a 6-digit code. It expires in 15 minutes.
      </p>
      {import.meta.env.DEV && <Alert>Development mode: the code is printed in the Django runserver terminal.</Alert>}
      <form onSubmit={reset} className="stack card">
        <TextField
          id="reset_code" label="Code from the email" required autoFocus
          inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]*" maxLength={6}
          value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} error={confirm.error?.fields.code}
        />
        <PasswordField
          id="new_password" label="New password" autoComplete="new-password" required
          value={password} onChange={(e) => setPassword(e.target.value)} error={confirm.error?.fields.password}
          hint="At least 8 characters, with letters and numbers."
        />
        {confirm.error && !confirm.error.fields.code && !confirm.error.fields.password && (
          <Alert tone="error">{confirm.error.message}</Alert>
        )}
        <Button type="submit" busy={confirm.busy} disabled={code.length !== 6}>Set new password</Button>
        <p className="muted center">
          No email? <button type="button" className="link-btn" onClick={() => setSentTo(null)}>Try again</button>
          {' '}after a minute, and check your spam folder.
        </p>
      </form>
    </main>
  )
}
