/**
 * What the sign-up form asked for besides email and password, kept for the welcome page that creates
 * the account after the email is confirmed. Only used to pre-fill that form: Django checks it again there.
 *
 * Kept in sessionStorage, so it lasts while this tab is open. Someone who confirms their email
 * later through sign-in just types it again.
 */

export type SignUpIntent = 'hire' | 'work'
export type SignUpDetails = { full_name: string; phone: string; intent: SignUpIntent }

const KEY = 'kazi.signup-details'

export function saveSignUpDetails(details: SignUpDetails) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(details))
  } catch {
    // Storage blocked: the welcome form just starts empty.
  }
}

export function loadSignUpDetails(): Partial<SignUpDetails> {
  try {
    return JSON.parse(sessionStorage.getItem(KEY) ?? '{}')
  } catch {
    return {}
  }
}
