import assert from 'node:assert/strict'
import test from 'node:test'
import {
  activeBuckets,
  buildAgeGapBands,
  buildCooccurrenceModel,
  buildCompletenessEntries,
  buildDriftSeries,
  buildFunnelRows,
  buildFunnelStages,
  buildJobsEntries,
  buildRunScatter,
  dimensionChartType,
  sortEntries,
} from './model.js'
import {
  compositionOption,
  donutOption,
  funnelOption,
  heatmapOption,
  lollipopOption,
} from './options.js'
import { defaultChartTokens } from './tokens.js'

const tokens = defaultChartTokens()

test('sortEntries ranks counts and drops empty categories', () => {
  assert.deepEqual(sortEntries({ skipped: 2, sent: 5, none: 0 }), [
    { label: 'sent', value: 5 },
    { label: 'skipped', value: 2 },
  ])
  assert.deepEqual(sortEntries(null), [])
})

test('dimension chart selection respects multi-select and cardinality', () => {
  const single = {
    kind: 'single',
    buckets: [
      { value: 'A', seen: 4, sent: 0 },
      { value: 'B', seen: 2, sent: 0 },
    ],
  }
  const multi = { ...single, kind: 'multi' }
  const many = {
    kind: 'single',
    buckets: ['A', 'B', 'C', 'D', 'E'].map((value, index) => ({
      value,
      seen: index + 1,
    })),
  }
  assert.equal(dimensionChartType(single, 'seen'), 'donut')
  assert.equal(dimensionChartType(multi, 'seen'), 'lollipop')
  assert.equal(dimensionChartType(many, 'seen'), 'lollipop')
  assert.equal(dimensionChartType(single, 'sent'), null)
})

test('numeric buckets preserve their order while categorical buckets rank', () => {
  const numeric = activeBuckets(
    {
      kind: 'numeric',
      buckets: [
        { value: '40-44', seen: 1, qualified: 1, sent: 1 },
        { value: '25-29', seen: 3, qualified: 2, sent: 1 },
      ],
    },
    'seen',
  )
  assert.deepEqual(
    numeric.map((bucket) => bucket.label),
    ['40-44', '25-29'],
  )
  const categorical = activeBuckets(
    {
      kind: 'single',
      buckets: [
        { value: 'A', seen: 1 },
        { value: 'B', seen: 4 },
      ],
    },
    'seen',
  )
  assert.deepEqual(
    categorical.map((bucket) => bucket.label),
    ['B', 'A'],
  )
})

test('funnel stages and bucket rows carry rates and low-sample flags', () => {
  const stages = buildFunnelStages({ seen: 10, qualified: 5, sent: 2 })
  assert.deepEqual(
    stages.map((stage) => stage.value),
    [10, 5, 2],
  )
  assert.equal(stages[1].rate, 0.5)
  const rows = buildFunnelRows(
    {
      kind: 'single',
      buckets: [{ value: 'Long-term', seen: 1, qualified: 1, sent: 1 }],
    },
    'seen',
  )
  assert.equal(rows[0].qualRate, 1)
  assert.equal(rows[0].lowSample, true)
})

test('co-occurrence model orders axes and preserves cells', () => {
  const model = buildCooccurrenceModel({
    first_vital: 'Relationship type',
    second_vital: 'Dating intentions',
    cells: [
      { first: 'Monogamy', second: 'Long-term', count: 3, qualified: 2, sent: 1 },
      { first: 'Open', second: 'Casual', count: 1, qualified: 0, sent: 0 },
    ],
  })
  assert.deepEqual(model.xValues, ['Monogamy', 'Open'])
  assert.deepEqual(model.yValues, ['Long-term', 'Casual'])
  assert.equal(model.max, 3)
  assert.equal(model.points[0].count, 3)
  assert.equal(buildCooccurrenceModel({ cells: [] }), null)
})

test('run scatter keeps only timed completed runs', () => {
  const points = buildRunScatter([
    {
      run_id: 'run-1',
      state: 'completed',
      duration_seconds: 120,
      stop_reason: 'max_likes_reached',
      profile_counts: { profiles_seen: 4, likes_sent: 2 },
    },
    {
      run_id: 'run-2',
      state: 'in_progress',
      duration_seconds: 20,
      profile_counts: { profiles_seen: 1, likes_sent: 0 },
    },
    {
      run_id: 'run-3',
      state: 'completed',
      duration_seconds: null,
      profile_counts: { profiles_seen: 3, likes_sent: 1 },
    },
  ])
  assert.equal(points.length, 1)
  assert.equal(points[0].durationMinutes, 2)
  assert.equal(points[0].likes, 2)
})

test('age gap bands, drift, jobs, and completeness produce chart-ready rows', () => {
  const bands = buildAgeGapBands([
    { value: '3+ years older', seen: 1 },
    { value: '1-2 years younger', seen: 2 },
    { value: 'Same age', seen: 1 },
  ])
  assert.deepEqual(
    bands.map((band) => band.label),
    ['1-2 years younger', 'Same age', '3+ years older'],
  )
  assert.deepEqual(
    bands.map((band) => band.sign),
    [-1, 0, 1],
  )
  const drift = buildDriftSeries([
    { run_id: '20261224-120000', profiles: 2, median_age: 30, coverage_rate: 0.5 },
  ])
  assert.equal(drift[0].medianAge, 30)
  const jobs = buildJobsEntries(
    {
      values: [{ value: 'Engineer', seen: 2, qualified: 1, sent: 1 }],
      keywords: [{ value: 'engineer', seen: 2, qualified: 1, sent: 1 }],
    },
    'seen',
  )
  assert.equal(jobs.values[0].label, 'Engineer')
  assert.deepEqual(buildCompletenessEntries([{ vitals_count: 2, profiles: 3 }]), [
    { label: '2 vitals', value: 3 },
  ])
})

test('chart options keep profile click metadata and composition semantics', () => {
  const donut = donutOption(
    [{ label: 'Sent', value: 2, _profileUrl: '/profiles?status=sent' }],
    tokens,
    { centerLabel: 2 },
  )
  assert.equal(
    donut.series[0].data[0]._profileUrl,
    '/profiles?status=sent',
  )
  assert.equal(donut.series[0].type, 'pie')
  const composition = compositionOption(
    [
      { label: 'A', value: 2 },
      { label: 'B', value: 1 },
    ],
    tokens,
  )
  assert.equal(composition.series[0].type, 'bar')
  assert.equal(composition.series[0].stack, 'total')
  const lollipop = lollipopOption([{ label: 'A', value: 1 }], tokens)
  assert.equal(lollipop.series[1].type, 'scatter')
})

test('funnel and heatmap options expose plotted values', () => {
  const funnel = funnelOption(buildFunnelStages({ seen: 3, qualified: 2, sent: 1 }), tokens)
  assert.deepEqual(
    funnel.series[0].data.map((stage) => stage.value),
    [3, 2, 1],
  )
  const model = buildCooccurrenceModel({
    cells: [{ first: 'A', second: 'B', count: 2, qualified: 1, sent: 1 }],
  })
  const heatmap = heatmapOption(model, tokens)
  assert.deepEqual(heatmap.series[0].data[0].value, [0, 0, 2])
})
