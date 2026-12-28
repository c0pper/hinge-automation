import assert from 'node:assert/strict'
import test from 'node:test'
import {
  normalizeRoseSummary,
  roseEmptyMessage,
  roseKpiHint,
  roseSelectionHidden,
  roseStatusTone,
} from './rose.js'

test('normalizeRoseSummary applies legacy defaults and preserves values', () => {
  assert.deepEqual(normalizeRoseSummary({}), {
    rosesSent: 0,
    roseStatus: 'not_attempted',
    roseRemaining: null,
    scanned: 0,
    eligible: 0,
  })
  assert.deepEqual(
    normalizeRoseSummary({
      roses_sent: 1,
      rose_status: 'sent',
      rose_remaining: 1,
      rose_candidates_scanned: 4,
      rose_candidates_eligible: 2,
    }),
    {
      rosesSent: 1,
      roseStatus: 'sent',
      roseRemaining: 1,
      scanned: 4,
      eligible: 2,
    },
  )
})

test('roseKpiHint compares profile-like totals with run summaries', () => {
  assert.equal(roseKpiHint({}), 'Sent from Standouts')
  assert.equal(
    roseKpiHint({ roses_sent: 1, summary_roses_sent: 1 }),
    'Sent from Standouts',
  )
  assert.equal(
    roseKpiHint({ roses_sent: 2, summary_roses_sent: 1 }),
    'Run summaries: 1',
  )
})

test('roseStatusTone and roseEmptyMessage cover legacy and outcomes', () => {
  assert.equal(roseStatusTone('sent'), 'success')
  assert.equal(roseStatusTone('failed'), 'warning')
  assert.equal(roseStatusTone('not_attempted'), 'muted')
  assert.match(roseEmptyMessage({}), /No standout rose record/)
  assert.match(
    roseEmptyMessage({ rose_status: 'unavailable' }),
    /no rose was available/,
  )
  assert.match(
    roseEmptyMessage({ rose_status: 'no_candidates' }),
    /no qualified Standout/,
  )
  assert.match(
    roseEmptyMessage({ rose_status: 'selection_failed' }),
    /selection did not complete/,
  )
  assert.match(roseEmptyMessage({ rose_status: 'failed' }), /run stopped/)
})

test('roseSelectionHidden detects redaction and missing prose', () => {
  const rose = {
    selection: {
      selected_id: 'c2',
      order: ['c2', 'c1'],
      evidence: ['Shared humor'],
      reason: 'Most compatible.',
      candidate_count: 2,
    },
  }
  assert.equal(roseSelectionHidden(rose, false), false)
  assert.equal(roseSelectionHidden(rose, true), true)
  assert.equal(roseSelectionHidden({}, false), false)
  assert.equal(
    roseSelectionHidden(
      { selection: { selected_id: 'c2', candidate_count: 2 } },
      false,
    ),
    true,
  )
})
