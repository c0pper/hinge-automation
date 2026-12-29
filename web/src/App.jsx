import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import LoginScreen from './Login.jsx'
import ProfileVitals from './Vitals.jsx'
import ProfileDetails from './ProfileDetails.jsx'
import { Chart, ChartDataTable } from './Chart.jsx'
import { buildRunScatter, sortEntries } from './charts/model.js'
import {
  compositionOption,
  donutOption,
  gaugeOption,
  lollipopOption,
  runScatterOption,
} from './charts/options.js'
import { readChartTokens } from './charts/tokens.js'
import {
  normalizeRoseSummary,
  roseEmptyMessage,
  roseKpiHint,
  roseStatusTone,
} from './rose.js'
import ProfilesPage from './Profiles.jsx'
import {
  apiFetch,
  describeSession,
  onUnauthorized,
} from './auth.js'
import {
  Icon,
  ProfileThumbnail,
  StatusPill,
  capitalize,
  formatDateTime,
  formatDuration,
  formatLabel,
  formatNumber,
  formatPercent,
  readErrorDetail,
  statusTone,
} from './ui.jsx'
import {
  RUN_DETAIL_NAV_ITEMS,
  SECTION_IDS,
  buildOverviewNavItems,
  buildVitalProfilesUrl,
  isNavId,
  navIds,
} from './navigation.js'

const POLL_INTERVAL_MS = 5000
const THEME_KEY = 'hinge-stats-theme'

function readInitialRunId() {
  const value = new URLSearchParams(window.location.search).get('run')
  const trimmed = value?.trim()
  return trimmed || null
}

function isProfilesPath() {
  try {
    const path = window.location.pathname.replace(/\/+$/, '')
    return path === '/profiles'
  } catch {
    return false
  }
}

function readRedactFromLocation() {
  try {
    const value = new URLSearchParams(window.location.search).get('redact')
    return value === '1' || value === 'true'
  } catch {
    return false
  }
}

function buildViewUrl(pathname, { runId = null, redact = false } = {}) {
  const params = new URLSearchParams()
  if (runId) params.set('run', runId)
  if (redact) params.set('redact', '1')
  const search = params.toString()
  return `${pathname}${search ? `?${search}` : ''}`
}

function navigateToUrl(url, { replace = false } = {}) {
  try {
    if (replace) window.history.replaceState(window.history.state, '', url)
    else window.history.pushState(window.history.state, '', url)
  } catch {
    // Ignore history restrictions.
  }
}

function readHashId() {
  try {
    const raw = window.location.hash.replace(/^#/, '')
    return raw ? decodeURIComponent(raw) : ''
  } catch {
    return ''
  }
}

function writeHashId(sectionId) {
  try {
    const url = new URL(window.location.href)
    if (sectionId) url.hash = sectionId
    else url.hash = ''
    window.history.replaceState(
      window.history.state,
      '',
      `${url.pathname}${url.search}${url.hash}`,
    )
  } catch {
    // Ignore history restrictions.
  }
}

function clearIncompatibleHash(validItems) {
  const hashId = readHashId()
  if (hashId && !isNavId(validItems, hashId)) writeHashId('')
}

function prefersReducedMotion() {
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches
  } catch {
    return false
  }
}

function SectionNavigation({
  items,
  activeId,
  open,
  onNavigate,
  onClose,
  closeButtonRef,
}) {
  const renderItem = (item, nested = false) => {
    const active = item.id === activeId
    return (
      <li key={item.id}>
        <a
          href={`#${item.id}`}
          className={`section-nav-link${nested ? ' is-nested' : ''}${
            active ? ' is-active' : ''
          }`}
          aria-current={active ? 'location' : undefined}
          onClick={(event) => onNavigate(event, item.id)}
        >
          {item.label}
        </a>
        {item.children?.length ? (
          <ul className="section-nav-sublist">
            {item.children.map((child) => renderItem(child, true))}
          </ul>
        ) : null}
      </li>
    )
  }

  return (
    <>
      <div
        className={`nav-backdrop${open ? ' is-open' : ''}`}
        aria-hidden="true"
        onClick={onClose}
      />
      <aside
        id="dashboard-sidebar"
        className={`section-nav${open ? ' is-open' : ''}`}
      >
        <div className="section-nav-head">
          <p className="section-nav-title">On this page</p>
          <button
            ref={closeButtonRef}
            type="button"
            className="m3-icon-btn nav-close"
            aria-label="Close navigation"
            title="Close navigation"
            onClick={onClose}
          >
            <Icon name="close" size={20} />
          </button>
        </div>
        <nav aria-label="Dashboard sections">
          <ul className="section-nav-list">{items.map((item) => renderItem(item))}</ul>
        </nav>
      </aside>
    </>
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

function BreakdownCard({
  title,
  icon,
  data,
  emptyText = 'No data yet.',
  variant = 'lollipop',
}) {
  const entries = sortEntries(data).map((entry) => ({
    label: formatLabel(entry.label),
    value: entry.value,
  }))
  const tokens = readChartTokens()
  const total = entries.reduce((sum, entry) => sum + entry.value, 0)
  const option = useMemo(() => {
    if (entries.length === 0) return null
    if (variant === 'donut') {
      return donutOption(entries, tokens, { centerLabel: total })
    }
    if (variant === 'composition') {
      return compositionOption(entries, tokens)
    }
    return lollipopOption(entries, tokens)
  }, [entries, tokens, total, variant])
  const height =
    variant === 'lollipop'
      ? Math.max(126, entries.length * 34 + 30)
      : variant === 'composition'
        ? 150
        : 220
  const columns = [
    { key: 'label', label: 'Category' },
    { key: 'count', label: 'Count' },
    { key: 'share', label: 'Share' },
  ]
  const rows = entries.map((entry) => ({
    label: entry.label,
    count: entry.value,
    share: total ? formatPercent(entry.value / total) : '—',
  }))
  return (
    <article className={`m3-card section-card chart-card breakdown-${variant}`}>
      <SectionHead icon={icon} title={title} />
      {entries.length === 0 ? (
        <p className="muted">{emptyText}</p>
      ) : (
        <>
          <Chart
            option={option}
            height={height}
            ariaLabel={`${title}: ${rows
              .map((row) => `${row.label} ${row.count}`)
              .join(', ')}`}
          />
          <ChartDataTable
            columns={columns}
            rows={rows}
            caption={`${title} exact values`}
          />
        </>
      )}
    </article>
  )
}

function RunComparisonCard({ runs }) {
  const points = buildRunScatter(runs)
  const tokens = readChartTokens()
  const option = useMemo(
    () => (points.length ? runScatterOption(points, tokens) : null),
    [points, tokens],
  )
  const rows = points.map((point) => ({
    runId: point.runId,
    profiles: point.profiles,
    minutes: `${(Math.round(point.durationMinutes * 10) / 10).toFixed(1)} min`,
    likes: point.likes,
    reason: point.stopReason,
  }))
  return (
    <section
      className="m3-card section-card chart-card run-comparison-card"
      id={SECTION_IDS.runComparison}
    >
      <SectionHead icon="insights" title="Run comparison" />
      {points.length === 0 ? (
        <p className="muted">
          No completed runs with duration and profile counts yet.
        </p>
      ) : (
        <>
          <p className="muted chart-note">
            Bubble size is likes sent. Hover a run for exact values.
          </p>
          <Chart
            option={option}
            height={300}
            ariaLabel={`Run comparison: ${rows
              .map(
                (row) =>
                  `${row.runId}, ${row.profiles} profiles, ${row.minutes}, ${row.likes} likes, ${row.reason}`,
              )
              .join('; ')}`}
          />
          <ChartDataTable
            columns={[
              { key: 'runId', label: 'Run' },
              { key: 'profiles', label: 'Profiles' },
              { key: 'minutes', label: 'Duration' },
              { key: 'likes', label: 'Likes' },
              { key: 'reason', label: 'Stop reason' },
            ]}
            rows={rows}
            caption="Run comparison exact values"
          />
        </>
      )}
    </section>
  )
}

function ExtractionCard({ extraction }) {
  const tokens = readChartTokens()
  const tiles = [
    ['Complete', extraction.complete],
    ['Incomplete', extraction.incomplete],
    ['Completion Rate', formatPercent(extraction.complete_rate)],
    ['Avg Scrolls', formatNumber(extraction.average_scrolls)],
  ]
  const hasRate =
    extraction.complete_rate != null &&
    Number.isFinite(Number(extraction.complete_rate))
  const option = useMemo(
    () =>
      hasRate
        ? gaugeOption(
            Number(extraction.complete_rate) * 100,
            tokens,
            { label: 'Extraction completion' },
          )
        : null,
    [hasRate, extraction.complete_rate, tokens],
  )
  const rows = [
    {
      label: 'Complete',
      value: extraction.complete,
    },
    {
      label: 'Incomplete',
      value: extraction.incomplete,
    },
    {
      label: 'Completion rate',
      value: formatPercent(extraction.complete_rate),
    },
    {
      label: 'Average scrolls',
      value: formatNumber(extraction.average_scrolls),
    },
  ]
  return (
    <section className="m3-card section-card chart-card" id={SECTION_IDS.extraction}>
      <SectionHead icon="layers" title="Extraction" />
      <div className="extraction-layout">
        <div className="extraction-gauge">
          {hasRate ? (
            <Chart
              option={option}
              height={172}
              ariaLabel={`Extraction completion ${formatPercent(extraction.complete_rate)}`}
            />
          ) : (
            <p className="muted">No extraction completion rate yet.</p>
          )}
        </div>
        <div className="extraction-tiles">
          {tiles.map(([label, value]) => (
            <div className="extraction-tile" key={label}>
              <p className="tile-label">{label}</p>
              <p className="font-display tile-value tabular-nums">{value}</p>
            </div>
          ))}
        </div>
      </div>
      <ChartDataTable
        columns={[
          { key: 'label', label: 'Metric' },
          { key: 'value', label: 'Value' },
        ]}
        rows={rows}
        caption="Extraction exact values"
      />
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
    <div className="comparison" id={SECTION_IDS.runSummary}>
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
  const compatibility = profile.compatibility
  const photoUrl = redact ? null : profile.photo_url

  return (
    <article className="m3-card profile-card">
      <header className="profile-header">
        <div className="profile-title-row">
          <ProfileThumbnail photoUrl={photoUrl} />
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
        {compatibility ? (
          <span
            className={`m3-status m3-status-${statusTone(compatibility.verdict)}`}
          >
            <span className="m3-status-dot" aria-hidden="true" />
            Compatibility: {formatLabel(compatibility.verdict || 'unknown')}
            {compatibility.source ? ` (${compatibility.source})` : ''}
          </span>
        ) : (
          <span className="m3-status m3-status-muted">
            <span className="m3-status-dot" aria-hidden="true" />
            Compatibility: not reached
          </span>
        )}
      </div>

      <ProfileDetails profile={profile} redact={redact} />
    </article>
  )
}

function RoseCard({ rose, redact }) {
  const selection = rose.selection
  const extraction = rose.extraction || { complete: false, scrolls: 0 }
  return (
    <article className="m3-card profile-card rose-card">
      <header className="profile-header">
        <div className="profile-title-row">
          <span className="sequence-pill">Rose</span>
          {rose.card_index != null && (
            <span className="meta-chip">Card #{rose.card_index + 1}</span>
          )}
          <h3 className="font-display profile-name">
            {rose.profile_name || 'Unnamed standout'}
          </h3>
        </div>
        <StatusPill value={rose.status} />
      </header>
      <div className="profile-meta">
        <span className="meta-chip">
          Extraction: {extraction.complete ? 'complete' : 'incomplete'} ·{' '}
          {extraction.scrolls} scrolls
        </span>
        {selection && (
          <span className="meta-chip">
            Candidates compared: {selection.candidate_count ?? 0}
          </span>
        )}
        {redact && (
          <span className="m3-status m3-status-muted">
            <span className="m3-status-dot" aria-hidden="true" />
            Rose prose hidden (redacted)
          </span>
        )}
      </div>
      <ProfileDetails profile={rose} redact={redact} />
    </article>
  )
}

function RunDetail({ run, redact, onBack, onCopy, deleteEnabled, onDelete }) {
  const roseSummary = normalizeRoseSummary(run)
  return (
    <div className="detail-stack">
      <div className="detail-topbar" id={SECTION_IDS.runHeader}>
        <button type="button" className="m3-btn m3-btn-tonal" onClick={onBack}>
          <Icon name="arrow_back" size={18} />
          Back to overview
        </button>
        {deleteEnabled && run.state === 'completed' && (
          <button
            type="button"
            className="m3-btn m3-btn-danger"
            onClick={() => onDelete(run)}
          >
            <Icon name="delete" size={18} />
            Delete run
          </button>
        )}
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
            <p className="meta-label">Run ID / log</p>
            <p className="font-mono meta-value">{run.log_file || run.run_id}</p>
          </div>
          <div>
            <p className="meta-label">Roses sent</p>
            <p className="meta-value tabular-nums">{roseSummary.rosesSent}</p>
          </div>
          <div>
            <p className="meta-label">Rose status</p>
            <p
              className={`meta-value rose-status rose-status-${roseStatusTone(roseSummary.roseStatus)}`}
            >
              {formatLabel(roseSummary.roseStatus)}
            </p>
          </div>
          {roseSummary.roseRemaining != null && (
            <div>
              <p className="meta-label">Rose remaining</p>
              <p className="meta-value tabular-nums">
                {roseSummary.roseRemaining}
              </p>
            </div>
          )}
          <div>
            <p className="meta-label">Rose candidates</p>
            <p className="meta-value tabular-nums">
              {roseSummary.scanned} scanned · {roseSummary.eligible} eligible
            </p>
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

      <section className="rose-section" id={SECTION_IDS.runRose}>
        <div className="profiles-head">
          <SectionHead icon="favorite" title="Standout rose" />
        </div>
        {run.rose ? (
          <RoseCard rose={run.rose} redact={redact} />
        ) : (
          <div className="m3-card section-card">
            <p className="muted">{roseEmptyMessage(run)}</p>
          </div>
        )}
      </section>

      <section className="profiles-section" id={SECTION_IDS.runProfiles}>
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

function DeleteRunDialog({ runId, pending, error, onCancel, onConfirm }) {
  const dialogRef = useRef(null)
  const cancelButtonRef = useRef(null)
  const previousFocusRef = useRef(null)

  useEffect(() => {
    previousFocusRef.current = document.activeElement
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const focusTimer = window.setTimeout(() => {
      cancelButtonRef.current?.focus()
    }, 30)
    return () => {
      window.clearTimeout(focusTimer)
      document.body.style.overflow = previousOverflow
      const previous = previousFocusRef.current
      if (
        previous &&
        typeof previous.focus === 'function' &&
        previous.isConnected
      ) {
        previous.focus()
      }
    }
  }, [])

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        if (!pending) onCancel()
        return
      }
      if (event.key !== 'Tab') return
      const dialog = dialogRef.current
      if (!dialog) return
      const focusable = Array.from(
        dialog.querySelectorAll(
          'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter(
        (element) =>
          element.offsetWidth > 0 ||
          element.offsetHeight > 0 ||
          element.getClientRects().length > 0,
      )
      if (focusable.length === 0) {
        event.preventDefault()
        dialog.focus()
        return
      }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      const active = document.activeElement
      if (event.shiftKey) {
        if (active === first || !dialog.contains(active)) {
          event.preventDefault()
          last.focus()
        }
      } else if (active === last || !dialog.contains(active)) {
        event.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [onCancel, pending])

  const handleBackdrop = () => {
    if (!pending) onCancel()
  }

  return (
    <div className="sheet-layer delete-dialog-layer">
      <div
        className="sheet-backdrop"
        aria-hidden="true"
        onClick={handleBackdrop}
      />
      <div
        ref={dialogRef}
        className="delete-dialog m3-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="delete-run-title"
        aria-describedby="delete-run-description"
        tabIndex={-1}
      >
        <div className="delete-dialog-head">
          <span className="m3-icon-badge delete-dialog-icon" aria-hidden="true">
            <Icon name="delete" size={20} />
          </span>
          <div>
            <p className="sheet-eyebrow">Permanent action</p>
            <h2
              id="delete-run-title"
              className="font-display delete-dialog-title"
            >
              Delete this run?
            </h2>
          </div>
        </div>
        <p id="delete-run-description" className="muted delete-dialog-copy">
          <span className="font-mono delete-dialog-run-id">{runId}</span> will
          be permanently removed with its stored audit records, recorded stop
          screenshot, and saved profile thumbnails. Shared model cache, debug
          traces, timer artifacts, and other runs are not touched. This cannot
          be undone.
        </p>
        {error && (
          <div className="error-banner" role="alert">
            <Icon name="alert_circle" size={18} />
            {error}
          </div>
        )}
        <div className="delete-dialog-actions">
          <button
            ref={cancelButtonRef}
            type="button"
            className="m3-btn m3-btn-tonal"
            onClick={onCancel}
            disabled={pending}
          >
            Cancel
          </button>
          <button
            type="button"
            className="m3-btn m3-btn-danger"
            onClick={onConfirm}
            disabled={pending}
          >
            <Icon name={pending ? 'refresh' : 'delete'} size={18} />
            {pending ? 'Deleting…' : 'Delete run'}
          </button>
        </div>
      </div>
    </div>
  )
}

function RunTable({ runs, onSelect, onCopy, deleteEnabled, onDelete }) {
  const countLabel =
    runs.length === 1 ? 'Showing 1 recent run' : `Showing ${runs.length} recent runs`
  return (
    <section className="m3-card runs-card" id={SECTION_IDS.runs}>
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
              <th className="num-col">Roses</th>
              <th>Duration</th>
              <th>Status</th>
              <th>Summary</th>
              {deleteEnabled && <th className="action-col">Actions</th>}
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
                <td className="tabular-nums num-col">
                  {normalizeRoseSummary(run).rosesSent}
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
                {deleteEnabled && (
                  <td className="action-col">
                    {run.state === 'completed' && (
                      <button
                        type="button"
                        className="m3-icon-btn delete-run-btn"
                        onClick={() => onDelete(run)}
                        aria-label={`Delete ${run.run_id}`}
                        title="Delete run"
                      >
                        <Icon name="delete" size={18} />
                      </button>
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function Overview({
  stats,
  onSelect,
  onCopy,
  onDelete,
  redact,
  onOpenVitalProfiles,
}) {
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
  const compatibilityVerdicts = breakdowns.compatibility_verdicts || {}
  const compatibilitySources = breakdowns.compatibility_sources || {}
  const compatibilityAllowed =
    Number(compatibilityVerdicts.compatible || 0) +
    Number(compatibilityVerdicts.unclear || 0)
  const compatibilityReached =
    compatibilityAllowed + Number(compatibilityVerdicts.incompatible || 0)
  const compatibilityAllowedRate =
    compatibilityReached > 0
      ? compatibilityAllowed / compatibilityReached
      : null
  const summaryMismatch = [
    'profiles_seen',
    'qualified',
    'skipped',
    'likes_sent',
  ].some((key) => totals[`summary_${key}`] !== totals[key])

  return (
    <>
      <section
        className="kpi-grid"
        id={SECTION_IDS.kpis}
        aria-label="Key Performance Indicators"
      >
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
          label="Roses Sent"
          icon="favorite"
          value={totals.roses_sent ?? 0}
          hint={roseKpiHint(totals)}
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
          label="Compatibility Allowed"
          icon="shield"
          value={formatPercent(compatibilityAllowedRate)}
          hint={
            compatibilityReached > 0
              ? `${compatibilityAllowed} of ${compatibilityReached} reached profiles`
              : 'No reached compatibility verdicts yet'
          }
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

      <section
        className="breakdown-grid"
        id={SECTION_IDS.breakdowns}
        aria-label="Metric Breakdowns"
      >
        <BreakdownCard
          title="Stop reasons"
          icon="stop_circle"
          data={breakdowns.stop_reasons}
          emptyText="No completed runs yet."
          variant="lollipop"
        />
        <BreakdownCard
          title="Profile outcomes"
          icon="fact_check"
          data={breakdowns.profile_statuses}
          emptyText="No profile records yet."
          variant="donut"
        />
        <BreakdownCard
          title="Rose outcomes"
          icon="favorite"
          data={breakdowns.rose_statuses}
          emptyText="No rose activity yet."
          variant="composition"
        />
        <BreakdownCard
          title="Qualification verdicts"
          icon="location_on"
          data={breakdowns.qualification_verdicts}
          emptyText="No qualification results yet."
          variant="donut"
        />
        <BreakdownCard
          title="Compatibility verdicts"
          icon="shield"
          data={compatibilityVerdicts}
          emptyText="No compatibility results yet."
          variant="donut"
        />
        <BreakdownCard
          title="Compatibility sources"
          icon="verified"
          data={compatibilitySources}
          emptyText="No compatibility sources yet."
          variant="composition"
        />
        <BreakdownCard
          title="Prompt kinds"
          icon="chat_bubble"
          data={breakdowns.prompt_kinds}
          emptyText="No prompt selections yet."
          variant="lollipop"
        />
      </section>

      <ExtractionCard extraction={extraction} />

      <RunComparisonCard runs={runs} />

      <ProfileVitals
        vitals={stats.vitals}
        redact={redact}
        onOpenProfiles={onOpenVitalProfiles}
      />

      <RunTable
        runs={runs}
        onSelect={onSelect}
        onCopy={onCopy}
        deleteEnabled={Boolean(stats.delete_enabled)}
        onDelete={onDelete}
      />
    </>
  )
}

function readInitialTheme() {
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
}

function applyThemeAttribute(theme) {
  try {
    document.documentElement.setAttribute('data-theme', theme)
  } catch {
    // Ignore document restrictions.
  }
}

export default function App() {
  const [theme, setTheme] = useState(() => {
    const initial = readInitialTheme()
    applyThemeAttribute(initial)
    return initial
  })
  const [auth, setAuth] = useState({ status: 'loading', missing: [] })

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    try {
      window.localStorage.setItem(THEME_KEY, theme)
    } catch {
      // Ignore storage restrictions.
    }
  }, [theme])

  useEffect(() => {
    let cancelled = false
    const unsubscribe = onUnauthorized(() => {
      if (!cancelled) setAuth({ status: 'login', missing: [] })
    })
    const loadSession = async () => {
      try {
        const response = await apiFetch('/api/session', {
          cache: 'no-store',
          credentials: 'same-origin',
        })
        if (!response.ok) throw new Error('Unable to check session')
        const data = await response.json()
        if (!cancelled) setAuth(describeSession(data))
      } catch {
        if (!cancelled) setAuth({ status: 'login', missing: [] })
      }
    }
    loadSession()
    return () => {
      cancelled = true
      unsubscribe()
    }
  }, [])

  const updateTheme = useCallback((next) => {
    setTheme((current) => {
      const value = typeof next === 'function' ? next(current) : next
      applyThemeAttribute(value)
      return value
    })
  }, [])

  const toggleTheme = useCallback(() => {
    updateTheme((current) => (current === 'dark' ? 'light' : 'dark'))
  }, [updateTheme])

  const handleSignedOut = useCallback(async () => {
    try {
      await fetch('/api/logout', {
        method: 'POST',
        credentials: 'same-origin',
      })
    } catch {
      // Return to the login screen even if the request failed.
    }
    setAuth({ status: 'login', missing: [] })
  }, [])

  if (auth.status === 'loading') {
    return (
      <div className="login-screen">
        <main className="m3-card login-card login-loading" role="status">
          <div className="brand-icon login-brand-icon" aria-hidden="true">
            <Icon name="insights" size={26} />
          </div>
          <h1 className="font-display login-title">Hinge Run Stats</h1>
          <p className="muted login-subtitle">Checking session…</p>
        </main>
      </div>
    )
  }

  if (auth.status === 'login' || auth.status === 'missing_config') {
    return (
      <LoginScreen
        mode={auth.status}
        missing={auth.missing}
        theme={theme}
        onToggleTheme={toggleTheme}
        onAuthenticated={() =>
          setAuth({ status: 'authenticated', missing: [] })
        }
      />
    )
  }

  return (
    <Dashboard
      theme={theme}
      onToggleTheme={updateTheme}
      onLogout={handleSignedOut}
    />
  )
}

function Dashboard({ theme, onToggleTheme, onLogout }) {
  const [stats, setStats] = useState(null)
  const [statsLoading, setStatsLoading] = useState(true)
  const [statsError, setStatsError] = useState(null)
  const [redact, setRedact] = useState(readRedactFromLocation)
  const [profilesPage, setProfilesPage] = useState(isProfilesPath)
  const [selectedRunId, setSelectedRunId] = useState(() =>
    isProfilesPath() ? null : readInitialRunId(),
  )
  const [detail, setDetail] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState(null)
  const [deleteRunId, setDeleteRunId] = useState(null)
  const [deletePending, setDeletePending] = useState(false)
  const [deleteError, setDeleteError] = useState(null)
  const [snackbar, setSnackbar] = useState('')
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [activeSectionId, setActiveSectionId] = useState(null)
  const firstStatsLoad = useRef(true)
  const snackbarTimer = useRef(null)
  const burgerRef = useRef(null)
  const closeButtonRef = useRef(null)
  const overviewNavItems = buildOverviewNavItems(stats?.vitals)
  const navItems = profilesPage
    ? []
    : selectedRunId
      ? detail
        ? RUN_DETAIL_NAV_ITEMS
        : []
      : stats?.totals?.runs > 0
        ? overviewNavItems
        : []
  const targetKey = navIds(navItems).join('|')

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
        const response = await apiFetch(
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
        const response = await apiFetch(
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

  useEffect(() => {
    if (!targetKey) {
      setActiveSectionId(null)
      return undefined
    }
    const ids = targetKey.split('|')
    const hashId = readHashId()
    const initial =
      hashId && ids.includes(hashId) ? hashId : ids[0]
    setActiveSectionId((current) =>
      current && ids.includes(current) ? current : initial,
    )
    let frame = null
    const updateActive = () => {
      frame = null
      if (!ids.length) return
      const line = Math.max(96, window.innerHeight * 0.25)
      let current = ids[0]
      for (const id of ids) {
        const element = document.getElementById(id)
        if (!element) continue
        if (element.getBoundingClientRect().top <= line) current = id
        else break
      }
      setActiveSectionId(current)
    }
    const requestUpdate = () => {
      if (frame != null) return
      frame = window.requestAnimationFrame(updateActive)
    }
    window.addEventListener('scroll', requestUpdate, { passive: true })
    window.addEventListener('resize', requestUpdate)
    updateActive()
    return () => {
      if (frame != null) window.cancelAnimationFrame(frame)
      window.removeEventListener('scroll', requestUpdate)
      window.removeEventListener('resize', requestUpdate)
    }
  }, [targetKey])

  useEffect(() => {
    if (!targetKey) return undefined
    const ids = targetKey.split('|')
    const hashId = readHashId()
    if (!hashId || !ids.includes(hashId)) return undefined
    const target = document.getElementById(hashId)
    if (!target) return undefined
    const frame = window.requestAnimationFrame(() => {
      target.scrollIntoView({ behavior: 'auto', block: 'start' })
    })
    return () => window.cancelAnimationFrame(frame)
  }, [targetKey])

  useEffect(() => {
    if (!targetKey) setDrawerOpen(false)
  }, [targetKey])

  useEffect(() => {
    if (!drawerOpen) return undefined
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const focusTimer = window.setTimeout(() => {
      const focusTarget =
        closeButtonRef.current || document.querySelector('.nav-close')
      focusTarget?.focus()
    }, 50)
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        setDrawerOpen(false)
        burgerRef.current?.focus()
      }
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      window.clearTimeout(focusTimer)
      document.body.style.overflow = previousOverflow
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [drawerOpen])

  useEffect(() => {
    let query
    try {
      query = window.matchMedia('(min-width: 1024px)')
    } catch {
      return undefined
    }
    const handleChange = (event) => {
      if (event.matches) setDrawerOpen(false)
    }
    if (query.addEventListener) query.addEventListener('change', handleChange)
    else if (query.addListener) query.addListener(handleChange)
    return () => {
      if (query.removeEventListener) {
        query.removeEventListener('change', handleChange)
      } else if (query.removeListener) {
        query.removeListener(handleChange)
      }
    }
  }, [])

  const closeDrawer = useCallback(() => {
    setDrawerOpen(false)
  }, [])

  const navigateToSection = useCallback(
    (event, sectionId) => {
      event.preventDefault()
      const target = document.getElementById(sectionId)
      if (!target) return
      const wasDrawerOpen = drawerOpen
      setDrawerOpen(false)
      setActiveSectionId(sectionId)
      writeHashId(sectionId)
      target.scrollIntoView({
        behavior: prefersReducedMotion() ? 'auto' : 'smooth',
        block: 'start',
      })
      if (wasDrawerOpen) {
        burgerRef.current?.focus({ preventScroll: true })
      }
    },
    [drawerOpen],
  )

  useEffect(() => {
    const handlePopState = () => {
      const onProfiles = isProfilesPath()
      setDrawerOpen(false)
      setProfilesPage(onProfiles)
      setSelectedRunId(onProfiles ? null : readInitialRunId())
      setRedact(readRedactFromLocation())
      setDetail(null)
      setDetailError(null)
      setDetailLoading(false)
      if (onProfiles) setActiveSectionId(null)
    }
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

  const handleSelectRun = useCallback(
    (runId) => {
      setDrawerOpen(false)
      setProfilesPage(false)
      setDetail(null)
      setDetailError(null)
      setSelectedRunId(runId)
      navigateToUrl(buildViewUrl('/', { runId, redact }))
      clearIncompatibleHash(RUN_DETAIL_NAV_ITEMS)
    },
    [redact],
  )

  const handleBack = useCallback(() => {
    setDrawerOpen(false)
    setProfilesPage(false)
    setSelectedRunId(null)
    setDetail(null)
    setDetailError(null)
    navigateToUrl(buildViewUrl('/', { redact }))
    clearIncompatibleHash(buildOverviewNavItems(stats?.vitals))
  }, [redact, stats])

  const handleDeleteRequest = useCallback((run) => {
    setDeleteError(null)
    setDeleteRunId(typeof run === 'string' ? run : run.run_id)
  }, [])

  const handleDeleteCancel = useCallback(() => {
    if (deletePending) return
    setDeleteRunId(null)
    setDeleteError(null)
  }, [deletePending])

  const handleDeleteConfirm = useCallback(async () => {
    if (!deleteRunId || deletePending) return
    const runId = deleteRunId
    setDeletePending(true)
    setDeleteError(null)
    try {
      const response = await apiFetch(
        `/api/runs/${encodeURIComponent(runId)}`,
        { method: 'DELETE' },
      )
      if (!response.ok) {
        const message = await readErrorDetail(response, 'Unable to delete run')
        throw new Error(message)
      }
      const wasOpen = selectedRunId === runId
      setDeleteRunId(null)
      if (wasOpen) handleBack()
      fetchStats()
      showSnackbar(`Deleted ${runId}`)
    } catch (error) {
      setDeleteError(
        error instanceof Error ? error.message : 'Unable to delete run',
      )
    } finally {
      setDeletePending(false)
    }
  }, [
    deletePending,
    deleteRunId,
    fetchStats,
    handleBack,
    selectedRunId,
    showSnackbar,
  ])

  const handleOpenOverview = useCallback(
    (event) => {
      event?.preventDefault?.()
      if (!profilesPage && !selectedRunId) return
      setDrawerOpen(false)
      setProfilesPage(false)
      setSelectedRunId(null)
      setDetail(null)
      setDetailError(null)
      navigateToUrl(buildViewUrl('/', { redact }))
    },
    [profilesPage, redact, selectedRunId],
  )

  const handleOpenProfiles = useCallback(
    (event) => {
      event?.preventDefault?.()
      setDrawerOpen(false)
      setProfilesPage(true)
      setSelectedRunId(null)
      setDetail(null)
      setDetailError(null)
      setActiveSectionId(null)
      navigateToUrl(buildViewUrl('/profiles', { redact }))
    },
    [redact],
  )

  const handleOpenVitalProfiles = useCallback(
    ({ vital, value, scope }) => {
      setDrawerOpen(false)
      setProfilesPage(true)
      setSelectedRunId(null)
      setDetail(null)
      setDetailError(null)
      setActiveSectionId(null)
      navigateToUrl(
        buildVitalProfilesUrl({ vital, value, scope, redact }),
      )
    },
    [redact],
  )

  const handleGoToRunFromProfiles = useCallback(
    (runId) => {
      setDrawerOpen(false)
      setProfilesPage(false)
      setSelectedRunId(runId)
      setDetail(null)
      setDetailError(null)
      navigateToUrl(buildViewUrl('/', { runId, redact }))
    },
    [redact],
  )

  const handleRedactToggle = () => {
    const next = !redact
    setRedact(next)
    if (selectedRunId) setDetail(null)
    try {
      const url = new URL(window.location.href)
      if (next) url.searchParams.set('redact', '1')
      else url.searchParams.delete('redact')
      window.history.replaceState(
        window.history.state,
        '',
        `${url.pathname}${url.search}${url.hash}`,
      )
    } catch {
      // Ignore history restrictions.
    }
    showSnackbar(
      next ? 'Redaction enabled · identifiers masked' : 'Redaction disabled',
    )
  }

  const handleThemeToggle = () => {
    const next = theme === 'dark' ? 'light' : 'dark'
    onToggleTheme(next)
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
      <div className={`app-layout${navItems.length > 0 ? ' has-nav' : ''}`}>
        {navItems.length > 0 && (
          <SectionNavigation
            items={navItems}
            activeId={activeSectionId}
            open={drawerOpen}
            onNavigate={navigateToSection}
            onClose={closeDrawer}
            closeButtonRef={closeButtonRef}
          />
        )}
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
              {navItems.length > 0 && (
                <button
                  ref={burgerRef}
                  type="button"
                  className="m3-icon-btn nav-burger"
                  aria-label={drawerOpen ? 'Close navigation' : 'Open navigation'}
                  aria-expanded={drawerOpen}
                  aria-controls="dashboard-sidebar"
                  title={drawerOpen ? 'Close navigation' : 'Open navigation'}
                  onClick={() => setDrawerOpen((open) => !open)}
                >
                  <Icon name={drawerOpen ? 'close' : 'menu'} size={22} />
                </button>
              )}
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
              <button
                type="button"
                className="m3-icon-btn"
                onClick={onLogout}
                aria-label="Sign out"
                title="Sign out"
              >
                <Icon name="logout" size={22} />
              </button>
            </div>
          </div>

          <nav className="view-switch" aria-label="Dashboard views">
            <a
              href={buildViewUrl('/', { redact })}
              className={`view-switch-link${!profilesPage ? ' is-active' : ''}`}
              aria-current={!profilesPage ? 'page' : undefined}
              onClick={handleOpenOverview}
            >
              Overview
            </a>
            <a
              href={buildViewUrl('/profiles', { redact })}
              className={`view-switch-link${profilesPage ? ' is-active' : ''}`}
              aria-current={profilesPage ? 'page' : undefined}
              onClick={handleOpenProfiles}
            >
              Profiles
            </a>
          </nav>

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
          {profilesPage ? (
            <ProfilesPage
              redact={redact}
              onGoToRun={handleGoToRunFromProfiles}
            />
          ) : (
            <>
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
                    deleteEnabled={Boolean(stats?.delete_enabled)}
                    onDelete={handleDeleteRequest}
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
                No stored runs were found in the artifacts database. New runs
                will appear here automatically.
              </p>
            </div>
          ) : stats ? (
            <Overview
              stats={stats}
              onSelect={handleSelectRun}
              onCopy={handleCopyRunId}
              onDelete={handleDeleteRequest}
              redact={redact}
              onOpenVitalProfiles={handleOpenVitalProfiles}
            />
          ) : null}
            </>
          )}
        </main>

        <footer className="app-footer">
          Hinge Run Stats · Material Design 3 Local Audit-Log Dashboard
        </footer>
        </div>
      </div>

      {deleteRunId && (
        <DeleteRunDialog
          runId={deleteRunId}
          pending={deletePending}
          error={deleteError}
          onCancel={handleDeleteCancel}
          onConfirm={handleDeleteConfirm}
        />
      )}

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
