import assert from 'node:assert/strict'
import test from 'node:test'
import {
  createApiFetch,
  describeSession,
  formatRetryAfter,
  loginErrorMessage,
} from './auth.js'

test('describeSession separates missing config, login, and authenticated states', () => {
  assert.deepEqual(
    describeSession({
      authenticated: false,
      configured: false,
      missing: ['HINGE_DASHBOARD_SECRET'],
    }),
    { status: 'missing_config', missing: ['HINGE_DASHBOARD_SECRET'] },
  )
  assert.deepEqual(
    describeSession({ authenticated: false, configured: true, missing: [] }),
    { status: 'login', missing: [] },
  )
  assert.deepEqual(
    describeSession({ authenticated: true, configured: true, missing: [] }),
    { status: 'authenticated', missing: [] },
  )
  assert.deepEqual(describeSession(null), {
    status: 'missing_config',
    missing: [],
  })
})

test('apiFetch sends same-origin credentials and notifies on 401', async () => {
  const calls = []
  let notified = 0
  const apiFetch = createApiFetch(
    async (input, init) => {
      calls.push({ input, init })
      return new Response('{}', { status: 401 })
    },
    () => {
      notified += 1
    },
  )
  const response = await apiFetch('/api/stats', { cache: 'no-store' })
  assert.equal(response.status, 401)
  assert.equal(notified, 1)
  assert.equal(calls[0].input, '/api/stats')
  assert.equal(calls[0].init.credentials, 'same-origin')
  assert.equal(calls[0].init.cache, 'no-store')
})

test('apiFetch does not notify for successful responses', async () => {
  let notified = 0
  const apiFetch = createApiFetch(
    async () => new Response('{}', { status: 200 }),
    () => {
      notified += 1
    },
  )
  await apiFetch('/api/profiles')
  assert.equal(notified, 0)
})

test('loginErrorMessage handles invalid passwords and lockouts', () => {
  assert.equal(loginErrorMessage(401), 'Incorrect password')
  assert.equal(
    loginErrorMessage(429, '900'),
    'Too many failed attempts. Try again in 15 minutes.',
  )
  assert.equal(
    loginErrorMessage(429, '45'),
    'Too many failed attempts. Try again in 45 seconds.',
  )
  assert.equal(
    loginErrorMessage(429, null),
    'Too many failed attempts. Try again shortly.',
  )
  assert.equal(
    loginErrorMessage(500),
    'Unable to sign in. Please try again.',
  )
  assert.equal(formatRetryAfter('30'), '30 seconds')
  assert.equal(formatRetryAfter('nope'), '')
})
