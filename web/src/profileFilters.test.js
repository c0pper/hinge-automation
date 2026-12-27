import assert from 'node:assert/strict'
import test from 'node:test'
import {
  buildFilterPlan,
  canonicalVitalLabel,
  partitionProfilePills,
  selectCardVitals,
} from './profileFilters.js'

function profile(overrides = {}) {
  return {
    run_id: 'run-20261223-120000-000000',
    run_start_time: '2026-12-23T12:00:00',
    sequence: 1,
    profile_name: 'Alice',
    status: 'sent',
    qualification_verdict: 'in_campania',
    extraction: { complete: true, scrolls: 10 },
    vitals: [],
    ...overrides,
  }
}

test('canonicalVitalLabel mirrors backend label aliases', () => {
  assert.equal(canonicalVitalLabel('Lives in'), 'Location')
  assert.equal(canonicalVitalLabel('  WORK '), 'Job')
  assert.equal(canonicalVitalLabel('Languages'), 'Languages Spoken')
  assert.equal(canonicalVitalLabel('Star sign'), 'Zodiac Sign')
  assert.equal(canonicalVitalLabel('Zodiac'), 'Zodiac Sign')
  assert.equal(canonicalVitalLabel('Sexual orientation'), 'Sexuality')
  assert.equal(canonicalVitalLabel('From'), 'Hometown')
  assert.equal(canonicalVitalLabel('relationship status'), 'Relationship type')
  assert.equal(canonicalVitalLabel('Drinking'), 'Drinking')
  assert.equal(canonicalVitalLabel('Unknown label'), '')
  assert.equal(canonicalVitalLabel(''), '')
})

test('buildFilterPlan follows active-filter chip order', () => {
  const plan = buildFilterPlan({
    run_id: 'run-1',
    status: 'sent',
    verdict: 'in_campania',
    gender: 'Woman',
    min_age: '30',
    max_age: '40',
    extraction: 'complete',
    vital_filter: 'Drinking',
    vital_value: 'Sometimes',
  })
  assert.deepEqual(
    plan.entries.map((entry) => entry.key),
    [
      'run_id',
      'status',
      'verdict',
      'vital:Gender',
      'vital:Age',
      'extraction',
      'vital:Drinking',
    ],
  )
  assert.deepEqual(plan.vitalTargets, ['Gender', 'Age', 'Drinking'])
  assert.equal(plan.active, true)
})

test('buildFilterPlan deduplicates overlapping filter targets', () => {
  const plan = buildFilterPlan({
    min_age: '30',
    max_age: '40',
    gender: 'Woman',
    vital_filter: 'Gender',
    vital_value: 'Woman',
  })
  assert.deepEqual(
    plan.entries.map((entry) => entry.key),
    ['vital:Gender', 'vital:Age'],
  )

  const ageOverlap = buildFilterPlan({
    min_age: '30',
    vital_filter: 'Age',
    vital_value: '30-34',
  })
  assert.deepEqual(
    ageOverlap.entries.map((entry) => entry.key),
    ['vital:Age'],
  )
})

test('buildFilterPlan ignores free-text search and incomplete filters', () => {
  const plan = buildFilterPlan({ q: 'Alice', vital_filter: 'Drinking' })
  assert.equal(plan.active, false)
  assert.deepEqual(plan.entries, [])
})

test('selectCardVitals preserves unfiltered headline and fallback behavior', () => {
  const vitals = [
    { label: 'Gender', value: 'Woman' },
    { label: 'Age', value: '30' },
    { label: 'Drinking', value: 'Sometimes' },
    { label: 'Lives in', value: 'Napoli' },
    { label: 'Work', value: 'Designer' },
    { label: 'Education', value: 'PhD' },
  ]
  const headline = selectCardVitals(vitals, buildFilterPlan({}))
  assert.deepEqual(
    headline.map((vital) => [vital.label, vital.value]),
    [
      ['Gender', 'Woman'],
      ['Age', '30'],
      ['Location', 'Napoli'],
      ['Job', 'Designer'],
    ],
  )

  const fallback = selectCardVitals(
    [
      { label: 'Drinking', value: 'Sometimes' },
      { label: 'Pets', value: 'Dog' },
      { label: 'Vices', value: 'Coffee' },
      { label: 'Marijuana', value: 'No' },
    ],
    buildFilterPlan({}),
  )
  assert.deepEqual(
    fallback.map((vital) => [vital.label, vital.value]),
    [
      ['Drinking', 'Sometimes'],
      ['Pets', 'Dog'],
      ['Vices', 'Coffee'],
    ],
  )
})

test('partitionProfilePills promotes status and non-headline vital filters', () => {
  const plan = buildFilterPlan({
    status: 'sent',
    vital_filter: 'Drinking',
    vital_value: 'Sometimes',
  })
  const result = partitionProfilePills(
    profile({
      vitals: [
        { label: 'Age', value: '30' },
        { label: 'Gender', value: 'Woman' },
        { label: 'Location', value: 'Napoli' },
        { label: 'Job', value: 'Designer' },
        { label: 'Drinking', value: '' },
        { label: 'Drinking', value: 'Sometimes' },
      ],
    }),
    plan,
  )

  assert.deepEqual(
    result.matched.map((pill) => [pill.kind, pill.label ?? pill.value]),
    [
      ['status', 'sent'],
      ['vital', 'Drinking'],
    ],
  )
  assert.ok(!result.groups.title.some((pill) => pill.kind === 'status'))
  assert.deepEqual(
    result.groups.vitals.map((vital) => vital.label),
    ['Age', 'Gender', 'Location'],
  )
  assert.ok(!result.groups.vitals.some((vital) => vital.label === 'Drinking'))
})

test('partitionProfilePills displays filtered alias labels with actual values', () => {
  const result = partitionProfilePills(
    profile({
      vitals: [
        { label: 'Lives in', value: 'Napoli' },
        { label: 'Age', value: '32' },
      ],
    }),
    buildFilterPlan({
      vital_filter: 'Location',
      vital_value: 'napoli',
      min_age: '30',
      max_age: '40',
    }),
  )

  assert.deepEqual(
    result.matched.map((pill) => [pill.kind, pill.label, pill.value]),
    [
      ['vital', 'Age', '32'],
      ['vital', 'Location', 'Napoli'],
    ],
  )
  assert.equal(result.matched.filter((pill) => pill.label === 'Age').length, 1)
})

test('partitionProfilePills handles not_reached verdict filters only when active', () => {
  const noFilter = partitionProfilePills(
    profile({ qualification_verdict: null }),
    buildFilterPlan({}),
  )
  assert.equal(
    noFilter.groups.title.some((pill) => pill.kind === 'verdict'),
    false,
  )

  const filtered = partitionProfilePills(
    profile({ qualification_verdict: null }),
    buildFilterPlan({ verdict: 'not_reached' }),
  )
  assert.deepEqual(
    filtered.matched.map((pill) => [
      pill.kind,
      pill.value,
      pill.matched,
    ]),
    [['verdict', 'not_reached', true]],
  )
  assert.equal(
    filtered.groups.title.some((pill) => pill.kind === 'verdict'),
    false,
  )
})

test('partitionProfilePills orders matched pills by filter order and omits empty groups', () => {
  const result = partitionProfilePills(
    profile({
      qualification_verdict: null,
      vitals: [],
      status: 'sent',
    }),
    buildFilterPlan({
      run_id: 'run-20261223-120000-000000',
      status: 'sent',
      verdict: 'not_reached',
      extraction: 'complete',
    }),
  )

  assert.deepEqual(
    result.matched.map((pill) => pill.kind),
    ['run', 'status', 'verdict', 'extraction'],
  )
  assert.deepEqual(result.groups, {
    title: [],
    meta: [],
    vitals: [],
  })
})

test('partitionProfilePills leaves cards unchanged with no filters', () => {
  const result = partitionProfilePills(
    profile({
      vitals: [
        { label: 'Age', value: '30' },
        { label: 'Gender', value: 'Woman' },
      ],
    }),
    buildFilterPlan({}),
  )
  assert.deepEqual(result.matched, [])
  assert.deepEqual(
    result.groups.title.map((pill) => [pill.kind, pill.value]),
    [
      ['status', 'sent'],
      ['verdict', 'in_campania'],
    ],
  )
  assert.deepEqual(
    result.groups.meta.map((pill) => pill.kind),
    ['run', 'extraction'],
  )
  assert.deepEqual(
    result.groups.vitals.map((vital) => vital.label),
    ['Age', 'Gender'],
  )
})

test('buildFilterPlan includes compatibility filters in chip order', () => {
  const plan = buildFilterPlan({
    run_id: 'run-1',
    status: 'skipped',
    verdict: 'not_campania',
    compatibility_verdict: 'incompatible',
    compatibility_source: 'hard_rule',
    gender: 'Man',
  })
  assert.deepEqual(
    plan.entries.map((entry) => entry.key),
    [
      'run_id',
      'status',
      'verdict',
      'compatibility_verdict',
      'compatibility_source',
      'vital:Gender',
    ],
  )
  assert.equal(plan.active, true)
})

test('partitionProfilePills displays and promotes compatibility pills', () => {
  const base = profile({
    compatibility_verdict: 'compatible',
    compatibility_source: 'model',
  })
  const unfiltered = partitionProfilePills(base, buildFilterPlan({}))
  assert.deepEqual(unfiltered.matched, [])
  assert.deepEqual(
    unfiltered.groups.title.map((pill) => [pill.kind, pill.value]),
    [
      ['status', 'sent'],
      ['verdict', 'in_campania'],
      ['compatibility_verdict', 'compatible'],
    ],
  )
  assert.deepEqual(
    unfiltered.groups.meta.map((pill) => pill.kind),
    ['run', 'extraction', 'compatibility_source'],
  )

  const filtered = partitionProfilePills(
    base,
    buildFilterPlan({
      compatibility_verdict: 'compatible',
      compatibility_source: 'model',
    }),
  )
  assert.deepEqual(
    filtered.matched.map((pill) => [
      pill.kind,
      pill.value,
      pill.matched,
    ]),
    [
      ['compatibility_verdict', 'compatible', true],
      ['compatibility_source', 'model', true],
    ],
  )
  assert.ok(
    !filtered.groups.title.some(
      (pill) => pill.kind === 'compatibility_verdict',
    ),
  )
  assert.ok(
    !filtered.groups.meta.some(
      (pill) => pill.kind === 'compatibility_source',
    ),
  )
})

test('partitionProfilePills handles not_reached compatibility filters', () => {
  const legacy = profile({
    compatibility_verdict: null,
    compatibility_source: null,
  })
  const unfiltered = partitionProfilePills(legacy, buildFilterPlan({}))
  assert.ok(
    !unfiltered.groups.title.some(
      (pill) => pill.kind === 'compatibility_verdict',
    ),
  )
  assert.ok(
    !unfiltered.groups.meta.some(
      (pill) => pill.kind === 'compatibility_source',
    ),
  )

  const filtered = partitionProfilePills(
    legacy,
    buildFilterPlan({
      compatibility_verdict: 'not_reached',
      compatibility_source: 'not_reached',
    }),
  )
  assert.deepEqual(
    filtered.matched.map((pill) => [
      pill.kind,
      pill.value,
      pill.matched,
    ]),
    [
      ['compatibility_verdict', 'not_reached', true],
      ['compatibility_source', 'not_reached', true],
    ],
  )
})
