import { useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { EmailCodeForm } from '../components/EmailCodeForm'
import { Alert, Button, PasswordField, TextField, useAction } from '../components/ui'
import { api } from '../lib/api'
import type { Tokens } from '../lib/auth'

export default function SignIn() {
  const { user, signIn } = useAuth()
  const location = useLocation()
  const from = (location.state as { from?: string } | null)?.from ?? '/dashboard'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const { busy, error, run, setError } = useAction()
  const [submitted, setSubmitted] = useState('')

  // Signed in: go where they were heading. This also runs right after a correct code.
  if (user) return <Navigate to={from} replace />

  async function submit(event: FormEvent) {
    event.preventDefault()
    const address = email.trim().toLowerCase()
    setSubmitted(address)
    const tokens = await run(() =>
      api<Tokens>('/auth/sign-in/', { method: 'POST', body: { email: address, password }, auth: false }),
    )
    if (tokens) signIn(tokens)
  }

  // The password was right but the email was never confirmed. Django has just emailed a new code.
  const unconfirmed = error?.code === 'email_not_confirmed' ? submitted : null
  if (unconfirmed) {
    return (
      <main className="page narrow">
        <h1>Confirm your email first</h1>
        <p className="lead">
          Your account isn't confirmed yet. We sent a 6-digit code to <b>{unconfirmed}</b>.
        </p>
        <EmailCodeForm email={unconfirmed} />
        <p className="muted center">
          <button type="button" className="link-btn" onClick={() => setError(null)}>
            Back to sign in
          </button>
        </p>
      </main>
    )
  }

  return (
    <main className="page narrow">
      <h1>Sign in</h1>
      <form onSubmit={submit} className="stack card">
        <TextField id="email" label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <PasswordField id="password" label="Password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <Alert tone="error">{error.message}</Alert>}
        <Button type="submit" busy={busy}>Sign in</Button>
        <p className="muted center">
          <Link to="/reset-password" state={{ email: email.trim() }}>Forgot your password?</Link>
        </p>
        <p className="muted center">
          New to Kazi Connect? <Link to="/signup">Create an account</Link>
        </p>
      </form>
    </main>
  )
}
