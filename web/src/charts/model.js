export const LOW_BUCKET_THRESHOLD = 3

export function displayValue(value) {
  if (value == null || value === '') return 'Unknown'
  const text = String(value).replaceAll('_', ' ')
  return text === 'unknown' ? 'Unknown' : text
}

export function formatPercent(value) {
  if (value == null || Number.isNaN(Number(value))) return '—'
  return `${Math.round(Number(value) * 1000) / 10}%`
}

export function rate(part, total) {
  return total > 0 ? part / total : null
}

export function sortEntries(data) {
  return Object.entries(data || {})
    .map(([label, value]) => ({ label, value: Number(value) || 0 }))
    .filter((entry) => entry.value > 0)
    .sort(
      (a, b) =>
        b.value - a.value || displayValue(a.label).localeCompare(displayValue(b.label)),
    )
}

export function activeBuckets(dimension, scope, limit = 8) {
  const buckets = (dimension?.buckets || [])
    .map((bucket) => ({
      ...bucket,
      active: Number(bucket[scope] ?? bucket.seen ?? 0),
      seen: Number(bucket.seen ?? 0),
      qualified: Number(bucket.qualified ?? 0),
      sent: Number(bucket.sent ?? 0),
    }))
    .filter((bucket) => bucket.active > 0)
  const sorted =
    dimension?.kind === 'numeric'
      ? buckets
      : [...buckets].sort((a, b) => {
          if (b.active !== a.active) return b.active - a.active
          return displayValue(a.value).localeCompare(displayValue(b.value))
        })
  return (limit ? sorted.slice(0, limit) : sorted).map((bucket) => ({
    ...bucket,
    label: displayValue(bucket.value),
    qualRate: rate(bucket.qualified, bucket.seen) ?? 0,
    sentRate: rate(bucket.sent, bucket.seen) ?? 0,
    lowSample: bucket.active > 0 && bucket.active < LOW_BUCKET_THRESHOLD,
  }))
}

export function dimensionChartType(dimension, scope) {
  if (!dimension) return null
  const active = activeBuckets(dimension, scope, 0)
  if (active.length === 0) return null
  if (dimension.kind === 'multi') return 'lollipop'
  return active.length <= 4 ? 'donut' : 'lollipop'
}

export function buildFunnelStages(counts) {
  const seen = Number(counts?.seen || 0)
  const qualified = Number(counts?.qualified || 0)
  const sent = Number(counts?.sent || 0)
  return [
    { key: 'seen', label: 'Seen', value: seen, rate: rate(seen, seen) },
    {
      key: 'qualified',
      label: 'Qualified',
      value: qualified,
      rate: rate(qualified, seen),
    },
    { key: 'sent', label: 'Sent', value: sent, rate: rate(sent, seen) },
  ]
}

export function buildFunnelRows(dimension, scope, limit = 10) {
  return activeBuckets(dimension, scope, limit).map((bucket) => ({
    label: bucket.label,
    value: bucket.value,
    seen: bucket.seen,
    qualified: bucket.qualified,
    sent: bucket.sent,
    qualRate: bucket.qualRate,
    sentRate: bucket.sentRate,
    lowSample: bucket.lowSample,
  }))
}

export function buildCooccurrenceModel(pair) {
  const cells = (pair?.cells || []).filter((cell) => Number(cell.count) > 0)
  if (cells.length === 0) return null
  const xValues = []
  const yValues = []
  const xSeen = new Map()
  const ySeen = new Map()
  for (const cell of cells) {
    const first = displayValue(cell.first)
    const second = displayValue(cell.second)
    if (!xSeen.has(first)) {
      xSeen.set(first, 0)
      xValues.push(first)
    }
    if (!ySeen.has(second)) {
      ySeen.set(second, 0)
      yValues.push(second)
    }
    xSeen.set(first, xSeen.get(first) + Number(cell.count || 0))
    ySeen.set(second, ySeen.get(second) + Number(cell.count || 0))
  }
  xValues.sort((a, b) => xSeen.get(b) - xSeen.get(a) || a.localeCompare(b))
  yValues.sort((a, b) => ySeen.get(b) - ySeen.get(a) || a.localeCompare(b))
  const points = cells.map((cell) => ({
    x: xValues.indexOf(displayValue(cell.first)),
    y: yValues.indexOf(displayValue(cell.second)),
    first: displayValue(cell.first),
    second: displayValue(cell.second),
    count: Number(cell.count || 0),
    qualified: Number(cell.qualified || 0),
    sent: Number(cell.sent || 0),
  }))
  return {
    firstVital: pair.first_vital,
    secondVital: pair.second_vital,
    xValues,
    yValues,
    points,
    max: Math.max(...points.map((point) => point.count), 1),
  }
}

export function buildRunScatter(runs) {
  return (runs || [])
    .filter((run) => run.state === 'completed' && run.duration_seconds != null)
    .map((run) => {
      const profiles = Number(run.profile_counts?.profiles_seen || 0)
      const likes = Number(run.profile_counts?.likes_sent || 0)
      return {
        runId: run.run_id,
        profiles,
        durationMinutes: Number(run.duration_seconds) / 60,
        durationSeconds: Number(run.duration_seconds),
        likes,
        stopReason: displayValue(run.stop_reason || 'unknown'),
      }
    })
    .filter((run) => run.profiles > 0)
}

export function buildAgeGapBands(buckets) {
  const active = (buckets || [])
    .map((bucket) => {
      const label = displayValue(bucket.value)
      const value = Number(bucket.seen ?? bucket.active ?? 0)
      let sign = 0
      if (/younger/i.test(label)) sign = -1
      else if (/older/i.test(label)) sign = 1
      return { label, sign, value }
    })
    .filter((bucket) => bucket.value > 0)
  const order = [
    '3+ years younger',
    '1-2 years younger',
    'Same age',
    '1-2 years older',
    '3+ years older',
  ]
  return active.sort((a, b) => {
    const ai = order.indexOf(a.label)
    const bi = order.indexOf(b.label)
    return (ai === -1 ? 99 : ai) - (bi === -1 ? 99 : bi)
  })
}

export function buildCoverageModel(coverage, limit = 10) {
  return Object.entries(coverage || {})
    .map(([label, entry]) => ({
      label,
      count: Number(entry.count || 0),
      total: Number(entry.total || 0),
      rate: Number(entry.rate || 0),
    }))
    .filter((entry) => entry.count > 0)
    .sort((a, b) => b.rate - a.rate || a.label.localeCompare(b.label))
    .slice(0, limit)
}

export function buildCompletenessEntries(completeness) {
  const rows = (completeness || [])
    .map((entry) => ({
      label: `${entry.vitals_count} vital${entry.vitals_count === 1 ? '' : 's'}`,
      value: Number(entry.profiles || 0),
    }))
    .filter((entry) => entry.value > 0)
  return rows
}

export function buildDriftSeries(drift) {
  return (drift || []).map((entry, index) => {
    const runId = entry.run_id || `Run ${index + 1}`
    const match = runId.match(/(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})/)
    return {
      index,
      runId,
      label: match
        ? `${match[2]}-${match[3]} ${match[4]}:${match[5]}`
        : runId.slice(0, 12),
      profiles: Number(entry.profiles || 0),
      medianAge: entry.median_age == null ? null : Number(entry.median_age),
      coverageRate:
        entry.coverage_rate == null ? null : Number(entry.coverage_rate),
    }
  })
}

export function buildJobsEntries(jobs, scope, limit = 8) {
  const values = activeBuckets(
    { buckets: jobs?.values || [], kind: 'single' },
    scope,
    limit,
  )
  const keywords = activeBuckets(
    { buckets: jobs?.keywords || [], kind: 'single' },
    scope,
    limit,
  )
  return { values, keywords }
}

export function signedAgeGap(entry) {
  if (entry.sign < 0) return -entry.value
  return entry.value
}
