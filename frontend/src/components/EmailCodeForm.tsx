import { useEffect, useState, type FormEvent } from 'react'
import { useAuth } from '../auth/AuthProvider'
import { api } from '../lib/api'
import type { Tokens } from '../lib/auth'
import { Alert, Button, TextField, useAction } from './ui'

const CODE_LENGTH = 6
/** Django refuses a new code to the same address within 60 seconds. */
const RESEND_WAIT_SECONDS = 60

/**
 * Confirms a new account's email with the 6-digit code Django emailed.
 *
 * A correct code signs the user in. The page showing this form sees them signed in and moves on,
 * so this form has nothing to do after success.
 */
export function EmailCodeForm({ email }: { email: string }) {
  const { signIn } = useAuth()
  const [code, setCode] = useState('')
  const [notice, setNotice] = useState<string | null>(null)
  // A code was sent just before this form appeared, so the resend button starts out waiting.
  const [wait, setWait] = useState(RESEND_WAIT_SECONDS)
  const verify = useAction()
  const resend = useAction()

  useEffect(() => {
    if (wait <= 0) return
    const timer = setTimeout(() => setWait(wait - 1), 1000)
    return () => clearTimeout(timer)
  }, [wait])

  async function submit(event: FormEvent) {
    event.preventDefault()
    setNotice(null)
    resend.setError(null)
    const tokens = await verify.run(() =>
      api<Tokens>('/auth/confirm-email/', { method: 'POST', body: { email, code }, auth: false }),
    )
    if (tokens) signIn(tokens)
  }

  async function sendAgain() {
    setNotice(null)
    verify.setError(null)
    const result = await resend.run(() =>
      api<{ detail: string }>('/auth/sign-up/resend-code/', { method: 'POST', body: { email }, auth: false }),
    )
    if (!result) return
    setCode('')
    setNotice(`We sent a new code to ${email}. Only the newest code works.`)
    setWait(RESEND_WAIT_SECONDS)
  }

  return (
    <form onSubmit={submit} className="stack card" noValidate>
      <TextField
        id="email_code" label="Verification code" required autoFocus
        inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]*" maxLength={CODE_LENGTH}
        value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, ''))}
        error={verify.error?.fields.code ?? verify.error?.message}
      />
      {notice && <Alert tone="success">{notice}</Alert>}
      {resend.error && <Alert tone="error">{resend.error.message}</Alert>}
      {import.meta.env.DEV && <Alert>Development mode: the code is printed in the Django runserver terminal.</Alert>}
      <Button type="submit" busy={verify.busy} disabled={code.length !== CODE_LENGTH}>Verify email</Button>
      <Button type="button" variant="ghost" busy={resend.busy} disabled={wait > 0} onClick={sendAgain}>
        {wait > 0 ? `Send a new code in ${wait}s` : 'Send a new code'}
      </Button>
      <p className="muted center">Can't find it? Check your spam folder. The code expires in 15 minutes.</p>
    </form>
  )
}
