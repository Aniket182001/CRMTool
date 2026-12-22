import { useId, useRef, useState, type FormEvent } from 'react'
import { ApiError } from '../../api/client'
import { useAuth } from '../../context/auth-context'
import { EyeIcon, EyeOffIcon, LockIcon, MailIcon, UserIcon } from '../common/Icons'
import { LoginFeaturePanel } from './LoginFeaturePanel'

export function LoginScreen() {
  const { loginWithCredentials, sessionNotice, clearSessionNotice } = useAuth()

  const emailId = useId()
  const passwordId = useId()
  const emailErrorId = useId()
  const passwordErrorId = useId()

  const emailRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [emailError, setEmailError] = useState<string | null>(null)
  const [passwordError, setPasswordError] = useState<string | null>(null)

  function validateEmailField(value: string): string | null {
    const trimmed = value.trim()
    if (!trimmed) {
      return 'Enter your work email address.'
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
      return 'Enter an email address in the format name@company.com.'
    }
    return null
  }

  function validatePasswordField(value: string): string | null {
    if (!value) {
      return 'Enter your password.'
    }
    if (value.length > 128) {
      return 'Password must be at most 128 characters.'
    }
    return null
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting) return

    clearSessionNotice()
    setFormError(null)

    const nextEmailError = validateEmailField(email)
    const nextPasswordError = validatePasswordField(password)
    setEmailError(nextEmailError)
    setPasswordError(nextPasswordError)

    if (nextEmailError) {
      emailRef.current?.focus()
      return
    }
    if (nextPasswordError) {
      passwordRef.current?.focus()
      return
    }

    setIsSubmitting(true)
    try {
      await loginWithCredentials({
        email: email.trim(),
        password,
      })
    } catch (err) {
      if (err instanceof ApiError) {
        setFormError(err.message)
      } else {
        setFormError('Unable to sign in right now. Please try again.')
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="te-auth-scope min-h-dvh w-full bg-white grid grid-cols-1 lg:grid-cols-[1.06fr_0.94fr]">
      {/* Left side on desktop / top compact card on narrow screens */}
      <LoginFeaturePanel />

      {/* Right side on desktop / login form */}
      <main className="flex flex-col justify-between bg-white px-6 py-6 sm:px-10 sm:py-8 lg:px-12 lg:py-8 min-h-full">
        <div className="hidden lg:flex items-center justify-end text-[12px]" style={{ color: 'var(--te-ink-muted)' }}>
          <span>Protected Workspace Sign-In</span>
        </div>

        <div className="w-full max-w-[400px] mx-auto my-auto py-4">
          <div className="flex flex-col items-center text-center mb-7">
            {/* Circular user avatar badge matching reference */}
            <div className="mb-4 flex h-16 w-16 items-center justify-center rounded-full bg-[#F3F4F6] border border-[#E5E7EB]/80">
              <div className="flex h-11 w-11 items-center justify-center rounded-full bg-white border border-[#E5E7EB] shadow-[0_1px_3px_rgba(17,24,39,0.06)] text-[#374151]">
                <UserIcon className="h-5 w-5" />
              </div>
            </div>

            <h1
              className="text-[24px] sm:text-[26px] font-semibold leading-tight tracking-[-0.025em]"
              style={{ color: 'var(--te-ink-primary)' }}
            >
              Sign in to TrackEdge
            </h1>
            <p className="text-[14px] mt-1.5 leading-relaxed" style={{ color: 'var(--te-ink-muted)' }}>
              Enter your workspace email and password to continue.
            </p>
          </div>

          {sessionNotice && !formError && (
            <div
              role="status"
              className="mb-5 rounded-xl border px-4 py-3 text-[13.5px]"
              style={{
                backgroundColor: '#EFF6FF',
                borderColor: '#BFDBFE',
                color: 'var(--te-ink-primary)',
              }}
            >
              {sessionNotice}
            </div>
          )}

          {formError && (
            <div
              role="alert"
              className="mb-5 rounded-xl border px-4 py-3 text-[13.5px]"
              style={{
                backgroundColor: '#FEF2F2',
                borderColor: '#FECACA',
                color: '#B91C1C',
              }}
            >
              {formError}
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            <div>
              <label
                htmlFor={emailId}
                className="block text-[13px] font-medium mb-1.5"
                style={{ color: 'var(--te-ink-secondary)' }}
              >
                Email Address <span className="text-[#DC2626]">*</span>
              </label>
              <div className="relative">
                <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-[#6B7280]">
                  <MailIcon className="h-4 w-4" />
                </span>
                <input
                  ref={emailRef}
                  id={emailId}
                  name="email"
                  type="email"
                  autoComplete="username"
                  spellCheck={false}
                  autoCapitalize="none"
                  autoCorrect="off"
                  enterKeyHint="next"
                  required
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value)
                    if (emailError) setEmailError(null)
                    if (formError) setFormError(null)
                  }}
                  onBlur={() => {
                    if (email.length > 0) {
                      setEmailError(validateEmailField(email))
                    }
                  }}
                  aria-invalid={emailError ? 'true' : 'false'}
                  aria-describedby={emailError ? emailErrorId : undefined}
                  placeholder="you@company.com"
                  className="te-input w-full h-[46px] rounded-xl border bg-white pl-10 pr-4 text-[14.5px] transition-colors"
                  style={{
                    borderColor: emailError ? '#D93025' : 'var(--te-border-subtle)',
                    color: 'var(--te-ink-ui)',
                  }}
                />
              </div>
              {emailError && (
                <p id={emailErrorId} className="mt-1.5 text-[12.5px] text-[#B91C1C]">
                  {emailError}
                </p>
              )}
            </div>

            <div>
              <label
                htmlFor={passwordId}
                className="block text-[13px] font-medium mb-1.5"
                style={{ color: 'var(--te-ink-secondary)' }}
              >
                Password <span className="text-[#DC2626]">*</span>
              </label>
              <div className="relative">
                <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-[#6B7280]">
                  <LockIcon className="h-4 w-4" />
                </span>
                <input
                  ref={passwordRef}
                  id={passwordId}
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  maxLength={128}
                  enterKeyHint="done"
                  required
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value)
                    if (passwordError) setPasswordError(null)
                    if (formError) setFormError(null)
                  }}
                  onBlur={() => {
                    if (password.length > 0) {
                      setPasswordError(validatePasswordField(password))
                    }
                  }}
                  aria-invalid={passwordError ? 'true' : 'false'}
                  aria-describedby={passwordError ? passwordErrorId : undefined}
                  placeholder="Your password"
                  className="te-input w-full h-[46px] rounded-xl border bg-white pl-10 pr-11 text-[14.5px] transition-colors"
                  style={{
                    borderColor: passwordError ? '#D93025' : 'var(--te-border-subtle)',
                    color: 'var(--te-ink-ui)',
                  }}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-pressed={showPassword}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="te-btn absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-2 text-[#6B7280] transition-colors hover:bg-black/5 hover:text-[#111827] cursor-pointer"
                >
                  {showPassword ? <EyeOffIcon className="h-4 w-4" /> : <EyeIcon className="h-4 w-4" />}
                </button>
              </div>
              {passwordError && (
                <p id={passwordErrorId} className="mt-1.5 text-[12.5px] text-[#B91C1C]">
                  {passwordError}
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className="te-btn te-btn-gradient w-full h-[46px] mt-2 rounded-xl text-[15px] font-semibold text-white disabled:opacity-60 disabled:cursor-not-allowed cursor-pointer"
            >
              {isSubmitting ? 'Signing in...' : 'Sign in'}
            </button>
          </form>
        </div>

        <div className="flex items-center justify-between text-[12px] pt-4" style={{ color: 'var(--te-ink-muted)' }}>
          <span>© 2026 TrackEdge</span>
          <span>Role-scoped CRM session</span>
        </div>
      </main>
    </div>
  )
}
