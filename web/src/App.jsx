import { useCallback, useEffect, useRef, useState } from 'react'
import ProfileVitals from './Vitals.jsx'

const POLL_INTERVAL_MS = 5000
const THEME_KEY = 'hinge-stats-theme'

function Icon({ name, size = 20, className = '' }) {
  const common = {
    xmlns: 'http://www.w3.org/2000/svg',
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 2,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': true,
    className: `icon ${className}`.trim(),
  }

  switch (name) {
    case 'insights':
      return (
        <svg {...common}>
          <path d="M4 19V5" />
          <path d="M4 19h16" />
          <path d="M8 16v-5" />
          <path d="M12 16V8" />
          <path d="M16 16v-3" />
        </svg>
      )
    case 'visibility_off':
      return (
        <svg {...common}>
          <path d="M3 3l18 18" />
          <path d="M10.6 10.6a2 2 0 002.8 2.8" />
          <path d="M9.9 5.1A10.7 10.7 0 0112 5c5 0 9 4.5 9 7a12 12 0 01-2.2 3.5" />
          <path d="M6.2 6.2C3.8 7.8 3 10.6 3 12c0 2.5 4 7 9 7 1.4 0 2.7-.3 3.9-.9" />
        </svg>
      )
    case 'dark_mode':
      return (
        <svg {...common}>
          <path d="M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z" />
        </svg>
      )
    case 'light_mode':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
      )
    case 'shield':
      return (
        <svg {...common}>
          <path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z" />
        </svg>
      )
    case 'favorite':
      return (
        <svg {...common}>
          <path d="M20.8 5.6a5 5 0 00-7.1 0L12 7.3l-1.7-1.7a5 5 0 00-7.1 7.1L12 21l8.8-8.3a5 5 0 000-7.1z" />
        </svg>
      )
    case 'group':
      return (
        <svg {...common}>
          <path d="M16 21v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2" />
          <circle cx="9" cy="7" r="4" />
          <path d="M22 21v-2a4 4 0 00-3-3.87" />
          <path d="M16 3.13a4 4 0 010 7.75" />
        </svg>
      )
    case 'verified':
      return (
        <svg {...common}>
          <path d="M12 3l2.1 2 2.9-.3.6 2.8 2.6 1.3-1.2 2.7 1.2 2.7-2.6 1.3-.6 2.8-2.9-.3L12 21l-2.1-2-2.9.3-.6-2.8-2.6-1.3L5 12.5 3.8 9.8l2.6-1.3.6-2.8 2.9.3L12 3z" />
          <path d="M9 12l2 2 4-4" />
        </svg>
      )
    case 'play_circle':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <path d="M10 8l6 4-6 4V8z" />
        </svg>
      )
    case 'timer':
      return (
        <svg {...common}>
          <circle cx="12" cy="13" r="8" />
          <path d="M12 9v4l2.5 1.5" />
          <path d="M9 2h6" />
        </svg>
      )
    case 'data_check':
      return (
        <svg {...common}>
          <ellipse cx="12" cy="5" rx="7" ry="3" />
          <path d="M5 5v6c0 1.7 3.1 3 7 3s7-1.3 7-3V5" />
          <path d="M5 11v6c0 1.7 3.1 3 7 3" />
          <path d="M15 17l2 2 4-4" />
        </svg>
      )
    case 'warning':
      return (
        <svg {...common}>
          <path d="M10.3 3.9L1.8 18a2 2 0 001.7 3h17a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z" />
          <path d="M12 9v4" />
          <path d="M12 17h.01" />
        </svg>
      )
    case 'stop_circle':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <rect x="9" y="9" width="6" height="6" rx="1" />
        </svg>
      )
    case 'fact_check':
      return (
        <svg {...common}>
          <rect x="3" y="4" width="18" height="16" rx="2" />
          <path d="M7 9h5M7 13h3" />
          <path d="M14 15l2 2 4-4" />
        </svg>
      )
    case 'location_on':
      return (
        <svg {...common}>
          <path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1116 0z" />
          <circle cx="12" cy="10" r="3" />
        </svg>
      )
    case 'chat_bubble':
      return (
        <svg {...common}>
          <path d="M21 15a2 2 0 01-2 2H8l-5 4V5a2 2 0 012-2h14a2 2 0 012 2z" />
        </svg>
      )
    case 'layers':
      return (
        <svg {...common}>
          <path d="M12 2l9 5-9 5-9-5 9-5z" />
          <path d="M3 12l9 5 9-5" />
          <path d="M3 17l9 5 9-5" />
        </svg>
      )
    case 'history':
      return (
        <svg {...common}>
          <path d="M3 12a9 9 0 109-9 9 9 0 00-7.4 3.9" />
          <path d="M3 3v5h5" />
          <path d="M12 7v5l3 2" />
        </svg>
      )
    case 'content_copy':
      return (
        <svg {...common}>
          <rect x="9" y="9" width="11" height="11" rx="2" />
          <path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1" />
        </svg>
      )
    case 'check_circle':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <path d="M8 12l3 3 5-6" />
        </svg>
      )
    case 'arrow_back':
      return (
        <svg {...common}>
          <path d="M19 12H5" />
          <path d="M11 18l-6-6 6-6" />
        </svg>
      )
    case 'chevron_right':
      return (
        <svg {...common}>
          <path d="M9 18l6-6-6-6" />
        </svg>
      )
    case 'alert_circle':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 8v4" />
          <path d="M12 16h.01" />
        </svg>
      )
    case 'refresh':
      return (
        <svg {...common}>
          <path d="M20 11a8 8 0 10-2.3 6.3" />
          <path d="M20 4v7h-7" />
        </svg>
      )
    default:
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
        </svg>
      )
  }
}

function formatDuration(seconds) {
  if (seconds == null || Number.isNaN(Number(seconds))) return '—'
  const total = Math.max(0, Math.round(Number(seconds)))
  if (total < 60) return `${total}s`
  const minutes = Math.floor(total / 60)
  const rest = total % 60
  if (minutes < 60) return rest ? `${minutes}m ${rest}s` : `${minutes}m`
  const hours = Math.floor(minutes / 60)
  const remMinutes = minutes % 60
  return remMinutes ? `${hours}h ${remMinutes}m` : `${hours}h`
}

function formatDateTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const datePart = date.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  })
  const timePart = date.toLocaleTimeString('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  })
  return `${datePart}, ${timePart}`
}

function formatPercent(value) {
  if (value == null || Number.isNaN(Number(value))) return '—'
  return `${Math.round(Number(value) * 1000) / 10}%`
}

function formatNumber(value, digits = 1) {
  if (value == null || Number.isNaN(Number(value))) return '—'
  return Number(value).toFixed(digits)
}

function formatLabel(value) {
  if (value == null) return 'unknown'
  return String(value).replaceAll('_', ' ')
}

function capitalize(value) {
  const text = formatLabel(value)
  return text.charAt(0).toUpperCase() + text.slice(1)
}

function statusTone(value) {
  if (
    value === 'sent' ||
    value === 'in_campania' ||
    value === 'completed' ||
    value === 'ok'
  ) {
    return 'success'
  }
  if (value === 'skipped' || value === 'not_campania' || value === 'none') {
    return 'muted'
  }
  if (value === 'in_progress') return 'info'
  return 'warning'
}

async function readErrorDetail(response, fallback) {
  try {
    const body = await response.json()
    if (body && typeof body.detail === 'string') return body.detail
  } catch {
    // Ignore non-JSON error responses.
  }
  return `${fallback} (HTTP ${response.status})`
}

function StatusPill({ value }) {
  return (
    <span className={`m3-status m3-status-${statusTone(value)}`}>
      <span className="m3-status-dot" aria-hidden="true" />
      {capitalize(value)}
    </span>
  )
}

function SectionHead({ icon, title, badge }) {
  return (
    <div className="section-head">
      <span className="m3-icon-badge section-badge" aria-hidden="true">
        <Icon name={icon} size={18} />
      </span>
      <h3 className="font-display section-title">{title}</h3>
      {badge && <span className="section-badge-pill">{badge}</span>}
    </div>
  )
}

function KpiCard({ label, value, hint, icon }) {
  return (
    <article className="m3-card m3-card-interactive kpi-card">
      <div className="kpi-head">
        <h2 className="kpi-label">{label}</h2>
        <span className="m3-icon-badge" aria-hidden="true">
          <Icon name={icon} size={20} />
        </span>
      </div>
      <div>
        <p className="font-display kpi-value tabular-nums">{value}</p>
        <p className="kpi-hint tabular-nums">{hint}</p>
      </div>
    </article>
  )
}

function BreakdownCard({ title, icon, data, emptyText = 'No data yet.' }) {
  const entries = Object.entries(data || {}).sort((a, b) => {
    if (b[1] !== a[1]) return b[1] - a[1]
    return a[0].localeCompare(b[0])
  })
  const max = entries.reduce((highest, [, count]) => Math.max(highest, count), 0)
  return (
    <article className="m3-card section-card">
      <SectionHead icon={icon} title={title} />
      {entries.length === 0 ? (
        <p className="muted">{emptyText}</p>
      ) : (
        <div className="breakdown-list">
          {entries.map(([label, count]) => (
            <div className="breakdown-item" key={label}>
              <div className="breakdown-row">
                <span className="breakdown-name">{formatLabel(label)}</span>
                <span className="breakdown-count tabular-nums">{count}</span>
              </div>
              <div className="m3-progress-track">
                <div
                  className="m3-progress-bar"
                  style={{ width: `${max ? (count / max) * 100 : 0}%` }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </article>
  )
}

function ExtractionCard({ extraction }) {
  const tiles = [
    ['Complete', extraction.complete],
    ['Incomplete', extraction.incomplete],
    ['Completion Rate', formatPercent(extraction.complete_rate)],
    ['Avg Scrolls', formatNumber(extraction.average_scrolls)],
  ]
  return (
    <section className="m3-card section-card">
      <SectionHead icon="layers" title="Extraction" />
      <div className="extraction-tiles">
        {tiles.map(([label, value]) => (
          <div className="extraction-tile" key={label}>
            <p className="tile-label">{label}</p>
            <p className="font-display tile-value tabular-nums">{value}</p>
          </div>
        ))}
      </div>
    </section>
  )
}

function SummaryComparison({ run }) {
  const columns = [
    ['profiles_seen', 'Profiles'],
    ['qualified', 'Qualified'],
    ['skipped', 'Skipped'],
    ['likes_sent', 'Likes'],
  ]
  return (
    <div className="comparison">
      <SectionHead icon="fact_check" title="Run summary vs profile records" />
      {run.state === 'in_progress' ? (
        <p className="muted comparison-note">
          This run is still in progress; no final run summary has been written
          yet. Elapsed time and flushed profiles update automatically.
        </p>
      ) : (
        <>
          {run.summary_mismatch && (
            <aside className="m3-callout comparison-callout" role="status">
              <Icon name="warning" size={22} className="callout-icon" />
              <p>
                The final run summary differs from the profile records.
                Dashboard totals use profile records; both sources are shown
                here.
              </p>
            </aside>
          )}
          <div className="table-scroll">
            <table className="compact-table">
              <thead>
                <tr>
                  <th>Source</th>
                  {columns.map(([key, label]) => (
                    <th key={key}>{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>Profile records</td>
                  {columns.map(([key]) => (
                    <td key={key} className="tabular-nums">
                      {run.profile_counts[key]}
                    </td>
                  ))}
                </tr>
                <tr>
                  <td>Run summary</td>
                  {columns.map(([key]) => {
                    const value = run.summary ? run.summary[key] : null
                    const mismatch =
                      run.summary != null && value !== run.profile_counts[key]
                    return (
                      <td
                        key={key}
                        className={`tabular-nums ${mismatch ? 'mismatch' : ''}`}
                      >
                        {value == null ? '—' : value}
                      </td>
                    )
                  })}
                </tr>
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}

function ProfileCard({ profile, redact }) {
  const qualification = profile.qualification
  const selected = profile.selected_prompt
  const ranking = profile.ranking
  const openerText = profile.opener
    ? profile.opener
    : redact
      ? 'Hidden (redacted)'
      : 'No opener generated'

  return (
    <article className="m3-card profile-card">
      <header className="profile-header">
        <div className="profile-title-row">
          <span className="sequence-pill tabular-nums">#{profile.sequence}</span>
          <h3 className="font-display profile-name">
            {profile.profile_name || 'Unnamed profile'}
          </h3>
        </div>
        <StatusPill value={profile.status} />
      </header>

      <div className="profile-meta">
        <span className="meta-chip">
          Extraction: {profile.extraction.complete ? 'complete' : 'incomplete'} ·{' '}
          {profile.extraction.scrolls} scrolls
        </span>
        {qualification && (
          <span className={`m3-status m3-status-${statusTone(qualification.verdict)}`}>
            <span className="m3-status-dot" aria-hidden="true" />
            {formatLabel(qualification.verdict)} ({qualification.source})
          </span>
        )}
      </div>

      {profile.vitals.length > 0 && (
        <div className="chips">
          {profile.vitals.map((vital, index) => (
            <span className="chip" key={`${vital.label}-${index}`}>
              <strong>{vital.label}:</strong> {vital.value}
            </span>
          ))}
        </div>
      )}

      <div className="profile-sections">
        <section className="profile-section">
          <h4 className="section-subtitle">Qualification</h4>
          {qualification ? (
            <>
              <p>{qualification.reason || 'No reason recorded.'}</p>
              {(qualification.cues.length > 0 ||
                qualification.evidence.length > 0) && (
                <details className="m3-details">
                  <summary>
                    {qualification.cues.length} cues ·{' '}
                    {qualification.evidence.length} evidence
                  </summary>
                  {qualification.cues.length > 0 && (
                    <p>
                      <strong>Cues:</strong> {qualification.cues.join('; ')}
                    </p>
                  )}
                  {qualification.evidence.length > 0 && (
                    <p>
                      <strong>Evidence:</strong>{' '}
                      {qualification.evidence.join('; ')}
                    </p>
                  )}
                </details>
              )}
            </>
          ) : (
            <p className="muted">Qualification not reached.</p>
          )}
        </section>

        <section className="profile-section">
          <h4 className="section-subtitle">Selected prompt</h4>
          {selected ? (
            <>
              <p>
                <span className="kind-tag">{formatLabel(selected.kind)}</span>{' '}
                {selected.topic}
              </p>
              {selected.answer && (
                <p className="answer">{selected.answer}</p>
              )}
              {selected.options.length > 0 && (
                <ul className="options">
                  {selected.options.map((option) => (
                    <li key={option}>{option}</li>
                  ))}
                </ul>
              )}
              {selected.photo_description && (
                <p className="muted">{selected.photo_description}</p>
              )}
            </>
          ) : (
            <p className="muted">No prompt selected.</p>
          )}
          {ranking && (
            <details className="m3-details">
              <summary>Ranking ({ranking.order.length} candidates)</summary>
              {ranking.reason && (
                <p className="muted ranking-reason">{ranking.reason}</p>
              )}
              <ol className="ranking-list">
                {ranking.order.map((item, index) => {
                  const isSelected =
                    selected != null &&
                    selected.kind === item.kind &&
                    selected.topic === item.topic
                  const options = item.options || []
                  const answerText =
                    item.answer || options.join(' · ')
                  const description = item.photo_description || ''
                  const missingAnswer =
                    !answerText &&
                    !description &&
                    item.kind !== 'photo'
                  return (
                    <li
                      key={`${item.id}-${index}`}
                      className={`ranking-item${isSelected ? ' is-selected' : ''}`}
                    >
                      <div className="ranking-item-head">
                        <span className="kind-tag">{formatLabel(item.kind)}</span>
                        <span className="ranking-topic">{item.topic}</span>
                        {isSelected && (
                          <span className="ranking-selected-tag">selected</span>
                        )}
                      </div>
                      {answerText && (
                        <p className="ranking-answer">{answerText}</p>
                      )}
                      {description && (
                        <p className="ranking-answer ranking-description">
                          {description}
                        </p>
                      )}
                      {missingAnswer && (
                        <p className="ranking-answer ranking-missing">
                          Answer not recorded in this older log
                        </p>
                      )}
                    </li>
                  )
                })}
              </ol>
            </details>
          )}
        </section>
      </div>

      <div className="opener-box">
        <p className="opener-label">Opener</p>
        <p className="opener-text">{openerText}</p>
      </div>
    </article>
  )
}

function RunDetail({ run, redact, onBack, onCopy }) {
  return (
    <div className="detail-stack">
      <div className="detail-topbar">
        <button type="button" className="m3-btn m3-btn-tonal" onClick={onBack}>
          <Icon name="arrow_back" size={18} />
          Back to overview
        </button>
      </div>

      <header className="detail-header-row">
        <div>
          <div className="detail-run-id-row">
            <h2 className="font-mono detail-run-id">{run.run_id}</h2>
            <button
              type="button"
              className="copy-btn"
              onClick={() => onCopy(run.run_id)}
              aria-label={`Copy ${run.run_id}`}
              title="Copy Run ID"
            >
              <Icon name="content_copy" size={15} />
            </button>
          </div>
          <p className="muted detail-subtitle">
            Started {formatDateTime(run.start_time)} · Duration{' '}
            {formatDuration(run.duration_seconds)}
          </p>
        </div>
        <StatusPill value={run.state} />
      </header>

      <section className="m3-card section-card meta-card">
        <div className="meta-grid">
          <div>
            <p className="meta-label">State</p>
            <p className="meta-value">{capitalize(run.state)}</p>
          </div>
          <div>
            <p className="meta-label">Stop reason</p>
            <p className="meta-value">
              {run.stop_reason ? formatLabel(run.stop_reason) : '—'}
            </p>
          </div>
          <div>
            <p className="meta-label">Start</p>
            <p className="meta-value tabular-nums">
              {formatDateTime(run.start_time)}
            </p>
          </div>
          <div>
            <p className="meta-label">Stop</p>
            <p className="meta-value tabular-nums">
              {formatDateTime(run.stop_time)}
            </p>
          </div>
          <div>
            <p className="meta-label">Duration</p>
            <p className="meta-value tabular-nums">
              {formatDuration(run.duration_seconds)}
            </p>
          </div>
          <div>
            <p className="meta-label">Log file</p>
            <p className="font-mono meta-value">{run.log_file}</p>
          </div>
          {run.screenshot_path && (
            <div className="meta-item-wide">
              <p className="meta-label">Stop screenshot</p>
              <p className="font-mono meta-value">{run.screenshot_path}</p>
            </div>
          )}
        </div>
      </section>

      <section className="m3-card section-card">
        <SummaryComparison run={run} />
      </section>

      <section className="profiles-section">
        <div className="profiles-head">
          <SectionHead icon="group" title={`Profiles (${run.profiles.length})`} />
        </div>
        {run.profiles.length === 0 ? (
          <div className="m3-card section-card">
            <p className="muted">No profile records in this run yet.</p>
          </div>
        ) : (
          run.profiles.map((profile) => (
            <ProfileCard
              key={`${profile.sequence}-${profile.profile_name}`}
              profile={profile}
              redact={redact}
            />
          ))
        )}
      </section>
    </div>
  )
}

function RunTable({ runs, onSelect, onCopy }) {
  const countLabel =
    runs.length === 1 ? 'Showing 1 recent run' : `Showing ${runs.length} recent runs`
  return (
    <section className="m3-card runs-card">
      <div className="runs-head">
        <SectionHead icon="history" title="Runs" />
        <span className="runs-count-pill tabular-nums">{countLabel}</span>
      </div>
      <div className="table-scroll">
        <table className="runs-table">
          <thead>
            <tr>
              <th>Run</th>
              <th>Started</th>
              <th>Stop reason</th>
              <th className="num-col">Profiles</th>
              <th className="num-col">Likes</th>
              <th>Duration</th>
              <th>Status</th>
              <th>Summary</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => (
              <tr className="m3-table-row" key={run.run_id}>
                <td>
                  <div className="run-id-cell">
                    <button
                      type="button"
                      className="run-id-chip font-mono"
                      onClick={() => onSelect(run.run_id)}
                      title="Open run detail"
                    >
                      <span>{run.run_id}</span>
                      <Icon name="chevron_right" size={14} />
                    </button>
                    <button
                      type="button"
                      className="copy-btn"
                      onClick={() => onCopy(run.run_id)}
                      aria-label={`Copy ${run.run_id}`}
                      title="Copy Run ID"
                    >
                      <Icon name="content_copy" size={14} />
                    </button>
                  </div>
                </td>
                <td className="tabular-nums muted-cell">
                  {formatDateTime(run.start_time)}
                </td>
                <td>
                  {run.stop_reason ? formatLabel(run.stop_reason) : '—'}
                </td>
                <td className="tabular-nums num-col">
                  {run.profile_counts.profiles_seen}
                </td>
                <td className="tabular-nums num-col">
                  {run.profile_counts.likes_sent}
                </td>
                <td className="tabular-nums">
                  {formatDuration(run.duration_seconds)}
                </td>
                <td>
                  <StatusPill value={run.state} />
                </td>
                <td>
                  {run.state !== 'completed' ? (
                    '—'
                  ) : run.summary_mismatch ? (
                    <span
                      className="m3-status m3-status-warning"
                      title="Run summary counts differ from profile records"
                    >
                      <span className="m3-status-dot" aria-hidden="true" />
                      Mismatch
                    </span>
                  ) : (
                    <span className="m3-status m3-status-success">
                      <span className="m3-status-dot" aria-hidden="true" />
                      OK
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function Overview({ stats, onSelect, onCopy }) {
  const { totals, extraction, breakdowns, runs } = stats
  const timedRuns = runs.filter(
    (run) => run.state === 'completed' && run.duration_seconds != null,
  )
  const averageDuration = timedRuns.length
    ? timedRuns.reduce((sum, run) => sum + run.duration_seconds, 0) /
      timedRuns.length
    : null
  const qualificationRate =
    totals.profiles_seen > 0 ? totals.qualified / totals.profiles_seen : null
  const summaryMismatch = [
    'profiles_seen',
    'qualified',
    'skipped',
    'likes_sent',
  ].some((key) => totals[`summary_${key}`] !== totals[key])

  return (
    <>
      <section className="kpi-grid" aria-label="Key Performance Indicators">
        <KpiCard
          label="Likes Sent"
          icon="favorite"
          value={totals.likes_sent}
          hint={
            totals.summary_likes_sent !== totals.likes_sent
              ? `Run summaries: ${totals.summary_likes_sent}`
              : 'From profile records'
          }
        />
        <KpiCard
          label="Profiles Processed"
          icon="group"
          value={totals.profiles_seen}
          hint={`${totals.qualified} qualified · ${totals.skipped} skipped`}
        />
        <KpiCard
          label="Qualification Rate"
          icon="verified"
          value={formatPercent(qualificationRate)}
          hint="Campania-qualified among processed"
        />
        <KpiCard
          label="Runs"
          icon="play_circle"
          value={totals.runs}
          hint={`${totals.completed_runs} completed · ${totals.in_progress_runs} in progress`}
        />
        <KpiCard
          label="Avg Run Duration"
          icon="timer"
          value={formatDuration(averageDuration)}
          hint={
            timedRuns.length
              ? `${timedRuns.length} timed completed runs`
              : 'No completed run durations yet'
          }
        />
        <KpiCard
          label="Extraction Complete"
          icon="data_check"
          value={formatPercent(extraction.complete_rate)}
          hint={`Avg ${formatNumber(extraction.average_scrolls)} scrolls`}
        />
      </section>

      {summaryMismatch && (
        <aside className="m3-callout" role="status">
          <Icon name="warning" size={22} className="callout-icon" />
          <p>
            Summed run summaries differ from per-profile records. Totals above
            use profile records; both are preserved per run.
          </p>
        </aside>
      )}

      <section className="breakdown-grid" aria-label="Metric Breakdowns">
        <BreakdownCard
          title="Stop reasons"
          icon="stop_circle"
          data={breakdowns.stop_reasons}
          emptyText="No completed runs yet."
        />
        <BreakdownCard
          title="Profile outcomes"
          icon="fact_check"
          data={breakdowns.profile_statuses}
          emptyText="No profile records yet."
        />
        <BreakdownCard
          title="Qualification verdicts"
          icon="location_on"
          data={breakdowns.qualification_verdicts}
          emptyText="No qualification results yet."
        />
        <BreakdownCard
          title="Prompt kinds"
          icon="chat_bubble"
          data={breakdowns.prompt_kinds}
          emptyText="No prompt selections yet."
        />
      </section>

      <ExtractionCard extraction={extraction} />

      <ProfileVitals vitals={stats.vitals} />

      <RunTable runs={runs} onSelect={onSelect} onCopy={onCopy} />
    </>
  )
}

export default function App() {
  const [stats, setStats] = useState(null)
  const [statsLoading, setStatsLoading] = useState(true)
  const [statsError, setStatsError] = useState(null)
  const [theme, setTheme] = useState(() => {
    try {
      const saved = window.localStorage.getItem(THEME_KEY)
      if (saved === 'dark' || saved === 'light') return saved
    } catch {
      // Ignore storage restrictions.
    }
    try {
      if (window.matchMedia('(prefers-color-scheme: dark)').matches) {
        return 'dark'
      }
    } catch {
      // Ignore media query restrictions.
    }
    return 'light'
  })
  const [redact, setRedact] = useState(() => {
    const value = new URLSearchParams(window.location.search).get('redact')
    return value === '1' || value === 'true'
  })
  const [selectedRunId, setSelectedRunId] = useState(null)
  const [detail, setDetail] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState(null)
  const [snackbar, setSnackbar] = useState('')
  const firstStatsLoad = useRef(true)
  const snackbarTimer = useRef(null)

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    try {
      window.localStorage.setItem(THEME_KEY, theme)
    } catch {
      // Ignore storage restrictions.
    }
  }, [theme])

  const showSnackbar = useCallback((message) => {
    setSnackbar(message)
    if (snackbarTimer.current) window.clearTimeout(snackbarTimer.current)
    snackbarTimer.current = window.setTimeout(() => setSnackbar(''), 2400)
  }, [])

  useEffect(() => {
    return () => {
      if (snackbarTimer.current) window.clearTimeout(snackbarTimer.current)
    }
  }, [])

  const fetchStats = useCallback(
    async ({ initial = false } = {}) => {
      if (initial) setStatsLoading(true)
      try {
        const response = await fetch(
          `/api/stats${redact ? '?redact=true' : ''}`,
          { cache: 'no-store' },
        )
        if (!response.ok) {
          const message = await readErrorDetail(
            response,
            'Unable to load stats',
          )
          throw new Error(message)
        }
        const data = await response.json()
        setStats(data)
        setStatsError(null)
      } catch (error) {
        setStatsError(
          error instanceof Error ? error.message : 'Unable to load stats',
        )
      } finally {
        if (initial) setStatsLoading(false)
      }
    },
    [redact],
  )

  useEffect(() => {
    fetchStats({ initial: firstStatsLoad.current })
    firstStatsLoad.current = false
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') fetchStats()
    }, POLL_INTERVAL_MS)
    const handleVisible = () => {
      if (document.visibilityState === 'visible') fetchStats()
    }
    window.addEventListener('focus', handleVisible)
    document.addEventListener('visibilitychange', handleVisible)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('focus', handleVisible)
      document.removeEventListener('visibilitychange', handleVisible)
    }
  }, [fetchStats])

  useEffect(() => {
    if (!selectedRunId) {
      setDetail(null)
      setDetailError(null)
      setDetailLoading(false)
      return undefined
    }
    let cancelled = false
    const load = async (initial = false) => {
      if (initial) setDetailLoading(true)
      try {
        const response = await fetch(
          `/api/runs/${encodeURIComponent(selectedRunId)}${
            redact ? '?redact=true' : ''
          }`,
          { cache: 'no-store' },
        )
        if (!response.ok) {
          const message =
            response.status === 404
              ? 'Run not found. It may have been removed from the artifacts directory.'
              : await readErrorDetail(response, 'Unable to load run detail')
          throw new Error(message)
        }
        const data = await response.json()
        if (!cancelled) {
          setDetail(data)
          setDetailError(null)
        }
      } catch (error) {
        if (!cancelled) {
          setDetailError(
            error instanceof Error
              ? error.message
              : 'Unable to load run detail',
          )
        }
      } finally {
        if (!cancelled && initial) setDetailLoading(false)
      }
    }
    load(true)
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') load()
    }, POLL_INTERVAL_MS)
    const handleVisible = () => {
      if (document.visibilityState === 'visible') load()
    }
    window.addEventListener('focus', handleVisible)
    document.addEventListener('visibilitychange', handleVisible)
    return () => {
      cancelled = true
      window.clearInterval(timer)
      window.removeEventListener('focus', handleVisible)
      document.removeEventListener('visibilitychange', handleVisible)
    }
  }, [selectedRunId, redact])

  const handleSelectRun = useCallback((runId) => {
    setDetail(null)
    setDetailError(null)
    setSelectedRunId(runId)
  }, [])

  const handleBack = useCallback(() => {
    setSelectedRunId(null)
    setDetail(null)
    setDetailError(null)
  }, [])

  const handleRedactToggle = () => {
    const next = !redact
    setRedact(next)
    if (selectedRunId) setDetail(null)
    showSnackbar(
      next ? 'Redaction enabled · identifiers masked' : 'Redaction disabled',
    )
  }

  const handleThemeToggle = () => {
    const next = theme === 'dark' ? 'light' : 'dark'
    setTheme(next)
    showSnackbar(`Switched to ${next === 'dark' ? 'Dark' : 'Light'} Mode`)
  }

  const handleCopyRunId = useCallback(
    async (runId) => {
      let copied = false
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(runId)
          copied = true
        }
      } catch {
        copied = false
      }
      if (!copied) {
        try {
          const tempInput = document.createElement('textarea')
          tempInput.value = runId
          tempInput.setAttribute('readonly', '')
          tempInput.style.position = 'absolute'
          tempInput.style.left = '-9999px'
          document.body.appendChild(tempInput)
          tempInput.select()
          document.execCommand('copy')
          document.body.removeChild(tempInput)
          copied = true
        } catch {
          copied = false
        }
      }
      showSnackbar(copied ? `Copied ${runId}` : 'Unable to copy Run ID')
    },
    [showSnackbar],
  )

  return (
    <div className="app-shell">
      <div className="stack">
        <header className="m3-card header-card">
          <div className="header-top">
            <div className="brand-group">
              <div className="brand-icon" aria-hidden="true">
                <Icon name="insights" size={26} />
              </div>
              <div className="brand-copy">
                <div className="brand-title-row">
                  <h1 className="font-display brand-title">Hinge Run Stats</h1>
                  {redact && (
                    <span className="redacted-badge">
                      <Icon name="visibility_off" size={14} />
                      Redacted
                    </span>
                  )}
                </div>
                <p className="header-subtitle">
                  Local audit-log dashboard · refreshes every 5s while visible
                </p>
              </div>
            </div>

            <div className="header-controls">
              <div className="live-status-pill tabular-nums">
                <span className="live-dot" aria-hidden="true" />
                <span>
                  {stats?.generated_at
                    ? `Updated ${formatDateTime(stats.generated_at)}`
                    : 'Connecting…'}
                </span>
              </div>
              <button
                type="button"
                className="m3-icon-btn"
                onClick={handleThemeToggle}
                aria-label="Toggle Light and Dark Mode"
                title="Switch theme"
              >
                <Icon name={theme === 'dark' ? 'light_mode' : 'dark_mode'} size={22} />
              </button>
            </div>
          </div>

          <div className="header-divider-bar">
            <button
              type="button"
              role="switch"
              aria-checked={redact}
              className="redact-switch"
              onClick={handleRedactToggle}
            >
              <span className="m3-switch-track" aria-hidden="true">
                <span className="m3-switch-thumb" />
              </span>
              <span className="redact-switch-label">
                Redact names &amp; openers
              </span>
            </button>

            <span className="privacy-note">
              <Icon name="shield" size={16} />
              Local-only audit data · Privacy mode available
            </span>
          </div>
        </header>

        <main className="stack">
          {statsError && stats && (
            <div className="error-banner" role="alert">
              <Icon name="alert_circle" size={18} />
              Auto-refresh failed: {statsError}. Showing last loaded data.
            </div>
          )}

          {selectedRunId ? (
            <>
              {detailLoading && !detail && (
                <div className="m3-card state-card">
                  <h2 className="font-display state-title">Loading run…</h2>
                </div>
              )}
              {detailError && !detail && (
                <div className="m3-card state-card state-error">
                  <span className="state-icon">
                    <Icon name="alert_circle" size={28} />
                  </span>
                  <h2 className="font-display state-title">
                    Unable to load run
                  </h2>
                  <p className="muted">{detailError}</p>
                  <button
                    type="button"
                    className="m3-btn m3-btn-tonal"
                    onClick={handleBack}
                  >
                    <Icon name="arrow_back" size={18} />
                    Back to overview
                  </button>
                </div>
              )}
              {detail && (
                <>
                  {detailError && (
                    <div className="error-banner" role="alert">
                      <Icon name="alert_circle" size={18} />
                      Refresh failed: {detailError}
                    </div>
                  )}
                  <RunDetail
                    run={detail}
                    redact={redact}
                    onBack={handleBack}
                    onCopy={handleCopyRunId}
                  />
                </>
              )}
            </>
          ) : statsLoading && !stats ? (
            <div className="m3-card state-card">
              <span className="state-icon">
                <Icon name="insights" size={28} />
              </span>
              <h2 className="font-display state-title">Loading stats…</h2>
            </div>
          ) : statsError && !stats ? (
            <div className="m3-card state-card state-error">
              <span className="state-icon">
                <Icon name="alert_circle" size={28} />
              </span>
              <h2 className="font-display state-title">
                Frontend data unavailable
              </h2>
              <p>{statsError}</p>
              <p className="muted">
                Make sure the FastAPI server is running on this origin and that
                the React build exists in <code>web/dist</code>.
              </p>
              <button
                type="button"
                className="m3-btn m3-btn-primary"
                onClick={() => fetchStats({ initial: true })}
              >
                <Icon name="refresh" size={18} />
                Retry
              </button>
            </div>
          ) : stats && stats.totals.runs === 0 ? (
            <div className="m3-card state-card">
              <span className="state-icon">
                <Icon name="history" size={28} />
              </span>
              <h2 className="font-display state-title">No runs found yet</h2>
              <p className="muted">
                No <code>run-*.jsonl</code> logs were found in the artifacts
                directory. New runs will appear here automatically.
              </p>
            </div>
          ) : stats ? (
            <Overview
              stats={stats}
              onSelect={handleSelectRun}
              onCopy={handleCopyRunId}
            />
          ) : null}
        </main>

        <footer className="app-footer">
          Hinge Run Stats · Material Design 3 Local Audit-Log Dashboard
        </footer>
      </div>

      <div
        className={`snackbar ${snackbar ? 'show' : ''}`}
        role="status"
        aria-live="polite"
      >
        <Icon name="check_circle" size={18} />
        <span>{snackbar || 'Copied to clipboard'}</span>
      </div>
    </div>
  )
}
