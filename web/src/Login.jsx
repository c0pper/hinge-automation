import { useEffect, useRef, useState } from 'react'
import { loginErrorMessage } from './auth.js'
import { Icon } from './ui.jsx'

export default function LoginScreen({
  mode = 'login',
  missing = [],
  theme = 'light',
  onToggleTheme,
  onAuthenticated,
}) {
  const [password, setPassword] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const inputRef = useRef(null)

  useEffect(() => {
    if (mode === 'login') inputRef.current?.focus()
  }, [mode])

  const handleSubmit = async (event) => {
    event.preventDefault()
    if (pending) return
    setPending(true)
    setError('')
    try {
      const response = await fetch('/api/login', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password }),
      })
      if (response.ok) {
        const sessionResponse = await fetch('/api/session', {
          cache: 'no-store',
          credentials: 'same-origin',
        })
        const session = sessionResponse.ok
          ? await sessionResponse.json()
          : null
        if (session?.authenticated) {
          setPassword('')
          onAuthenticated?.()
          return
        }
        setError(
          'Sign-in succeeded, but this browser did not store the session cookie. Open the dashboard over HTTPS (or localhost) and try again.',
        )
        setPassword('')
        inputRef.current?.focus()
        return
      }
      setError(
        loginErrorMessage(
          response.status,
          response.headers.get('Retry-After'),
        ),
      )
      setPassword('')
      inputRef.current?.focus()
    } catch {
      setError('Unable to sign in. Please try again.')
    } finally {
      setPending(false)
    }
  }

  const missingVariables =
    missing.length > 0
      ? missing
      : ['HINGE_DASHBOARD_PASSWORD', 'HINGE_DASHBOARD_SECRET']

  return (
    <div className="login-screen">
      <button
        type="button"
        className="m3-icon-btn login-theme-toggle"
        onClick={onToggleTheme}
        aria-label="Toggle Light and Dark Mode"
        title="Switch theme"
      >
        <Icon
          name={theme === 'dark' ? 'light_mode' : 'dark_mode'}
          size={22}
        />
      </button>
      <main className="m3-card login-card">
        <div className="brand-icon login-brand-icon" aria-hidden="true">
          <Icon name="insights" size={26} />
        </div>
        {mode === 'missing_config' ? (
          <>
            <h1 className="font-display login-title">
              Dashboard login is not configured
            </h1>
            <p className="muted login-subtitle">
              Set the missing runtime variable
              {missingVariables.length === 1 ? '' : 's'} and restart the
              dashboard:
            </p>
            <ul className="login-missing-list">
              {missingVariables.map((name) => (
                <li key={name}>
                  <code>{name}</code>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <>
            <h1 className="font-display login-title">Hinge Run Stats</h1>
            <p className="muted login-subtitle">
              Sign in to view your local audit dashboard.
            </p>
            <form className="login-form" onSubmit={handleSubmit}>
              <label className="login-label" htmlFor="dashboard-password">
                Password
              </label>
              <input
                ref={inputRef}
                id="dashboard-password"
                className="login-input"
                type="password"
                name="password"
                autoComplete="current-password"
                autoCapitalize="off"
                spellCheck={false}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                disabled={pending}
                aria-invalid={error ? 'true' : undefined}
                aria-describedby={error ? 'login-error' : undefined}
                required
              />
              {error && (
                <p
                  id="login-error"
                  className="login-error"
                  role="alert"
                  aria-live="assertive"
                >
                  {error}
                </p>
              )}
              <button
                type="submit"
                className="m3-btn m3-btn-primary login-submit"
                disabled={pending}
                aria-busy={pending}
              >
                {pending ? 'Signing in…' : 'Sign in'}
              </button>
            </form>
          </>
        )}
      </main>
    </div>
  )
}
