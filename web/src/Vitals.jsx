import { useState } from 'react'
import { Chart, ChartDataTable } from './Chart.jsx'
import {
  activeBuckets,
  buildAgeGapBands,
  buildCooccurrenceModel,
  buildCompletenessEntries,
  buildCoverageModel,
  buildDriftSeries,
  buildFunnelRows,
  buildFunnelStages,
  buildJobsEntries,
  dimensionChartType,
} from './charts/model.js'
import {
  bucketRateOption,
  divergingAgeGapOption,
  donutOption,
  funnelOption,
  gaugeOption,
  heatmapOption,
  histogramOption,
  lollipopOption,
  radialCoverageOption,
  trendOption,
  treemapOption,
} from './charts/options.js'
import { readChartTokens } from './charts/tokens.js'
import {
  SECTION_IDS,
  buildVitalProfilesUrl,
} from './navigation.js'

const LOW_SAMPLE_THRESHOLD = 10
const LOW_BUCKET_THRESHOLD = 3
const MAX_CARD_BUCKETS = 8
const MAX_JOB_VALUES = 8
const MAX_JOB_KEYWORDS = 12

const SCOPES = [
  { id: 'seen', label: 'All profiles' },
  { id: 'qualified', label: 'Qualified' },
  { id: 'sent', label: 'Sent likes' },
]

const CORE_DIMENSIONS = ['Gender']
const IDENTITY_DIMENSIONS = [
  'Sexuality',
  'Relationship type',
  'Dating intentions',
  'Children',
  'Family plans',
]
const LIFESTYLE_DIMENSIONS = [
  'Drinking',
  'Smoking',
  'Drugs',
  'Marijuana',
  'Vices',
]
const BACKGROUND_FUN_DIMENSIONS = [
  'Religion',
  'Ethnicity',
  'Languages Spoken',
  'Hometown',
  'Location',
  'Zodiac Sign',
  'Pets',
]

function formatPercent(value) {
  if (value == null || Number.isNaN(Number(value))) return '—'
  return `${Math.round(Number(value) * 1000) / 10}%`
}

function formatNumber(value, digits = 1) {
  if (value == null || Number.isNaN(Number(value))) return '—'
  return Number(value).toFixed(digits)
}

function formatAge(value) {
  if (value == null || Number.isNaN(Number(value))) return '—'
  const numeric = Number(value)
  return Number.isInteger(numeric) ? String(numeric) : formatNumber(numeric, 1)
}

function displayValue(value) {
  if (value == null || value === '') return 'Unknown'
  const text = String(value).replaceAll('_', ' ')
  return text === 'unknown' ? 'Unknown' : text
}

function rate(part, total) {
  return total > 0 ? part / total : null
}

function handleVitalLinkClick(event, options) {
  const { vital, value, scope, onOpenProfiles } = options
  if (
    !onOpenProfiles ||
    !vital ||
    value == null ||
    String(value) === '' ||
    event.defaultPrevented ||
    event.button !== 0 ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey
  ) {
    return
  }
  event.preventDefault()
  onOpenProfiles({ vital, value: String(value), scope })
}

function handleChartProfileSelect(url, onOpenProfiles) {
  if (!url || !onOpenProfiles) return
  const query = url.includes('?') ? url.slice(url.indexOf('?') + 1) : ''
  const params = new URLSearchParams(query)
  const vital = params.get('vital_filter')
  const value = params.get('vital_value')
  if (!vital || value == null) return
  const scope =
    params.get('status') === 'sent'
      ? 'sent'
      : params.get('verdict') === 'in_campania'
        ? 'qualified'
        : 'seen'
  onOpenProfiles({ vital, value, scope })
}

function withProfileLink(entry, vital, value, scope, redact, onOpenProfiles) {
  if (!onOpenProfiles || value == null || String(value) === '') return entry
  return {
    ...entry,
    _profileUrl: buildVitalProfilesUrl({ vital, value, scope, redact }),
  }
}

function VitalLink({ url, children }) {
  if (!url) return children
  return (
    <a
      className="vitals-chart-link"
      href={url}
      onClick={(event) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
          return
        }
        event.preventDefault()
        window.history.pushState(window.history.state, '', url)
        window.dispatchEvent(new PopStateEvent('popstate'))
      }}
    >
      {children}
    </a>
  )
}

function VitalGlyph({ size = 18 }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className="icon"
    >
      <circle cx="12" cy="8" r="3.5" />
      <path d="M5 20a7 7 0 0 1 14 0" />
      <path d="M18 4l1 2 2 1-2 1-1 2-1-2-2-1 2-1 1-2z" />
    </svg>
  )
}

function CardHeader({ title, meta }) {
  return (
    <div className="vitals-card-head">
      <h3 className="font-display vitals-card-title">{title}</h3>
      {meta && <span className="vitals-card-meta tabular-nums">{meta}</span>}
    </div>
  )
}

function EmptyCard({ title, text, meta }) {
  return (
    <article className="m3-card section-card vitals-card">
      <CardHeader title={title} meta={meta} />
      <p className="muted">{text}</p>
    </article>
  )
}

function DistributionCard({
  title,
  dimension,
  scope,
  emptyText = 'No data yet.',
  limit = MAX_CARD_BUCKETS,
  redact = false,
  onOpenProfiles = null,
}) {
  if (!dimension) {
    return <EmptyCard title={title} text={emptyText} />
  }
  const meta = dimension.total
    ? `${dimension.total} with vital${
        dimension.kind === 'multi' ? ' · multi-select' : ''
      }`
    : dimension.kind === 'multi'
      ? 'multi-select'
      : undefined
  const chartType = dimensionChartType(dimension, scope)
  if (!chartType) {
    return (
      <EmptyCard
        title={title}
        meta={meta}
        text={
          scope === 'seen'
            ? emptyText
            : `No ${scope === 'qualified' ? 'qualified' : 'sent-like'} profiles recorded here yet.`
        }
      />
    )
  }
  const tokens = readChartTokens()
  const buckets = activeBuckets(dimension, scope, limit).map((bucket) =>
    withProfileLink(
      {
        label: bucket.label,
        value: bucket.active,
        seen: bucket.seen,
        qualified: bucket.qualified,
        sent: bucket.sent,
        qualRate: bucket.qualRate,
        sentRate: bucket.sentRate,
        lowSample: bucket.lowSample,
      },
      title,
      bucket.value,
      scope,
      redact,
      onOpenProfiles,
    ),
  )
  const total = buckets.reduce((sum, bucket) => sum + bucket.value, 0)
  const option =
    chartType === 'donut'
      ? donutOption(buckets, tokens, { centerLabel: total })
      : lollipopOption(buckets, tokens)
  const chartHeight =
    chartType === 'donut'
      ? 238
      : Math.max(120, buckets.length * 36 + 28)
  const rows = buckets.map((bucket) => ({
    label: bucket.label,
    active: bucket.value,
    seen: bucket.seen,
    qualified: bucket.qualified,
    sent: bucket.sent,
    lowSample: bucket.lowSample,
    _profileUrl: bucket._profileUrl,
  }))
  return (
    <article className="m3-card section-card vitals-card">
      <CardHeader title={title} meta={meta} />
      <Chart
        option={option}
        height={chartHeight}
        ariaLabel={`${title} distribution: ${rows
          .map((row) => `${row.label} ${row.active}`)
          .join(', ')}`}
        onSelect={(url) => handleChartProfileSelect(url, onOpenProfiles)}
      />
      <ChartDataTable
        caption={`${title} distribution exact values`}
        columns={[
          {
            key: 'label',
            label: 'Value',
            render: (row) => (
              <VitalLink url={row._profileUrl}>
                {row.label}
                {row.lowSample ? ' · low N' : ''}
              </VitalLink>
            ),
          },
          { key: 'active', label: 'Active' },
          { key: 'seen', label: 'Seen' },
          { key: 'qualified', label: 'Qualified' },
          { key: 'sent', label: 'Sent' },
        ]}
        rows={rows}
      />
    </article>
  )
}

function HistogramCard({
  title,
  dimension,
  summary,
  scope,
  unit = '',
  emptyText = 'No data yet.',
  redact = false,
  onOpenProfiles = null,
}) {
  if (!dimension || !dimension.buckets || dimension.buckets.length === 0) {
    return <EmptyCard title={title} text={emptyText} />
  }
  const buckets = activeBuckets(dimension, scope, MAX_CARD_BUCKETS).map(
    (bucket) =>
      withProfileLink(
        {
          label: bucket.label,
          value: bucket.active,
          active: bucket.active,
          seen: bucket.seen,
          qualified: bucket.qualified,
          sent: bucket.sent,
          lowSample: bucket.lowSample,
        },
        title,
        bucket.value,
        scope,
        redact,
        onOpenProfiles,
      ),
  )
  if (buckets.length === 0) {
    return (
      <EmptyCard
        title={title}
        meta={`${dimension.total || 0} with vital`}
        text={
          scope === 'seen'
            ? emptyText
            : `No ${scope === 'qualified' ? 'qualified' : 'sent-like'} profiles recorded here yet.`
        }
      />
    )
  }
  const tokens = readChartTokens()
  const option = histogramOption(buckets, tokens)
  const summaryTiles = [
    ['Median', summary?.median == null ? '—' : `${formatAge(summary.median)}${unit}`],
    ['Mean', summary?.mean == null ? '—' : `${formatNumber(summary.mean)}${unit}`],
    [
      'Range',
      summary?.min == null || summary?.max == null
        ? '—'
        : `${summary.min}–${summary.max}${unit}`,
    ],
    ['Unknown', summary?.unknown ?? 0],
  ]
  const rows = buckets.map((bucket) => ({
    label: bucket.label,
    active: bucket.active,
    seen: bucket.seen,
    qualified: bucket.qualified,
    sent: bucket.sent,
    lowSample: bucket.lowSample,
    _profileUrl: bucket._profileUrl,
  }))
  return (
    <article className="m3-card section-card vitals-card">
      <CardHeader
        title={title}
        meta={`${dimension.total || 0} with vital`}
      />
      <div className="vitals-summary-tiles">
        {summaryTiles.map(([label, value]) => (
          <div className="vitals-summary-tile" key={label}>
            <p className="tile-label">{label}</p>
            <p className="vitals-summary-value tabular-nums">{value}</p>
          </div>
        ))}
      </div>
      <Chart
        option={option}
        height={224}
        ariaLabel={`${title} histogram: ${rows
          .map((row) => `${row.label} ${row.active}${unit}`)
          .join(', ')}`}
        onSelect={(url) => handleChartProfileSelect(url, onOpenProfiles)}
      />
      <ChartDataTable
        caption={`${title} histogram exact values`}
        columns={[
          {
            key: 'label',
            label: 'Bucket',
            render: (row) => (
              <VitalLink url={row._profileUrl}>
                {row.label}
                {row.lowSample ? ' · low N' : ''}
              </VitalLink>
            ),
          },
          { key: 'active', label: 'Active' },
          { key: 'seen', label: 'Seen' },
          { key: 'qualified', label: 'Qualified' },
          { key: 'sent', label: 'Sent' },
        ]}
        rows={rows}
      />
    </article>
  )
}

function FunnelCard({
  distributions,
  outcomeCounts,
  redact = false,
  onOpenProfiles = null,
}) {
  const labels = Object.keys(distributions || {}).sort((a, b) =>
    a.localeCompare(b),
  )
  const [selected, setSelected] = useState('')
  if (labels.length === 0) {
    return (
      <EmptyCard
        title="Funnel by vital"
        text="No vital dimensions available for funnel rates yet."
      />
    )
  }
  const selectedLabel = labels.includes(selected)
    ? selected
    : labels.includes('Age')
      ? 'Age'
      : labels[0]
  const dimension = distributions[selectedLabel]
  const stages = buildFunnelStages(outcomeCounts)
  const hasOutcomes = Number(outcomeCounts?.seen || 0) > 0
  const rows = buildFunnelRows(dimension, 'seen', 10).map((row) =>
    withProfileLink(
      row,
      selectedLabel,
      row.value,
      'seen',
      redact,
      onOpenProfiles,
    ),
  )
  const tokens = readChartTokens()
  const funnel = hasOutcomes ? funnelOption(stages, tokens) : null
  const bucketChart = rows.length ? bucketRateOption(rows, tokens) : null

  return (
    <article className="m3-card section-card vitals-card vitals-card-wide">
      <div className="vitals-card-head vitals-card-head-wrap">
        <div>
          <h3 className="font-display vitals-card-title">Funnel by vital</h3>
          <p className="muted vitals-card-note">
            Qualified = in-Campania verdict · Sent = like sent · bucket counts
            stay in seen-profile units
          </p>
        </div>
        <label className="vitals-select-label">
          <span className="sr-only">Select vital dimension</span>
          <select
            className="vitals-select"
            value={selectedLabel}
            onChange={(event) => setSelected(event.target.value)}
            aria-label="Select vital dimension for funnel"
          >
            {labels.map((label) => (
              <option key={label} value={label}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="vitals-funnel-layout">
        <section className="vitals-subsection">
          <h4 className="section-subtitle">Overall outcome funnel</h4>
          {funnel ? (
            <>
              <Chart
                option={funnel}
                height={238}
                ariaLabel={`Overall funnel: ${stages
                  .map((stage) => `${stage.label} ${stage.value}`)
                  .join(', ')}`}
              />
              <ChartDataTable
                caption="Overall outcome funnel exact values"
                columns={[
                  { key: 'label', label: 'Stage' },
                  { key: 'value', label: 'Profiles' },
                  { key: 'rate', label: 'Of seen' },
                ]}
                rows={stages.map((stage) => ({
                  ...stage,
                  rate: stage.rate == null ? '—' : formatPercent(stage.rate),
                }))}
              />
            </>
          ) : (
            <p className="muted">No outcome counts recorded yet.</p>
          )}
        </section>
        <section className="vitals-subsection vitals-funnel-buckets">
          <h4 className="section-subtitle">
            {selectedLabel} buckets
          </h4>
          {bucketChart ? (
            <>
              <Chart
                option={bucketChart}
                height={Math.max(200, rows.length * 34 + 72)}
                ariaLabel={`${selectedLabel} funnel buckets: ${rows
                  .map(
                    (row) =>
                      `${row.label}, ${row.seen} seen, ${row.qualified} qualified, ${row.sent} sent`,
                  )
                  .join('; ')}`}
                onSelect={(url) =>
                  handleChartProfileSelect(url, onOpenProfiles)
                }
              />
              <ChartDataTable
                caption={`${selectedLabel} funnel bucket exact values`}
                columns={[
                  {
                    key: 'label',
                    label: 'Bucket',
                    render: (row) => (
                      <VitalLink url={row._profileUrl}>
                        {row.label}
                        {row.lowSample ? ' · low N' : ''}
                      </VitalLink>
                    ),
                  },
                  { key: 'seen', label: 'Seen' },
                  {
                    key: 'qualified',
                    label: 'Qualified (%)',
                    render: (row) =>
                      `${row.qualified} (${formatPercent(row.qualRate)})`,
                  },
                  {
                    key: 'sent',
                    label: 'Sent (%)',
                    render: (row) =>
                      `${row.sent} (${formatPercent(row.sentRate)})`,
                  },
                ]}
                rows={rows}
              />
            </>
          ) : (
            <p className="muted">No buckets for this vital yet.</p>
          )}
        </section>
      </div>
    </article>
  )
}

function CooccurrenceCard({ pairs }) {
  const activePairs = (pairs || []).filter(
    (pair) => pair.cells && pair.cells.length > 0,
  )
  const [selectedKey, setSelectedKey] = useState('')
  if (activePairs.length === 0) {
    return (
      <EmptyCard
        title="Co-occurrence"
        text="No profile has both sides of a vital pair recorded yet."
      />
    )
  }
  const pairKey = (pair) => `${pair.first_vital}-${pair.second_vital}`
  const selectedPair =
    activePairs.find((pair) => pairKey(pair) === selectedKey) ||
    activePairs[0]
  const model = buildCooccurrenceModel(selectedPair)
  const tokens = readChartTokens()
  const option = model ? heatmapOption(model, tokens) : null
  const rows = model
    ? model.points.map((point) => ({
        first: point.first,
        second: point.second,
        count: point.count,
        qualified: point.qualified,
        sent: point.sent,
      }))
    : []
  return (
    <article className="m3-card section-card vitals-card vitals-card-wide">
      <div className="vitals-card-head vitals-card-head-wrap">
        <CardHeader
          title="Co-occurrence"
          meta={`${activePairs.length} pairs`}
        />
        {activePairs.length > 1 && (
          <label className="vitals-select-label">
            <span className="sr-only">Select co-occurrence pair</span>
            <select
              className="vitals-select"
              value={pairKey(selectedPair)}
              onChange={(event) => setSelectedKey(event.target.value)}
              aria-label="Select co-occurrence pair"
            >
              {activePairs.map((pair) => (
                <option key={pairKey(pair)} value={pairKey(pair)}>
                  {pair.first_vital} × {pair.second_vital}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {model ? (
        <>
          <h4 className="section-subtitle">
            {selectedPair.first_vital} × {selectedPair.second_vital}
          </h4>
          <Chart
            option={option}
            height={Math.max(210, model.yValues.length * 40 + 100)}
            ariaLabel={`${selectedPair.first_vital} by ${selectedPair.second_vital} co-occurrence heatmap`}
          />
          <ChartDataTable
            caption={`${selectedPair.first_vital} by ${selectedPair.second_vital} co-occurrence exact values`}
            columns={[
              { key: 'first', label: selectedPair.first_vital },
              { key: 'second', label: selectedPair.second_vital },
              { key: 'count', label: 'Seen' },
              { key: 'qualified', label: 'Qualified' },
              { key: 'sent', label: 'Sent' },
            ]}
            rows={rows}
          />
        </>
      ) : (
        <p className="muted">No co-occurrence cells for this pair.</p>
      )}
    </article>
  )
}

function DriftCard({ drift }) {
  const entries = drift || []
  if (entries.length === 0) {
    return (
      <EmptyCard
        title="Per-run drift"
        text="No runs with profile records yet."
      />
    )
  }
  const series = buildDriftSeries(entries)
  const tokens = readChartTokens()
  const hasAge = series.some((entry) => entry.medianAge != null)
  const hasCoverage = series.some((entry) => entry.coverageRate != null)
  return (
    <article className="m3-card section-card vitals-card vitals-card-wide">
      <CardHeader title="Per-run drift" meta={`${entries.length} runs`} />
      {(hasAge || hasCoverage) && (
        <div className="vitals-two-col">
          {hasAge && (
            <section className="vitals-subsection">
              <h4 className="section-subtitle">Median age</h4>
              <Chart
                option={trendOption(series, 'medianAge', tokens, { unit: ' yr' })}
                height={190}
                ariaLabel={`Median age by run: ${series
                  .map((entry) => `${entry.runId} ${entry.medianAge ?? 'no data'}`)
                  .join(', ')}`}
              />
            </section>
          )}
          {hasCoverage && (
            <section className="vitals-subsection">
              <h4 className="section-subtitle">Vital coverage</h4>
              <Chart
                option={trendOption(series, 'coverageRate', tokens, {
                  percent: true,
                })}
                height={190}
                ariaLabel={`Coverage by run: ${series
                  .map(
                    (entry) =>
                      `${entry.runId} ${
                        entry.coverageRate == null
                          ? 'no data'
                          : formatPercent(entry.coverageRate)
                      }`,
                  )
                  .join(', ')}`}
              />
            </section>
          )}
        </div>
      )}
      <div className="table-scroll">
        <table className="compact-table vitals-drift-table">
          <thead>
            <tr>
              <th>Run</th>
              <th>Profiles</th>
              <th>Median age</th>
              <th>Top dating intention</th>
              <th>Top relationship type</th>
              <th>Coverage</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((entry) => (
              <tr key={entry.run_id || 'run'}>
                <td className="vitals-run-id">{entry.run_id || '—'}</td>
                <td className="tabular-nums">{entry.profiles}</td>
                <td className="tabular-nums">
                  {formatAge(entry.median_age)}
                </td>
                <td>{entry.top_dating_intention ? displayValue(entry.top_dating_intention) : '—'}</td>
                <td>{entry.top_relationship_type ? displayValue(entry.top_relationship_type) : '—'}</td>
                <td className="tabular-nums">
                  {formatPercent(entry.coverage_rate)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  )
}

function SenderCard({ sender, redact = false, onOpenProfiles = null }) {
  if (!sender || !sender.available) {
    return (
      <EmptyCard
        title="Sender comparisons"
        text="Unavailable. Add valid sender.age, sender.languages, and sender.looking_for to HINGE_CONFIG (default config.json) to unlock relative cards."
      />
    )
  }
  const ageGap = sender.age_gap
  const shared = sender.shared_languages
  const intent = sender.intent_overlap
  const tokens = readChartTokens()
  const bands = buildAgeGapBands(ageGap?.buckets)
  const sharedEntries = activeBuckets(
    { kind: 'single', buckets: shared?.matches || [] },
    'seen',
    6,
  ).map((entry) =>
    withProfileLink(
      { ...entry, value: entry.active },
      'Languages Spoken',
      entry.value,
      'seen',
      redact,
      onOpenProfiles,
    ),
  )
  const intentEntries = activeBuckets(
    { kind: 'single', buckets: intent?.matched_options || [] },
    'seen',
    6,
  ).map((entry) =>
    withProfileLink(
      { ...entry, value: entry.active },
      'Dating intentions',
      entry.value,
      'seen',
      redact,
      onOpenProfiles,
    ),
  )
  const sharedRate = Number(shared?.rate || 0) * 100
  const intentRate = Number(intent?.rate || 0) * 100
  const sharedRows = [
    {
      label: 'Shared languages',
      matched: shared?.matched_profiles ?? 0,
      total: shared?.profiles_with_languages ?? 0,
      rate: formatPercent(shared?.rate),
    },
  ]
  const intentRows = [
    {
      label: 'Intent overlap',
      matched: intent?.matched_profiles ?? 0,
      total: intent?.profiles_with_intentions ?? 0,
      rate: formatPercent(intent?.rate),
    },
  ]
  return (
    <article className="m3-card section-card vitals-card vitals-card-wide">
      <CardHeader title="Sender comparisons" meta="Configured sender" />
      <div className="vitals-sender-grid">
        <section className="vitals-subsection vitals-sender-age">
          <h4 className="section-subtitle">
            Age gap vs sender age {ageGap?.sender_age ?? '—'}
          </h4>
          {bands.length ? (
            <>
              <Chart
                option={divergingAgeGapOption(bands, tokens)}
                height={222}
                ariaLabel={`Age gap vs sender age ${ageGap?.sender_age ?? ''}: ${bands
                  .map((band) => `${band.label} ${band.value}`)
                  .join(', ')}`}
              />
              <ChartDataTable
                caption="Sender age gap exact values"
                columns={[
                  { key: 'label', label: 'Band' },
                  { key: 'value', label: 'Profiles' },
                ]}
                rows={bands}
              />
            </>
          ) : (
            <p className="muted">No profile ages recorded yet.</p>
          )}
          <p className="muted vitals-card-note tabular-nums">
            Median gap {formatAge(ageGap?.summary?.median)} · Mean{' '}
            {formatNumber(ageGap?.summary?.mean)}
          </p>
        </section>
        <section className="vitals-subsection">
          <h4 className="section-subtitle">
            Shared languages · {shared?.matched_profiles ?? 0} of{' '}
            {shared?.profiles_with_languages ?? 0} (
            {formatPercent(shared?.rate)})
          </h4>
          {(shared?.sender_languages || []).length > 0 && (
            <p className="vitals-chip-row">
              {(shared.sender_languages || []).map((language) => (
                <span className="chip" key={language}>
                  {language}
                </span>
              ))}
            </p>
          )}
          <Chart
            option={gaugeOption(sharedRate, tokens, {
              label: 'Shared languages',
            })}
            height={154}
            ariaLabel={`Shared languages overlap ${formatPercent(shared?.rate)}`}
          />
          <ChartDataTable
            caption="Shared language overlap exact values"
            columns={[
              { key: 'label', label: 'Metric' },
              { key: 'matched', label: 'Matched' },
              { key: 'total', label: 'With languages' },
              { key: 'rate', label: 'Rate' },
            ]}
            rows={sharedRows}
          />
          {sharedEntries.length > 0 ? (
            <>
              <Chart
                option={lollipopOption(sharedEntries, tokens)}
                height={Math.max(112, sharedEntries.length * 34 + 24)}
                ariaLabel={`Shared languages: ${sharedEntries
                  .map((entry) => `${entry.label} ${entry.value}`)
                  .join(', ')}`}
                onSelect={(url) =>
                  handleChartProfileSelect(url, onOpenProfiles)
                }
              />
              <ChartDataTable
                caption="Shared language match counts"
                columns={[
                  {
                    key: 'label',
                    label: 'Language',
                    render: (row) => (
                      <VitalLink url={row._profileUrl}>
                        {row.label}
                      </VitalLink>
                    ),
                  },
                  { key: 'value', label: 'Profiles' },
                ]}
                rows={sharedEntries}
              />
            </>
          ) : (
            <p className="muted">No shared languages recorded yet.</p>
          )}
        </section>
        <section className="vitals-subsection">
          <h4 className="section-subtitle">
            Intent overlap · {intent?.matched_profiles ?? 0} of{' '}
            {intent?.profiles_with_intentions ?? 0} (
            {formatPercent(intent?.rate)})
          </h4>
          <p className="muted vitals-card-note">
            Looking for: {displayValue(intent?.sender_looking_for)}
          </p>
          <Chart
            option={gaugeOption(intentRate, tokens, { label: 'Intent overlap' })}
            height={154}
            ariaLabel={`Intent overlap ${formatPercent(intent?.rate)}`}
          />
          <ChartDataTable
            caption="Intent overlap exact values"
            columns={[
              { key: 'label', label: 'Metric' },
              { key: 'matched', label: 'Matched' },
              { key: 'total', label: 'With intentions' },
              { key: 'rate', label: 'Rate' },
            ]}
            rows={intentRows}
          />
          {intentEntries.length > 0 ? (
            <>
              <Chart
                option={lollipopOption(intentEntries, tokens)}
                height={Math.max(112, intentEntries.length * 34 + 24)}
                ariaLabel={`Matching intentions: ${intentEntries
                  .map((entry) => `${entry.label} ${entry.value}`)
                  .join(', ')}`}
                onSelect={(url) =>
                  handleChartProfileSelect(url, onOpenProfiles)
                }
              />
              <ChartDataTable
                caption="Intent overlap match counts"
                columns={[
                  {
                    key: 'label',
                    label: 'Intention',
                    render: (row) => (
                      <VitalLink url={row._profileUrl}>
                        {row.label}
                      </VitalLink>
                    ),
                  },
                  { key: 'value', label: 'Profiles' },
                ]}
                rows={intentEntries}
              />
            </>
          ) : (
            <p className="muted">No matching dating intentions yet.</p>
          )}
        </section>
      </div>
    </article>
  )
}

function JobsCard({ jobs, scope, redact = false, onOpenProfiles = null }) {
  const values = jobs?.values || []
  const keywords = jobs?.keywords || []
  if (values.length === 0 && keywords.length === 0) {
    return <EmptyCard title="Top jobs" text="No job values recorded yet." />
  }
  const tokens = readChartTokens()
  const prepared = buildJobsEntries(jobs, scope, MAX_JOB_VALUES)
  const valueEntries = prepared.values.map((entry) =>
    withProfileLink(
      { ...entry, value: entry.active },
      'Job',
      entry.value,
      scope,
      redact,
      onOpenProfiles,
    ),
  )
  const keywordEntries = buildJobsEntries(
    jobs,
    scope,
    MAX_JOB_KEYWORDS,
  ).keywords.map((entry) => ({ ...entry, value: entry.active }))
  const renderPanel = (title, entries, filterable) => (
    <section className="vitals-subsection">
      <h4 className="section-subtitle">{title}</h4>
      {entries.length ? (
        <>
          <Chart
            option={treemapOption(entries, tokens)}
            height={246}
            ariaLabel={`${title}: ${entries
              .map((entry) => `${entry.label} ${entry.value}`)
              .join(', ')}`}
            onSelect={(url) => handleChartProfileSelect(url, onOpenProfiles)}
          />
          <ChartDataTable
            caption={`${title} exact values`}
            columns={[
              {
                key: 'label',
                label: 'Term',
                render: (row) =>
                  filterable ? (
                    <VitalLink url={row._profileUrl}>{row.label}</VitalLink>
                  ) : (
                    row.label
                  ),
              },
              { key: 'value', label: 'Active' },
              { key: 'seen', label: 'Seen' },
            ]}
            rows={entries}
          />
        </>
      ) : (
        <p className="muted">
          No {scope === 'seen' ? '' : `${scope} `}values recorded yet.
        </p>
      )}
    </section>
  )
  return (
    <article className="m3-card section-card vitals-card vitals-card-wide">
      <CardHeader
        title="Top jobs"
        meta={`${values.length} values · ${keywords.length} keywords`}
      />
      <div className="vitals-two-col">
        {renderPanel('Values', valueEntries, true)}
        {renderPanel('Keywords', keywordEntries, false)}
      </div>
    </article>
  )
}

function CoverageCard({ coverage }) {
  const entries = Object.entries(coverage || {})
    .map(([label, entry]) => ({ label, ...entry }))
    .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label))
  if (entries.length === 0) {
    return (
      <EmptyCard
        title="Vital coverage"
        text="No coverage diagnostics available yet."
      />
    )
  }
  const charted = buildCoverageModel(coverage, 8)
  const tokens = readChartTokens()
  return (
    <article className="m3-card section-card vitals-card">
      <CardHeader
        title="Vital coverage"
        meta={`${entries.length} canonical dimensions`}
      />
      {charted.length ? (
        <Chart
          option={radialCoverageOption(charted, tokens)}
          height={330}
          ariaLabel={`Vital coverage: ${charted
            .map((entry) => `${entry.label} ${formatPercent(entry.rate)}`)
            .join(', ')}`}
        />
      ) : (
        <p className="muted">No vital coverage recorded yet.</p>
      )}
      <ChartDataTable
        caption="Vital coverage exact values"
        columns={[
          { key: 'label', label: 'Dimension' },
          {
            key: 'count',
            label: 'Coverage',
            render: (row) =>
              `${row.count}/${row.total} · ${formatPercent(row.rate)}`,
          },
        ]}
        rows={entries}
      />
    </article>
  )
}

function QualityCard({ quality, profileCount }) {
  const rawLabels = quality?.raw_labels || []
  const unmapped = quality?.unmapped_labels || []
  const invalid = Object.entries(quality?.invalid_values || {}).filter(
    ([, count]) => Number(count) > 0,
  )
  const completeness = quality?.completeness || []
  const perRun = quality?.per_run || []
  const completenessEntries = buildCompletenessEntries(completeness)
  const completenessTotal = completenessEntries.reduce(
    (sum, entry) => sum + entry.value,
    0,
  )
  const tokens = readChartTokens()
  return (
    <article className="m3-card section-card vitals-card">
      <CardHeader
        title="Data quality"
        meta={`${rawLabels.length} raw labels observed`}
      />
      <div className="vitals-quality-block">
        <h4 className="section-subtitle">Unmapped labels</h4>
        {unmapped.length === 0 ? (
          <p className="muted">
            All observed vital labels map to canonical dimensions.
          </p>
        ) : (
          <div className="vitals-chip-row">
            {unmapped.map((entry) => (
              <span className="chip vitals-warning-chip" key={entry.label}>
                <strong>{entry.label}</strong>: {entry.count}
              </span>
            ))}
          </div>
        )}
      </div>
      <div className="vitals-quality-block">
        <h4 className="section-subtitle">Invalid values</h4>
        {invalid.length === 0 ? (
          <p className="muted">No invalid numeric values recorded.</p>
        ) : (
          <div className="vitals-chip-row">
            {invalid.map(([label, count]) => (
              <span className="chip vitals-warning-chip" key={label}>
                <strong>{label}</strong>: {count}
              </span>
            ))}
          </div>
        )}
      </div>
      <div className="vitals-quality-block">
        <h4 className="section-subtitle">
          Completeness ({profileCount} profiles)
        </h4>
        {completenessEntries.length === 0 ? (
          <p className="muted">No profile records yet.</p>
        ) : (
          <>
            <Chart
              option={donutOption(completenessEntries, tokens, {
                centerLabel: completenessTotal,
                centerSub: 'profiles',
              })}
              height={224}
              ariaLabel={`Vital completeness: ${completenessEntries
                .map((entry) => `${entry.label} ${entry.value}`)
                .join(', ')}`}
            />
            <ChartDataTable
              caption="Vital completeness distribution"
              columns={[
                { key: 'label', label: 'Vitals recorded' },
                { key: 'value', label: 'Profiles' },
              ]}
              rows={completenessEntries}
            />
          </>
        )}
      </div>
      <details className="m3-details vitals-quality-details">
        <summary>Raw labels observed ({rawLabels.length})</summary>
        {rawLabels.length === 0 ? (
          <p className="muted">No vital labels observed yet.</p>
        ) : (
          <div className="vitals-chip-row">
            {rawLabels.map((entry) => (
              <span className="chip" key={entry.label}>
                <strong>{entry.label}</strong>: {entry.count}
              </span>
            ))}
          </div>
        )}
      </details>
      <div className="vitals-quality-block">
        <h4 className="section-subtitle">Per-run coverage</h4>
        {perRun.length === 0 ? (
          <p className="muted">No runs with profile records yet.</p>
        ) : (
          <div className="table-scroll">
            <table className="compact-table">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Profiles</th>
                  <th>Avg vitals</th>
                  <th>Coverage</th>
                </tr>
              </thead>
              <tbody>
                {perRun.map((entry) => (
                  <tr key={entry.run_id || 'run'}>
                    <td className="vitals-run-id">{entry.run_id || '—'}</td>
                    <td className="tabular-nums">{entry.profiles}</td>
                    <td className="tabular-nums">
                      {formatNumber(entry.average_vitals)}
                    </td>
                    <td className="tabular-nums">
                      {formatPercent(entry.coverage_rate)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </article>
  )
}

function VitalsGroup({ id, title, children }) {
  return (
    <div className="vitals-group" id={id}>
      <h3 className="font-display vitals-group-title">{title}</h3>
      <div className="vitals-grid">{children}</div>
    </div>
  )
}

export default function ProfileVitals({
  vitals,
  redact = false,
  onOpenProfiles = null,
}) {
  const [scope, setScope] = useState('seen')
  const data = vitals || {}
  const counts = data.outcome_counts || { seen: 0, qualified: 0, sent: 0 }
  const activeProfiles = Number(counts[scope] ?? 0)
  const lowSample =
    activeProfiles > 0 && activeProfiles < LOW_SAMPLE_THRESHOLD
  const distributions = data.distributions || {}
  const redaction = data.redaction || {}
  const shownLabels = new Set([
    ...CORE_DIMENSIONS,
    ...IDENTITY_DIMENSIONS,
    ...LIFESTYLE_DIMENSIONS,
    ...BACKGROUND_FUN_DIMENSIONS,
    'Age',
    'Height',
    'Job',
  ])
  const extraLabels = Object.keys(distributions)
    .filter((label) => !shownLabels.has(label))
    .sort((a, b) => a.localeCompare(b))
  const hasProfiles = Number(data.profile_count || 0) > 0

  const dimensionCard = (label, emptyText = 'No data yet.') => {
    const omitted = (redaction.omitted_dimensions || []).includes(label)
    return (
      <DistributionCard
        key={label}
        title={label}
        dimension={distributions[label]}
        scope={scope}
        emptyText={omitted ? 'Omitted in redaction mode.' : emptyText}
        redact={redact}
        onOpenProfiles={onOpenProfiles}
      />
    )
  }

  return (
    <section
      className="vitals-section"
      id={SECTION_IDS.vitals}
      aria-label="Profile Vitals"
    >
      <header className="vitals-head">
        <div className="vitals-title-group">
          <span className="m3-icon-badge section-badge" aria-hidden="true">
            <VitalGlyph />
          </span>
          <div>
            <h2 className="font-display vitals-title">Profile Vitals</h2>
            <p className="muted vitals-subtitle">
              Pool distributions, outcome funnels, coverage, and drift from
              profile audit records
            </p>
          </div>
        </div>
        <div className="vitals-controls">
          <div
            className="vitals-scope-toggle"
            role="group"
            aria-label="Vitals scope"
          >
            {SCOPES.map((option) => (
              <button
                key={option.id}
                type="button"
                className={`vitals-scope-btn${
                  scope === option.id ? ' is-active' : ''
                }`}
                aria-pressed={scope === option.id}
                onClick={() => setScope(option.id)}
              >
                {option.label}
                <span className="vitals-scope-count tabular-nums">
                  {Number(counts[option.id] ?? 0)}
                </span>
              </button>
            ))}
          </div>
          {lowSample && (
            <span className="low-sample-pill" role="status">
              Low sample · {activeProfiles} profile
              {activeProfiles === 1 ? '' : 's'}
            </span>
          )}
        </div>
      </header>

      {redaction.redacted && (
        <div className="m3-callout vitals-redaction-note" role="status">
          <p>
            Redaction active: omitted{' '}
            {(redaction.omitted_dimensions || []).length
              ? redaction.omitted_dimensions.join(', ')
              : 'no dimensions'}
            ; hid {redaction.hidden_buckets ?? 0} small bucket
            {(redaction.hidden_buckets ?? 0) === 1 ? '' : 's'} covering{' '}
            {redaction.hidden_profiles ?? 0} profile
            {(redaction.hidden_profiles ?? 0) === 1 ? '' : 's'}. Coverage
            diagnostics remain available.
          </p>
        </div>
      )}

      {!hasProfiles || !data.available ? (
        <div className="m3-card section-card vitals-empty-state">
          <h3 className="font-display vitals-card-title">
            No profile vitals yet
          </h3>
          <p className="muted">
            Profile records with extracted vitals will populate these cards
            automatically as runs complete or flush.
          </p>
        </div>
      ) : (
        <div className="vitals-stack">
          <VitalsGroup
            id={SECTION_IDS.vitalsAgeHeightGender}
            title="Age, height & gender"
          >
            <HistogramCard
              title="Age"
              dimension={distributions.Age}
              summary={data.age_summary}
              scope={scope}
              emptyText="No age vital recorded yet."
              redact={redact}
              onOpenProfiles={onOpenProfiles}
            />
            <HistogramCard
              title="Height"
              dimension={distributions.Height}
              summary={data.height_summary}
              scope={scope}
              unit=" cm"
              emptyText="No height vital recorded yet."
              redact={redact}
              onOpenProfiles={onOpenProfiles}
            />
            {CORE_DIMENSIONS.map((label) => dimensionCard(label))}
          </VitalsGroup>

          <VitalsGroup
            id={SECTION_IDS.vitalsIdentityIntent}
            title="Identity & intent"
          >
            {IDENTITY_DIMENSIONS.map((label) => dimensionCard(label))}
          </VitalsGroup>

          <VitalsGroup id={SECTION_IDS.vitalsLifestyle} title="Lifestyle">
            {LIFESTYLE_DIMENSIONS.map((label) => dimensionCard(label))}
          </VitalsGroup>

          <VitalsGroup
            id={SECTION_IDS.vitalsBackgroundFun}
            title="Background & fun"
          >
            {BACKGROUND_FUN_DIMENSIONS.map((label) => dimensionCard(label))}
            <JobsCard
              jobs={data.jobs}
              scope={scope}
              redact={redact}
              onOpenProfiles={onOpenProfiles}
            />
            {extraLabels.map((label) => dimensionCard(label))}
          </VitalsGroup>

          <VitalsGroup id={SECTION_IDS.vitalsFunnel} title="Funnel by vital">
            <FunnelCard
              distributions={distributions}
              outcomeCounts={data.outcome_counts}
              redact={redact}
              onOpenProfiles={onOpenProfiles}
            />
          </VitalsGroup>

          <VitalsGroup
            id={SECTION_IDS.vitalsRunsComparisons}
            title="Runs & comparisons"
          >
            <DriftCard drift={data.drift} />
            <SenderCard
              sender={data.sender}
              redact={redact}
              onOpenProfiles={onOpenProfiles}
            />
          </VitalsGroup>

          <VitalsGroup
            id={SECTION_IDS.vitalsCoverageQuality}
            title="Coverage & data quality"
          >
            <CooccurrenceCard pairs={data.cooccurrence} />
            <CoverageCard coverage={data.coverage} />
            <QualityCard
              quality={data.quality}
              profileCount={Number(data.profile_count || 0)}
            />
          </VitalsGroup>
        </div>
      )}
    </section>
  )
}
