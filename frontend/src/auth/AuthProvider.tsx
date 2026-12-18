import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, ApiError } from '../lib/api'
import { currentUser, refreshToken, setTokens, subscribe, type SignedInUser, type Tokens } from '../lib/auth'
import type { Account } from '../lib/types'

type AuthState = {
  /** True until we know whether someone is signed in and, if so, their Kazi Connect account. */
  loading: boolean
  /** Who is signed in (from the access token). Null when signed out. */
  user: SignedInUser | null
  /** Null when signed out, or signed in but the welcome page hasn't created the account yet. */
  account: Account | null
  setAccount: (account: Account | null) => void
  refreshAccount: () => Promise<void>
  /** Store the tokens returned by sign-in, email confirmation or password reset. */
  signIn: (tokens: Tokens) => void
  signOut: () => Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<SignedInUser | null>(currentUser)
  const [account, setAccount] = useState<Account | null>(null)
  // Whose account has been loaded: a user id, null for "signed out", undefined before the first check.
  // Comparing it with the current user keeps `loading` true in the moment between sign-in and the account arriving.
  const [loadedFor, setLoadedFor] = useState<number | null | undefined>(undefined)

  // Follow sign-in and sign-out, including from other tabs and when a refresh fails.
  useEffect(() => subscribe(() => setUser(currentUser())), [])

  const refreshAccount = useCallback(async () => {
    try {
      setAccount(await api<Account>('/me/'))
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) setAccount(null)
      else if (error instanceof ApiError && error.status === 401) setTokens(null) // the token was refused: sign in again
      else throw error
    }
  }, [])

  // Load the account whenever a different user signs in.
  const userId = user?.id
  useEffect(() => {
    if (!userId) {
      setAccount(null)
      setLoadedFor(null)
      return
    }
    refreshAccount()
      .catch(() => undefined) // e.g. offline: pages show their own errors when they call the API
      .finally(() => setLoadedFor(userId))
  }, [userId, refreshAccount])

  const signIn = useCallback((tokens: Tokens) => setTokens(tokens), [])

  const signOut = useCallback(async () => {
    const refresh = refreshToken()
    setTokens(null)
    setAccount(null)
    // Tell Django to retire the refresh token. If this fails the token still expires on its own.
    if (refresh) await api('/auth/sign-out/', { method: 'POST', body: { refresh }, auth: false }).catch(() => undefined)
  }, [])

  const value: AuthState = {
    loading: user ? loadedFor !== user.id : loadedFor === undefined,
    user,
    account,
    setAccount,
    refreshAccount,
    signIn,
    signOut,
  }
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside <AuthProvider>')
  return context
}
