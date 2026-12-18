import { useState, type FormEvent } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { EmailCodeForm } from '../components/EmailCodeForm'
import { Alert, Button, PasswordField, TextField, useAction } from '../components/ui'
import { api } from '../lib/api'
import { saveSignUpDetails, type SignUpIntent } from '../lib/signupDetails'

export default function SignUp() {
  const { user } = useAuth()
  const [params] = useSearchParams()
  const [intent, setIntent] = useState<SignUpIntent>(params.get('intent') === 'work' ? 'work' : 'hire')
  const [form, setForm] = useState({ full_name: '', email: '', phone: '', password: '' })
  const [passwordError, setPasswordError] = useState<string | null>(null)
  const { busy, error, run } = useAction()
  const [sentTo, setSentTo] = useState<string | null>(null)

  if (user) return <Navigate to="/welcome" replace />

  const update = (field: keyof typeof form) => (event: { target: { value: string } }) =>
    setForm({ ...form, [field]: event.target.value })

  async function submit(event: FormEvent) {
    event.preventDefault()
    // SR-F-ACC-05: at least 8 characters with letters and numbers.
    // Django checks this too; checking here first saves a round trip.
    if (form.password.length < 8 || !/[A-Za-z]/.test(form.password) || !/\d/.test(form.password)) {
      setPasswordError('Use at least 8 characters, with both letters and numbers.')
      return
    }
    setPasswordError(null)
    const email = form.email.trim().toLowerCase()
    const result = await run(() =>
      api<{ detail: string }>('/auth/sign-up/', { method: 'POST', body: { email, password: form.password }, auth: false }),
    )
    if (!result) return
    saveSignUpDetails({ full_name: form.full_name.trim(), phone: form.phone.trim(), intent })
    setSentTo(email)
  }

  // A correct code signs the user in, and the check above sends them on to /welcome.
  if (sentTo) {
    return (
      <main className="page narrow">
        <p className="eyebrow">Almost there</p>
        <h1>Confirm your email</h1>
        <p className="lead">
          We sent a 6-digit code to <b>{sentTo}</b>. Enter it below to finish creating your account.
        </p>
        <EmailCodeForm email={sentTo} />
        <p className="muted center">
          Wrong email? <button type="button" className="link-btn" onClick={() => setSentTo(null)}>Go back</button>
          {' · '}Already have an account? <Link to="/signin">Sign in</Link>
        </p>
      </main>
    )
  }

  return (
    <main className="page narrow">
      <p className="eyebrow">Create your account</p>
      <h1>Join Kazi Connect</h1>
      <p className="lead">Everyone starts with a client account. No documents needed.</p>

      <form onSubmit={submit} className="stack card" noValidate>
        <fieldset className="choice-group">
          <legend>How will you use Kazi Connect?</legend>
          <label className={`choice ${intent === 'hire' ? 'on' : ''}`}>
            <input type="radio" name="intent" checked={intent === 'hire'} onChange={() => setIntent('hire')} />
            <b>I want to hire</b>
            <span>Post jobs and book verified providers.</span>
          </label>
          <label className={`choice ${intent === 'work' ? 'on' : ''}`}>
            <input type="radio" name="intent" checked={intent === 'work'} onChange={() => setIntent('work')} />
            <b>I want to offer services</b>
            <span>Become a Student or General provider after sign-up.</span>
          </label>
        </fieldset>

        <TextField id="full_name" label="Full name" autoComplete="name" required value={form.full_name} onChange={update('full_name')} />
        <TextField
          id="email" label="Email" type="email" autoComplete="email" required
          value={form.email} onChange={update('email')} error={error?.fields.email}
        />
        <TextField
          id="phone" label="Phone number (M-Pesa)" type="tel" autoComplete="tel" placeholder="0712 345 678" required
          value={form.phone} onChange={update('phone')} hint="The number you'll pay and get paid with on M-Pesa."
        />
        <PasswordField
          id="password" label="Password" autoComplete="new-password" required
          value={form.password} onChange={update('password')} error={passwordError ?? error?.fields.password}
          hint="At least 8 characters, with letters and numbers."
        />
        {error && !error.fields.email && !error.fields.password && <Alert tone="error">{error.message}</Alert>}
        <Button type="submit" busy={busy}>Create account</Button>
        <p className="muted center">
          Already have an account? <Link to="/signin">Sign in</Link>
        </p>
      </form>
      <p className="legal-note">
        By continuing, you confirm that you have read and accepted our <Link to="/privacy">Privacy Policy</Link> and{' '}
        <Link to="/terms">Terms of Service</Link>.
      </p>
    </main>
  )
}
