const unauthorizedListeners = new Set()

export function onUnauthorized(listener) {
  unauthorizedListeners.add(listener)
  return () => unauthorizedListeners.delete(listener)
}

export function notifyUnauthorized() {
  for (const listener of unauthorizedListeners) {
    try {
      listener()
    } catch {
      // Ignore listener failures.
    }
  }
}

export function createApiFetch(
  fetchImpl = (...args) => fetch(...args),
  notify = notifyUnauthorized,
) {
  return async function apiFetch(input, init = {}) {
    const response = await fetchImpl(input, {
      credentials: 'same-origin',
      ...init,
    })
    if (response.status === 401) notify()
    return response
  }
}

export const apiFetch = createApiFetch()

export function describeSession(session) {
  if (!session || session.configured === false) {
    return {
      status: 'missing_config',
      missing: Array.isArray(session?.missing) ? session.missing : [],
    }
  }
  if (session.authenticated) {
    return { status: 'authenticated', missing: [] }
  }
  return { status: 'login', missing: [] }
}

export function formatRetryAfter(value) {
  const seconds = Number(value)
  if (!Number.isFinite(seconds) || seconds <= 0) return ''
  if (seconds < 60) return `${Math.ceil(seconds)} seconds`
  const minutes = Math.ceil(seconds / 60)
  return minutes === 1 ? '1 minute' : `${minutes} minutes`
}

export function loginErrorMessage(status, retryAfter = null) {
  if (status === 429) {
    const wait = formatRetryAfter(retryAfter)
    return wait
      ? `Too many failed attempts. Try again in ${wait}.`
      : 'Too many failed attempts. Try again shortly.'
  }
  if (status === 401) return 'Incorrect password'
  return 'Unable to sign in. Please try again.'
}
