/**
 * Keeps the sign-in tokens Django issues (system evolution E-09).
 *
 * - The access token goes with every API call and lasts 15 minutes.
 * - The refresh token gets a new pair before the access token runs out. Each refresh token works
 *   once: Django retires it when it hands out the next one.
 *
 * Both are kept in localStorage so a reload doesn't sign you out. That means any script running on
 * the page could read them, which is why the app loads no third-party scripts.
 */

const STORAGE_KEY = 'kazi.auth'
const API_URL = (import.meta.env.VITE_API_URL as string | undefined) ?? ''
/** Refresh this many seconds before the access token expires, so a slow request doesn't arrive expired. */
const EXPIRY_MARGIN_SECONDS = 30

export type Tokens = { access: string; refresh: string }
export type SignedInUser = { id: number; email: string }

type Claims = { exp: number; user_id: number | string; email?: string }

function decode(token: string): Claims | null {
  try {
    const part = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    return JSON.parse(atob(part.padEnd(part.length + ((4 - (part.length % 4)) % 4), '=')))
  } catch {
    return null
  }
}

function load(): Tokens | null {
  try {
    const stored = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null')
    return stored?.access && stored?.refresh ? stored : null
  } catch {
    return null
  }
}

let tokens: Tokens | null = load()
const listeners = new Set<() => void>()

function notify() {
  listeners.forEach((listener) => listener())
}

/** Store new tokens after sign-in, or pass null to forget them (sign-out). */
export function setTokens(next: Tokens | null) {
  tokens = next
  try {
    if (next) localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
    else localStorage.removeItem(STORAGE_KEY)
  } catch {
    // Storage is blocked (e.g. private mode): the user stays signed in until the tab closes.
  }
  notify()
}

/** Runs `listener` whenever the user signs in or out, in this tab or another one. Returns an unsubscribe function. */
export function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

// Another tab signed in, out, or refreshed the tokens: pick up its copy.
window.addEventListener('storage', (event) => {
  if (event.key !== STORAGE_KEY) return
  tokens = load()
  notify()
})

export function currentUser(): SignedInUser | null {
  const claims = tokens && decode(tokens.access)
  if (!claims?.email) return null
  return { id: Number(claims.user_id), email: claims.email }
}

export function refreshToken() {
  return tokens?.refresh ?? null
}

let refreshing: Promise<string | null> | null = null

async function refresh(): Promise<string | null> {
  const used = tokens?.refresh
  if (!used) return null
  const response = await fetch(`${API_URL}/api/auth/refresh/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ refresh: used }),
  }).catch(() => null)

  if (response?.ok) {
    const next = (await response.json()) as Tokens
    setTokens(next)
    return next.access
  }
  if (!response) return tokens?.access ?? null // offline: keep the tokens and let the API call report the error

  // Refused. If another tab refreshed first, it has already stored a newer pair: use that one.
  const latest = load()
  if (latest && latest.refresh !== used) {
    tokens = latest
    notify()
    return latest.access
  }
  setTokens(null) // expired or signed out elsewhere: sign in again
  return null
}

/** The access token for the next API call, refreshed first if it is about to expire. Null when signed out. */
export async function accessToken(): Promise<string | null> {
  if (!tokens) return null
  const claims = decode(tokens.access)
  if (claims && claims.exp - EXPIRY_MARGIN_SECONDS > Date.now() / 1000) return tokens.access
  // Several calls can start at once. They share one refresh, because a refresh token only works once.
  refreshing ??= refresh().finally(() => {
    refreshing = null
  })
  return refreshing
}
