import { useState } from 'react'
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

function BucketBars({
  buckets,
  scope,
  limit = MAX_CARD_BUCKETS,
  preserveOrder = false,
  vital = null,
  redact = false,
  onOpenProfiles = null,
}) {
  const activeBuckets = (buckets || [])
    .map((bucket) => ({
      ...bucket,
      active: Number(bucket[scope] ?? bucket.seen ?? 0),
    }))
    .filter((bucket) => bucket.active > 0)
  if (activeBuckets.length === 0) return null

  const ordered = preserveOrder
    ? activeBuckets
    : [...activeBuckets].sort((a, b) => {
        if (b.active !== a.active) return b.active - a.active
        return String(a.value).localeCompare(String(b.value))
      })
  const shown = ordered.slice(0, limit)
  const maxActive = Math.max(...ordered.map((bucket) => bucket.active), 1)

  return (
    <div className="vitals-bucket-list">
      {shown.map((bucket, index) => {
        const seen = Number(bucket.seen ?? bucket.active)
        const qualified = Number(bucket.qualified ?? 0)
        const sent = Number(bucket.sent ?? 0)
        const isLowBucket = bucket.active < LOW_BUCKET_THRESHOLD
        const canLink = Boolean(
          vital && onOpenProfiles && bucket.value != null && String(bucket.value) !== '',
        )
        const Wrapper = canLink ? 'a' : 'div'
        const wrapperProps = canLink
          ? {
              className: 'vitals-bucket vitals-bucket-link',
              href: buildVitalProfilesUrl({
                vital,
                value: bucket.value,
                scope,
                redact,
              }),
              title: `View profiles where ${vital} is ${displayValue(bucket.value)}`,
              onClick: (event) =>
                handleVitalLinkClick(event, {
                  vital,
                  value: bucket.value,
                  scope,
                  onOpenProfiles,
                }),
            }
          : { className: 'vitals-bucket' }
        return (
          <Wrapper key={`${bucket.value}-${index}`} {...wrapperProps}>
            <div className="vitals-bucket-row">
              <span className="vitals-bucket-name">
                {displayValue(bucket.value)}
              </span>
              <span className="vitals-bucket-figures tabular-nums">
                <strong>{bucket.active}</strong>
                {isLowBucket && (
                  <span
                    className="low-n-pill"
                    title="Low sample: fewer than 3 profiles in this bucket"
                  >
                    low N
                  </span>
                )}
              </span>
            </div>
            <div className="m3-progress-track vitals-track">
              <div
                className="m3-progress-bar"
                style={{ width: `${(bucket.active / maxActive) * 100}%` }}
              />
            </div>
            <div className="vitals-bucket-sub tabular-nums">
              <span>Seen {seen}</span>
              <span>Qual {formatPercent(rate(qualified, seen))}</span>
              <span>Sent {formatPercent(rate(sent, seen))}</span>
            </div>
          </Wrapper>
        )
      })}
      {ordered.length > shown.length && (
        <p className="muted vitals-more">
          +{ordered.length - shown.length} more in API
        </p>
      )}
    </div>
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
  const buckets = dimension.buckets || []
  const meta = dimension.total
    ? `${dimension.total} with vital${
        dimension.kind === 'multi' ? ' · multi-select' : ''
      }`
    : dimension.kind === 'multi'
      ? 'multi-select'
      : undefined
  const hasActive = buckets.some((bucket) => Number(bucket[scope] ?? 0) > 0)
  if (!hasActive) {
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
  return (
    <article className="m3-card section-card vitals-card">
      <CardHeader title={title} meta={meta} />
      <BucketBars
        buckets={buckets}
        scope={scope}
        limit={limit}
        preserveOrder={dimension.kind === 'numeric'}
        vital={title}
        redact={redact}
        onOpenProfiles={onOpenProfiles}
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
  const buckets = dimension.buckets
  const hasActive = buckets.some((bucket) => Number(bucket[scope] ?? 0) > 0)
  if (!hasActive) {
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
      <BucketBars
        buckets={buckets}
        scope={scope}
        limit={MAX_CARD_BUCKETS}
        preserveOrder
        vital={title}
        redact={redact}
        onOpenProfiles={onOpenProfiles}
      />
    </article>
  )
}

function FunnelCard({ distributions, redact = false, onOpenProfiles = null }) {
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
  const buckets = [...(dimension.buckets || [])].sort((a, b) => {
    if (dimension.kind === 'numeric') return 0
    return b.seen - a.seen || String(a.value).localeCompare(String(b.value))
  })

  return (
    <article className="m3-card section-card vitals-card vitals-card-wide">
      <div className="vitals-card-head vitals-card-head-wrap">
        <div>
          <h3 className="font-display vitals-card-title">Funnel by vital</h3>
          <p className="muted vitals-card-note">
            Qualified = in-Campania verdict · Sent = like sent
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
      {buckets.length === 0 ? (
        <p className="muted">No buckets for this vital yet.</p>
      ) : (
        <div className="vitals-funnel-list">
          {buckets.map((bucket, index) => {
            const seen = Number(bucket.seen ?? 0)
            const qualified = Number(bucket.qualified ?? 0)
            const sent = Number(bucket.sent ?? 0)
            const qualRate = rate(qualified, seen) ?? 0
            const sentRate = rate(sent, seen) ?? 0
            const canLink = Boolean(
              selectedLabel &&
                onOpenProfiles &&
                bucket.value != null &&
                String(bucket.value) !== '',
            )
            const Wrapper = canLink ? 'a' : 'div'
            const wrapperProps = canLink
              ? {
                  className: 'vitals-funnel-row vitals-funnel-row-link',
                  href: buildVitalProfilesUrl({
                    vital: selectedLabel,
                    value: bucket.value,
                    scope: 'seen',
                    redact,
                  }),
                  title: `View profiles where ${selectedLabel} is ${displayValue(bucket.value)}`,
                  onClick: (event) =>
                    handleVitalLinkClick(event, {
                      vital: selectedLabel,
                      value: bucket.value,
                      scope: 'seen',
                      onOpenProfiles,
                    }),
                }
              : { className: 'vitals-funnel-row' }
            return (
              <Wrapper
                key={`${bucket.value}-${index}`}
                {...wrapperProps}
              >
                <div className="vitals-funnel-top">
                  <span className="breakdown-name">
                    {displayValue(bucket.value)}
                  </span>
                  <span className="vitals-funnel-counts tabular-nums">
                    {seen} seen
                    {seen > 0 && seen < LOW_BUCKET_THRESHOLD && (
                      <span
                        className="low-n-pill"
                        title="Low sample: fewer than 3 profiles"
                      >
                        low N
                      </span>
                    )}
                  </span>
                </div>
                <div className="vitals-funnel-rates tabular-nums">
                  <span>
                    Qualified <strong>{qualified}</strong> (
                    {formatPercent(qualRate)})
                  </span>
                  <span>
                    Sent <strong>{sent}</strong> ({formatPercent(sentRate)})
                  </span>
                </div>
                <div className="vitals-rate-bars" aria-hidden="true">
                  <div className="m3-progress-track vitals-rate-track">
                    <div
                      className="m3-progress-bar vitals-bar-qualified"
                      style={{ width: `${qualRate * 100}%` }}
                    />
                  </div>
                  <div className="m3-progress-track vitals-rate-track">
                    <div
                      className="m3-progress-bar vitals-bar-sent"
                      style={{ width: `${sentRate * 100}%` }}
                    />
                  </div>
                </div>
              </Wrapper>
            )
          })}
        </div>
      )}
    </article>
  )
}

function CooccurrenceCard({ pairs }) {
  const activePairs = (pairs || []).filter(
    (pair) => pair.cells && pair.cells.length > 0,
  )
  if (activePairs.length === 0) {
    return (
      <EmptyCard
        title="Co-occurrence"
        text="No profile has both sides of a vital pair recorded yet."
      />
    )
  }
  return (
    <article className="m3-card section-card vitals-card vitals-card-wide">
      <CardHeader title="Co-occurrence" meta={`${activePairs.length} pairs`} />
      {activePairs.map((pair) => {
        const cells = pair.cells || []
        const firstTotals = new Map()
        const secondTotals = new Map()
        for (const cell of cells) {
          firstTotals.set(
            cell.first,
            (firstTotals.get(cell.first) || 0) + cell.count,
          )
          secondTotals.set(
            cell.second,
            (secondTotals.get(cell.second) || 0) + cell.count,
          )
        }
        const firstValues = [...firstTotals.keys()].sort(
          (a, b) =>
            firstTotals.get(b) - firstTotals.get(a) ||
            String(a).localeCompare(String(b)),
        )
        const secondValues = [...secondTotals.keys()].sort(
          (a, b) =>
            secondTotals.get(b) - secondTotals.get(a) ||
            String(a).localeCompare(String(b)),
        )
        const cellMap = new Map(
          cells.map((cell) => [`${cell.first}\u0000${cell.second}`, cell]),
        )
        return (
          <div
            className="vitals-matrix-block"
            key={`${pair.first_vital}-${pair.second_vital}`}
          >
            <h4 className="section-subtitle">
              {pair.first_vital} × {pair.second_vital}
            </h4>
            <div className="table-scroll">
              <table className="vitals-matrix">
                <thead>
                  <tr>
                    <th scope="col">{pair.first_vital}</th>
                    {secondValues.map((value) => (
                      <th scope="col" key={value}>
                        {displayValue(value)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {firstValues.map((first) => (
                    <tr key={first}>
                      <th scope="row">{displayValue(first)}</th>
                      {secondValues.map((second) => {
                        const cell = cellMap.get(`${first}\u0000${second}`)
                        return (
                          <td
                            key={second}
                            className={
                              cell ? 'tabular-nums' : 'tabular-nums muted'
                            }
                            title={
                              cell
                                ? `Seen ${cell.count} · Qualified ${cell.qualified} · Sent ${cell.sent}`
                                : undefined
                            }
                          >
                            {cell ? cell.count : '·'}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )
      })}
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
  return (
    <article className="m3-card section-card vitals-card vitals-card-wide">
      <CardHeader title="Per-run drift" meta={`${entries.length} runs`} />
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
  return (
    <article className="m3-card section-card vitals-card vitals-card-wide">
      <CardHeader title="Sender comparisons" meta="Configured sender" />
      <div className="vitals-sender-grid">
        <section className="vitals-subsection">
          <h4 className="section-subtitle">
            Age gap vs sender age {ageGap?.sender_age ?? '—'}
          </h4>
          {ageGap?.buckets?.length ? (
            <BucketBars
              buckets={ageGap.buckets}
              scope="seen"
              limit={6}
              preserveOrder
            />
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
          {shared?.matches?.length ? (
            <BucketBars
              buckets={shared.matches}
              scope="seen"
              limit={6}
              vital="Languages Spoken"
              redact={redact}
              onOpenProfiles={onOpenProfiles}
            />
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
          {intent?.matched_options?.length ? (
            <BucketBars
              buckets={intent.matched_options}
              scope="seen"
              limit={6}
              vital="Dating intentions"
              redact={redact}
              onOpenProfiles={onOpenProfiles}
            />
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
  return (
    <article className="m3-card section-card vitals-card vitals-card-wide">
      <CardHeader
        title="Top jobs"
        meta={`${values.length} values · ${keywords.length} keywords`}
      />
      <div className="vitals-two-col">
        <section className="vitals-subsection">
          <h4 className="section-subtitle">Values</h4>
          {values.length ? (
            <BucketBars
              buckets={values}
              scope={scope}
              limit={MAX_JOB_VALUES}
              vital="Job"
              redact={redact}
              onOpenProfiles={onOpenProfiles}
            />
          ) : (
            <p className="muted">No job values recorded yet.</p>
          )}
        </section>
        <section className="vitals-subsection">
          <h4 className="section-subtitle">Keywords</h4>
          {keywords.length ? (
            <BucketBars
              buckets={keywords}
              scope={scope}
              limit={MAX_JOB_KEYWORDS}
            />
          ) : (
            <p className="muted">No job keywords recorded yet.</p>
          )}
        </section>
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
  return (
    <article className="m3-card section-card vitals-card">
      <CardHeader
        title="Vital coverage"
        meta={`${entries.length} canonical dimensions`}
      />
      <div className="vitals-coverage-list">
        {entries.map((entry) => (
          <div className="vitals-coverage-row" key={entry.label}>
            <div className="vitals-bucket-row">
              <span className="vitals-bucket-name">{entry.label}</span>
              <span className="vitals-bucket-figures tabular-nums">
                {entry.count}/{entry.total} · {formatPercent(entry.rate)}
              </span>
            </div>
            <div className="m3-progress-track vitals-track">
              <div
                className="m3-progress-bar vitals-bar-coverage"
                style={{ width: `${(entry.rate || 0) * 100}%` }}
              />
            </div>
          </div>
        ))}
      </div>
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
  const maxCompleteness = Math.max(
    ...completeness.map((entry) => entry.profiles),
    1,
  )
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
        {completeness.length === 0 ? (
          <p className="muted">No profile records yet.</p>
        ) : (
          <div className="vitals-completeness-list">
            {completeness.map((entry) => (
              <div
                className="vitals-completeness-row"
                key={entry.vitals_count}
              >
                <span className="vitals-bucket-figures tabular-nums">
                  {entry.vitals_count} vitals · {entry.profiles} profile
                  {entry.profiles === 1 ? '' : 's'}
                </span>
                <div className="m3-progress-track vitals-track">
                  <div
                    className="m3-progress-bar vitals-bar-coverage"
                    style={{
                      width: `${(entry.profiles / maxCompleteness) * 100}%`,
                    }}
                  />
                </div>
              </div>
            ))}
          </div>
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
