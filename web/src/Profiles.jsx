import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { apiFetch } from './auth.js'
import ProfileDetails from './ProfileDetails.jsx'
import { buildFilterPlan, partitionProfilePills } from './profileFilters.js'
import {
  FilterMatchMarker,
  Icon,
  ProfileThumbnail,
  StatusPill,
  formatDateTime,
  formatLabel,
  readErrorDetail,
  statusTone,
} from './ui.jsx'

const POLL_INTERVAL_MS = 5000
const PAGE_SIZE = 50

const PROFILE_SORTS = new Set([
  'recent',
  'run',
  'name',
  'status',
  'extraction',
  'vitals_count',
  'vital',
])

const VITAL_OPTIONS = [
  { value: 'Age', label: 'Age' },
  { value: 'Height', label: 'Height' },
  { value: 'Drinking', label: 'Drinking' },
  { value: 'Smoking', label: 'Smoking' },
  { value: 'Drugs', label: 'Drugs' },
  { value: 'Marijuana', label: 'Marijuana' },
  { value: 'Vices', label: 'Vices' },
  { value: 'Education', label: 'Education' },
  { value: 'Children', label: 'Children' },
  { value: 'Family plans', label: 'Family plans' },
  { value: 'Languages Spoken', label: 'Languages Spoken' },
  { value: 'Zodiac Sign', label: 'Zodiac Sign' },
  { value: 'Gender', label: 'Gender' },
  { value: 'Relationship type', label: 'Relationship type' },
  { value: 'Dating intentions', label: 'Dating intentions' },
  { value: 'Looking for', label: 'Looking for' },
  { value: 'Sexuality', label: 'Sexuality' },
  { value: 'Religion', label: 'Religion' },
  { value: 'Ethnicity', label: 'Ethnicity' },
  { value: 'Politics', label: 'Politics' },
  { value: 'Job', label: 'Job' },
  { value: 'School', label: 'School' },
  { value: 'Location', label: 'Location' },
  { value: 'Hometown', label: 'Hometown' },
  { value: 'Pets', label: 'Pets' },
]

const DEFAULT_DIRECTION = {
  recent: 'desc',
  run: 'desc',
  name: 'asc',
  status: 'asc',
  extraction: 'asc',
  vitals_count: 'desc',
  vital: 'asc',
}

const FILTER_KEYS = [
  'run_id',
  'status',
  'verdict',
  'compatibility_verdict',
  'compatibility_source',
  'gender',
  'min_age',
  'max_age',
  'extraction',
  'vital_filter',
  'vital_value',
]

const MANAGED_PREFIXES = [
  'q',
  'sort',
  'vital',
  'dir',
  ...FILTER_KEYS,
]

function defaultDirection(sort) {
  return DEFAULT_DIRECTION[sort] || 'asc'
}

function validVital(value) {
  const match = VITAL_OPTIONS.find(
    (item) => item.value.toLowerCase() === String(value || '').toLowerCase(),
  )
  return match ? match.value : ''
}

function readControlsFromLocation() {
  let params
  try {
    params = new URLSearchParams(window.location.search)
  } catch {
    params = new URLSearchParams()
  }
  const rawSort = params.get('sort') || 'recent'
  let sort = PROFILE_SORTS.has(rawSort) ? rawSort : 'recent'
  let vital = ''
  if (sort === 'vital') {
    vital = validVital(params.get('vital'))
    if (!vital) sort = 'recent'
  }
  const rawDir = params.get('dir')
  const dir =
    rawDir === 'asc' || rawDir === 'desc'
      ? rawDir
      : defaultDirection(sort)
  let minAge = params.get('min_age') || ''
  let maxAge = params.get('max_age') || ''
  if (!/^\d+$/.test(minAge)) minAge = ''
  if (!/^\d+$/.test(maxAge)) maxAge = ''
  if (minAge && maxAge && Number(minAge) > Number(maxAge)) {
    minAge = ''
    maxAge = ''
  }
  const extraction = params.get('extraction')
  const vitalFilter = validVital(params.get('vital_filter'))
  const vitalValue = vitalFilter
    ? (params.get('vital_value') || '').trim()
    : ''
  return {
    q: params.get('q') || '',
    sort,
    vital,
    dir,
    run_id: params.get('run_id') || '',
    status: params.get('status') || '',
    verdict: params.get('verdict') || '',
    compatibility_verdict: params.get('compatibility_verdict') || '',
    compatibility_source: params.get('compatibility_source') || '',
    gender: params.get('gender') || '',
    min_age: minAge,
    max_age: maxAge,
    extraction:
      extraction === 'complete' || extraction === 'incomplete'
        ? extraction
        : '',
    vital_filter: vitalValue ? vitalFilter : '',
    vital_value: vitalValue,
  }
}

function writeControlsToLocation(controls) {
  try {
    const url = new URL(window.location.href)
    for (const key of MANAGED_PREFIXES) url.searchParams.delete(key)
    if (controls.q.trim()) url.searchParams.set('q', controls.q.trim())
    if (controls.sort !== 'recent') {
      url.searchParams.set('sort', controls.sort)
      if (controls.sort === 'vital' && controls.vital) {
        url.searchParams.set('vital', controls.vital)
      }
    }
    if (controls.dir !== defaultDirection(controls.sort)) {
      url.searchParams.set('dir', controls.dir)
    }
    for (const key of FILTER_KEYS) {
      const value = controls[key]
      if (value !== '' && value != null) {
        url.searchParams.set(key, String(value))
      }
    }
    window.history.replaceState(
      window.history.state,
      '',
      `${url.pathname}${url.search}${url.hash}`,
    )
  } catch {
    // Ignore history restrictions.
  }
}

function buildProfilesParams(
  controls,
  { cursor = null, limit = PAGE_SIZE, redact = false } = {},
) {
  const params = new URLSearchParams()
  if (controls.q.trim()) params.set('q', controls.q.trim())
  params.set('sort', controls.sort)
  if (controls.sort === 'vital') params.set('vital', controls.vital)
  params.set('dir', controls.dir)
  for (const key of FILTER_KEYS) {
    const value = controls[key]
    if (value !== '' && value != null) params.set(key, String(value))
  }
  params.set('limit', String(limit))
  if (cursor) params.set('cursor', cursor)
  if (redact) params.set('redact', 'true')
  return params
}

async function fetchProfilesPage(
  controls,
  { cursor = null, limit = PAGE_SIZE, redact = false, signal } = {},
) {
  const params = buildProfilesParams(controls, { cursor, limit, redact })
  let response
  try {
    response = await apiFetch(`/api/profiles?${params.toString()}`, {
      cache: 'no-store',
      signal,
    })
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    throw new Error('Unable to load profiles')
  }
  if (!response.ok) {
    const message = await readErrorDetail(response, 'Unable to load profiles')
    throw new Error(message)
  }
  return response.json()
}

async function fetchProfileDetail(runId, sequence, redact, signal) {
  const params = new URLSearchParams()
  if (redact) params.set('redact', 'true')
  const suffix = params.toString() ? `?${params.toString()}` : ''
  let response
  try {
    response = await apiFetch(
      `/api/profiles/${encodeURIComponent(runId)}/${encodeURIComponent(sequence)}${suffix}`,
      { cache: 'no-store', signal },
    )
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    throw new Error('Unable to load profile details')
  }
  if (!response.ok) {
    const message =
      response.status === 404
        ? 'Profile not found. It may have been removed from the artifacts directory.'
        : await readErrorDetail(response, 'Unable to load profile details')
    throw new Error(message)
  }
  return response.json()
}

function profileKey(profile) {
  return `${profile.run_id}:${profile.sequence}`
}

function errorMessage(error, fallback) {
  return error instanceof Error && error.message ? error.message : fallback
}

function ProfilePill({ pill }) {
  const matched = Boolean(pill.matched)
  const className = (base) =>
    `${base}${matched ? ' filter-match-pill' : ''}`

  if (pill.kind === 'status') {
    return <StatusPill value={pill.value} matched={matched} />
  }
  if (pill.kind === 'verdict') {
    return (
      <span className={className(`m3-status m3-status-${statusTone(pill.value)}`)}>
        <span className="m3-status-dot" aria-hidden="true" />
        {formatLabel(pill.value)}
        {matched && <FilterMatchMarker />}
      </span>
    )
  }
  if (pill.kind === 'compatibility_verdict') {
    return (
      <span className={className(`m3-status m3-status-${statusTone(pill.value)}`)}>
        <span className="m3-status-dot" aria-hidden="true" />
        Compatibility: {formatLabel(pill.value)}
        {matched && <FilterMatchMarker />}
      </span>
    )
  }
  if (pill.kind === 'compatibility_source') {
    return (
      <span className={className('meta-chip')}>
        Compatibility source: {formatLabel(pill.value)}
        {matched && <FilterMatchMarker />}
      </span>
    )
  }
  if (pill.kind === 'run') {
    return (
      <span className={className('meta-chip profile-run-chip')}>
        <span className="font-mono">{pill.value}</span>
        <span aria-hidden="true"> · </span>
        <span className="tabular-nums">
          {formatDateTime(pill.run_start_time)}
        </span>
        {matched && <FilterMatchMarker />}
      </span>
    )
  }
  if (pill.kind === 'extraction') {
    return (
      <span className={className('meta-chip')}>
        Extraction: {pill.complete ? 'complete' : 'incomplete'} ·{' '}
        {pill.scrolls} scrolls
        {matched && <FilterMatchMarker />}
      </span>
    )
  }
  return (
    <span className={className('chip')}>
      <strong>{pill.label}:</strong>{' '}
      <span>{pill.value}</span>
      {matched && <FilterMatchMarker />}
    </span>
  )
}

function ProfileListCard({ profile, redact, filterPlan, onGoToRun, onDetails }) {
  const { matched, groups } = useMemo(
    () => partitionProfilePills(profile, filterPlan),
    [profile, filterPlan],
  )
  return (
    <article className="m3-card profile-list-card">
      <div className="profile-list-main">
        <div className="profile-title-row">
          <ProfileThumbnail
            photoUrl={redact ? null : profile.photo_url}
          />
          <span className="sequence-pill tabular-nums">
            #{profile.sequence}
          </span>
          <h3 className="font-display profile-name">
            {profile.profile_name || 'Unnamed profile'}
          </h3>
          {groups.title.map((pill) => (
            <ProfilePill key={pill.key} pill={pill} />
          ))}
        </div>

        {matched.length > 0 && (
          <div
            className="profile-matched-row"
            role="group"
            aria-label="Matched active filters"
          >
            {matched.map((pill) => (
              <ProfilePill key={`matched-${pill.key}`} pill={pill} />
            ))}
          </div>
        )}

        {groups.meta.length > 0 && (
          <div className="profile-meta">
            {groups.meta.map((pill) => (
              <ProfilePill key={pill.key} pill={pill} />
            ))}
          </div>
        )}

        {groups.vitals.length > 0 && (
          <div className="chips">
            {groups.vitals.map((pill) => (
              <ProfilePill key={pill.key} pill={pill} />
            ))}
          </div>
        )}
      </div>

      <div className="profile-list-actions">
        <button
          type="button"
          className="m3-btn m3-btn-tonal"
          onClick={() => onGoToRun(profile.run_id)}
        >
          <Icon name="chevron_right" size={16} />
          Go to run
        </button>
        <button
          type="button"
          className="m3-btn m3-btn-primary"
          onClick={(event) => onDetails(profile, event)}
          aria-label={`Details for ${profile.profile_name || 'Unnamed profile'} #${profile.sequence}`}
        >
          Details
        </button>
      </div>
    </article>
  )
}

function FilterPanel({
  controls,
  options,
  onChange,
  onClearFilters,
  activeFilterCount,
}) {
  const labelForStatus = (value) => formatLabel(value)
  return (
    <section
      id="profiles-filters"
      className="m3-card profiles-filter-panel"
      aria-label="Profile filters"
    >
      <div className="profiles-filter-head">
        <h3 className="font-display profiles-filter-title">Filters</h3>
        {activeFilterCount > 0 && (
          <button
            type="button"
            className="m3-btn m3-btn-text"
            onClick={onClearFilters}
          >
            Clear all
          </button>
        )}
      </div>
      <div className="profiles-filter-grid">
        <label className="profiles-field">
          <span>Run</span>
          <select
            value={controls.run_id}
            onChange={(event) => onChange({ run_id: event.target.value })}
          >
            <option value="">All runs</option>
            {options.runs.map((run) => (
              <option key={run.run_id} value={run.run_id}>
                {run.run_id}
              </option>
            ))}
          </select>
        </label>
        <label className="profiles-field">
          <span>Status</span>
          <select
            value={controls.status}
            onChange={(event) => onChange({ status: event.target.value })}
          >
            <option value="">All statuses</option>
            {options.statuses.map((status) => (
              <option key={status} value={status}>
                {labelForStatus(status)}
              </option>
            ))}
          </select>
        </label>
        <label className="profiles-field">
          <span>Qualification verdict</span>
          <select
            value={controls.verdict}
            onChange={(event) => onChange({ verdict: event.target.value })}
          >
            <option value="">All verdicts</option>
            {options.verdicts.map((verdict) => (
              <option key={verdict} value={verdict}>
                {labelForStatus(verdict)}
              </option>
            ))}
          </select>
        </label>
        <label className="profiles-field">
          <span>Compatibility verdict</span>
          <select
            value={controls.compatibility_verdict}
            onChange={(event) =>
              onChange({ compatibility_verdict: event.target.value })
            }
          >
            <option value="">All compatibility verdicts</option>
            {(options.compatibility_verdicts || []).map((verdict) => (
              <option key={verdict} value={verdict}>
                {labelForStatus(verdict)}
              </option>
            ))}
          </select>
        </label>
        <label className="profiles-field">
          <span>Compatibility source</span>
          <select
            value={controls.compatibility_source}
            onChange={(event) =>
              onChange({ compatibility_source: event.target.value })
            }
          >
            <option value="">All compatibility sources</option>
            {(options.compatibility_sources || []).map((source) => (
              <option key={source} value={source}>
                {labelForStatus(source)}
              </option>
            ))}
          </select>
        </label>
        <label className="profiles-field">
          <span>Gender</span>
          <select
            value={controls.gender}
            onChange={(event) => onChange({ gender: event.target.value })}
          >
            <option value="">All genders</option>
            {options.genders.map((gender) => (
              <option key={gender} value={gender}>
                {gender}
              </option>
            ))}
          </select>
        </label>
        <label className="profiles-field">
          <span>Minimum age</span>
          <input
            type="number"
            min="0"
            inputMode="numeric"
            placeholder="Any"
            value={controls.min_age}
            onChange={(event) =>
              onChange({ min_age: event.target.value.replace(/[^\d]/g, '') })
            }
          />
        </label>
        <label className="profiles-field">
          <span>Maximum age</span>
          <input
            type="number"
            min="0"
            inputMode="numeric"
            placeholder="Any"
            value={controls.max_age}
            onChange={(event) =>
              onChange({ max_age: event.target.value.replace(/[^\d]/g, '') })
            }
          />
        </label>
        <label className="profiles-field">
          <span>Extraction</span>
          <select
            value={controls.extraction}
            onChange={(event) =>
              onChange({ extraction: event.target.value })
            }
          >
            <option value="">Any extraction</option>
            <option value="complete">Complete</option>
            <option value="incomplete">Incomplete</option>
          </select>
        </label>
      </div>
    </section>
  )
}

function ProfileSheet({
  selectedProfile,
  detail,
  loading,
  error,
  redact,
  onClose,
  onRetry,
  onGoToRun,
}) {
  const sheetRef = useRef(null)
  const closeButtonRef = useRef(null)

  useEffect(() => {
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const focusTimer = window.setTimeout(() => {
      closeButtonRef.current?.focus()
    }, 30)

    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
        return
      }
      if (event.key !== 'Tab') return
      const sheet = sheetRef.current
      if (!sheet) return
      const focusable = Array.from(
        sheet.querySelectorAll(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter(
        (element) =>
          element.offsetWidth > 0 ||
          element.offsetHeight > 0 ||
          element.getClientRects().length > 0,
      )
      if (focusable.length === 0) {
        event.preventDefault()
        sheet.focus()
        return
      }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      const active = document.activeElement
      if (event.shiftKey) {
        if (active === first || !sheet.contains(active)) {
          event.preventDefault()
          last.focus()
        }
      } else if (active === last || !sheet.contains(active)) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', handleKeyDown)
    return () => {
      window.clearTimeout(focusTimer)
      document.body.style.overflow = previousOverflow
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [onClose])

  const profile = detail?.profile || null
  const run = detail?.run || null
  const name = profile?.profile_name
    ? profile.profile_name
    : redact
      ? `Profile ${selectedProfile.sequence}`
      : selectedProfile.profile_name || 'Unnamed profile'
  const runId = run?.run_id || selectedProfile.run_id
  const runStart = run?.start_time || selectedProfile.run_start_time
  const verdict =
    profile?.qualification?.verdict || selectedProfile.qualification_verdict
  const extraction = profile?.extraction || selectedProfile.extraction
  const photoUrl = redact
    ? null
    : profile
      ? profile.photo_url ?? null
      : selectedProfile.photo_url ?? null

  return (
    <div className="sheet-layer">
      <div
        className="sheet-backdrop"
        aria-hidden="true"
        onClick={onClose}
      />
      <aside
        ref={sheetRef}
        className="profile-sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="profile-sheet-title"
        tabIndex={-1}
      >
        <header className="sheet-head">
          <div className="sheet-head-copy">
            <p className="sheet-eyebrow">Profile details</p>
            <div className="profile-title-row">
              <ProfileThumbnail photoUrl={photoUrl} />
              <span className="sequence-pill tabular-nums">
                #{selectedProfile.sequence}
              </span>
              <h2 id="profile-sheet-title" className="font-display sheet-title">
                {name}
              </h2>
            </div>
            <p className="muted sheet-subtitle font-mono">{runId}</p>
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            className="m3-icon-btn"
            onClick={onClose}
            aria-label="Close details"
            title="Close details"
          >
            <Icon name="close" size={22} />
          </button>
        </header>

        <div className="sheet-body">
          <div className="sheet-run-card">
            <div>
              <p className="meta-label">Run</p>
              <p className="meta-value font-mono">{runId}</p>
            </div>
            <div>
              <p className="meta-label">Started</p>
              <p className="meta-value tabular-nums">
                {formatDateTime(runStart)}
              </p>
            </div>
            <div>
              <p className="meta-label">Status</p>
              <div className="sheet-pill-row">
                <StatusPill value={selectedProfile.status} />
                {verdict && (
                  <span
                    className={`m3-status m3-status-${statusTone(verdict)}`}
                  >
                    <span className="m3-status-dot" aria-hidden="true" />
                    {formatLabel(verdict)}
                  </span>
                )}
              </div>
            </div>
            <button
              type="button"
              className="m3-btn m3-btn-tonal sheet-run-btn"
              onClick={() => onGoToRun(runId)}
            >
              <Icon name="chevron_right" size={16} />
              Go to run
            </button>
          </div>

          <div className="profile-meta sheet-meta">
            <span className="meta-chip">
              Extraction: {extraction.complete ? 'complete' : 'incomplete'} ·{' '}
              {extraction.scrolls} scrolls
            </span>
            {run?.state && <StatusPill value={run.state} />}
          </div>

          {loading && !profile && (
            <div className="sheet-state" role="status">
              <Icon name="refresh" size={22} />
              <p>Loading profile details…</p>
            </div>
          )}

          {error && !profile && (
            <div className="sheet-state sheet-state-error" role="alert">
              <Icon name="alert_circle" size={24} />
              <p>{error}</p>
              <button
                type="button"
                className="m3-btn m3-btn-primary"
                onClick={onRetry}
              >
                <Icon name="refresh" size={16} />
                Retry
              </button>
            </div>
          )}

          {error && profile && (
            <div className="error-banner" role="alert">
              <Icon name="alert_circle" size={18} />
              Refresh failed: {error}
              <button
                type="button"
                className="m3-btn m3-btn-text"
                onClick={onRetry}
              >
                Retry
              </button>
            </div>
          )}

          {loading && profile && (
            <p className="muted sheet-refreshing" role="status">
              Refreshing profile details…
            </p>
          )}

          {profile && <ProfileDetails profile={profile} redact={redact} />}
        </div>
      </aside>
    </div>
  )
}

export default function ProfilesPage({ redact, onGoToRun }) {
  const [controls, setControls] = useState(readControlsFromLocation)
  const [profiles, setProfiles] = useState([])
  const [total, setTotal] = useState(0)
  const [nextCursor, setNextCursor] = useState(null)
  const [revision, setRevision] = useState(null)
  const [options, setOptions] = useState({
    runs: [],
    statuses: [],
    verdicts: [],
    genders: [],
    compatibility_verdicts: [],
    compatibility_sources: [],
  })
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)
  const [refreshError, setRefreshError] = useState(null)
  const [loadingMore, setLoadingMore] = useState(false)
  const [loadMoreError, setLoadMoreError] = useState(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [refreshKey, setRefreshKey] = useState(0)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [selectedProfile, setSelectedProfile] = useState(null)
  const [detailEntry, setDetailEntry] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState(null)
  const [detailReloadKey, setDetailReloadKey] = useState(0)

  const controlsRef = useRef(controls)
  const profilesRef = useRef([])
  const totalRef = useRef(0)
  const nextCursorRef = useRef(null)
  const revisionRef = useRef(null)
  const loadingRef = useRef(true)
  const loadingMoreRef = useRef(false)
  const generationRef = useRef(0)
  const refreshInFlightRef = useRef(false)
  const detailCacheRef = useRef(new Map())
  const detailTriggerRef = useRef(null)

  const replaceProfiles = useCallback((next) => {
    profilesRef.current = next
    setProfiles(next)
  }, [])

  const changeControls = useCallback((patch) => {
    const previous = controlsRef.current
    const next = {
      ...previous,
      ...(typeof patch === 'function' ? patch(previous) : patch),
    }
    controlsRef.current = next
    setControls(next)
    writeControlsToLocation(next)
  }, [])

  useEffect(() => {
    writeControlsToLocation(controlsRef.current)
    const handlePopState = () => {
      const next = readControlsFromLocation()
      controlsRef.current = next
      setControls(next)
    }
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

  const ageRangeInvalid =
    controls.min_age !== '' &&
    controls.max_age !== '' &&
    Number(controls.min_age) > Number(controls.max_age)

  // Initial and control-change list load.
  useEffect(() => {
    const generation = ++generationRef.current
    loadingRef.current = true
    loadingMoreRef.current = false
    setLoading(true)
    setLoadingMore(false)
    setLoadError(null)
    setRefreshError(null)
    setLoadMoreError(null)
    setProfiles([])
    profilesRef.current = []
    setTotal(0)
    totalRef.current = 0
    setNextCursor(null)
    nextCursorRef.current = null
    setRevision(null)
    revisionRef.current = null

    if (ageRangeInvalid) {
      loadingRef.current = false
      setLoading(false)
      setLoadError('Minimum age cannot exceed maximum age.')
      return undefined
    }

    const controller = new AbortController()
    fetchProfilesPage(controls, {
      cursor: null,
      limit: PAGE_SIZE,
      redact,
      signal: controller.signal,
    })
      .then((data) => {
        if (generation !== generationRef.current) return
        profilesRef.current = data.profiles
        totalRef.current = data.total
        nextCursorRef.current = data.next_cursor
        revisionRef.current = data.revision
        setProfiles(data.profiles)
        setTotal(data.total)
        setNextCursor(data.next_cursor)
        setRevision(data.revision)
        setOptions(data.options)
        setLoadError(null)
      })
      .catch((error) => {
        if (generation !== generationRef.current) return
        if (error?.name === 'AbortError') return
        setLoadError(errorMessage(error, 'Unable to load profiles'))
      })
      .finally(() => {
        if (generation !== generationRef.current) return
        loadingRef.current = false
        setLoading(false)
      })

    return () => controller.abort()
  }, [controls, redact, reloadKey, ageRangeInvalid])

  // Live refresh of the currently loaded range while the tab is visible.
  useEffect(() => {
    let stopped = false
    let controller = null

    const refreshLoaded = async () => {
      if (stopped || document.visibilityState !== 'visible') return
      if (loadingRef.current || loadingMoreRef.current) return
      if (refreshInFlightRef.current) return
      if (revisionRef.current == null) return
      refreshInFlightRef.current = true
      const generation = generationRef.current
      const loadedCount = profilesRef.current.length
      controller = new AbortController()
      try {
        const first = await fetchProfilesPage(controls, {
          cursor: null,
          limit: PAGE_SIZE,
          redact,
          signal: controller.signal,
        })
        if (stopped || generation !== generationRef.current) return
        if (
          first.revision === revisionRef.current &&
          first.total === totalRef.current
        ) {
          setRefreshError(null)
          return
        }
        const pages = [first]
        let collected = first.profiles.length
        let cursor = first.next_cursor
        while (collected < loadedCount && cursor) {
          const page = await fetchProfilesPage(controls, {
            cursor,
            limit: PAGE_SIZE,
            redact,
            signal: controller.signal,
          })
          if (stopped || generation !== generationRef.current) return
          pages.push(page)
          collected += page.profiles.length
          cursor = page.next_cursor
        }
        if (stopped || generation !== generationRef.current) return
        const seen = new Set()
        const merged = []
        for (const page of pages) {
          for (const item of page.profiles) {
            const key = profileKey(item)
            if (seen.has(key)) continue
            seen.add(key)
            merged.push(item)
          }
        }
        const targetCount = loadedCount > 0 ? loadedCount : merged.length
        const trimmed = merged.slice(0, targetCount)
        const lastPage = pages[pages.length - 1]
        profilesRef.current = trimmed
        totalRef.current = first.total
        nextCursorRef.current = lastPage.next_cursor
        revisionRef.current = first.revision
        setProfiles(trimmed)
        setTotal(first.total)
        setNextCursor(lastPage.next_cursor)
        setRevision(first.revision)
        setOptions(first.options)
        setRefreshError(null)
      } catch (error) {
        if (stopped || generation !== generationRef.current) return
        if (error?.name === 'AbortError') return
        setRefreshError(errorMessage(error, 'Unable to refresh profiles'))
      } finally {
        refreshInFlightRef.current = false
      }
    }

    refreshLoaded()
    const timer = window.setInterval(refreshLoaded, POLL_INTERVAL_MS)
    const handleVisible = () => {
      if (document.visibilityState === 'visible') refreshLoaded()
    }
    window.addEventListener('focus', handleVisible)
    document.addEventListener('visibilitychange', handleVisible)
    return () => {
      stopped = true
      controller?.abort()
      window.clearInterval(timer)
      window.removeEventListener('focus', handleVisible)
      document.removeEventListener('visibilitychange', handleVisible)
    }
  }, [controls, redact, refreshKey])

  // Detail fetch with cache keyed by identity, revision, and redaction mode.
  const selectedIdentity = selectedProfile
    ? profileKey(selectedProfile)
    : null
  useEffect(() => {
    if (!selectedProfile || !selectedIdentity) {
      setDetailEntry(null)
      setDetailError(null)
      setDetailLoading(false)
      return undefined
    }
    const cacheKey = `${selectedIdentity}:${revision ?? 'pending'}:${
      redact ? '1' : '0'
    }`
    const cached = detailCacheRef.current.get(cacheKey)
    if (cached) {
      setDetailEntry({
        identity: selectedIdentity,
        redact,
        data: cached,
      })
      setDetailError(null)
      setDetailLoading(false)
      return undefined
    }
    const controller = new AbortController()
    let cancelled = false
    setDetailLoading(true)
    setDetailError(null)
    setDetailEntry((previous) =>
      previous &&
      previous.identity === selectedIdentity &&
      previous.redact === redact
        ? previous
        : null,
    )
    fetchProfileDetail(
      selectedProfile.run_id,
      selectedProfile.sequence,
      redact,
      controller.signal,
    )
      .then((data) => {
        if (cancelled) return
        detailCacheRef.current.set(cacheKey, data)
        setDetailEntry({ identity: selectedIdentity, redact, data })
      })
      .catch((error) => {
        if (cancelled || error?.name === 'AbortError') return
        setDetailError(errorMessage(error, 'Unable to load profile details'))
      })
      .finally(() => {
        if (cancelled) return
        setDetailLoading(false)
      })
    return () => {
      cancelled = true
      controller.abort()
    }
  }, [selectedIdentity, selectedProfile, revision, redact, detailReloadKey])

  const activeDetail =
    detailEntry &&
    detailEntry.identity === selectedIdentity &&
    detailEntry.redact === redact
      ? detailEntry.data
      : null

  const closeDetails = useCallback(() => {
    setSelectedProfile(null)
    setDetailEntry(null)
    setDetailError(null)
    setDetailLoading(false)
    window.requestAnimationFrame(() => {
      detailTriggerRef.current?.focus?.({ preventScroll: true })
    })
  }, [])

  const openDetails = useCallback((profile, event) => {
    detailTriggerRef.current = event.currentTarget
    setDetailEntry(null)
    setDetailError(null)
    setSelectedProfile(profile)
  }, [])

  const handleLoadMore = useCallback(async () => {
    const cursor = nextCursorRef.current
    if (!cursor || loadingMoreRef.current) return
    const generation = generationRef.current
    loadingMoreRef.current = true
    setLoadingMore(true)
    setLoadMoreError(null)
    try {
      const page = await fetchProfilesPage(controls, {
        cursor,
        limit: PAGE_SIZE,
        redact,
      })
      if (generation !== generationRef.current) return
      const current = profilesRef.current
      const seen = new Set(current.map(profileKey))
      const next = [...current]
      for (const item of page.profiles) {
        const key = profileKey(item)
        if (seen.has(key)) continue
        seen.add(key)
        next.push(item)
      }
      profilesRef.current = next
      totalRef.current = page.total
      nextCursorRef.current = page.next_cursor
      revisionRef.current = page.revision
      setProfiles(next)
      setTotal(page.total)
      setNextCursor(page.next_cursor)
      setRevision(page.revision)
      setOptions(page.options)
    } catch (error) {
      if (generation !== generationRef.current) return
      setLoadMoreError(errorMessage(error, 'Unable to load more profiles'))
    } finally {
      loadingMoreRef.current = false
      if (generation === generationRef.current) setLoadingMore(false)
    }
  }, [controls, redact])

  const activeFilters = useMemo(() => {
    const chips = []
    if (controls.run_id) {
      chips.push({
        key: 'run_id',
        label: `Run: ${controls.run_id}`,
      })
    }
    if (controls.status) {
      chips.push({
        key: 'status',
        label: `Status: ${formatLabel(controls.status)}`,
      })
    }
    if (controls.verdict) {
      chips.push({
        key: 'verdict',
        label: `Verdict: ${formatLabel(controls.verdict)}`,
      })
    }
    if (controls.compatibility_verdict) {
      chips.push({
        key: 'compatibility_verdict',
        label: `Compatibility: ${formatLabel(controls.compatibility_verdict)}`,
      })
    }
    if (controls.compatibility_source) {
      chips.push({
        key: 'compatibility_source',
        label: `Compatibility source: ${formatLabel(controls.compatibility_source)}`,
      })
    }
    if (controls.gender) {
      chips.push({ key: 'gender', label: `Gender: ${controls.gender}` })
    }
    if (controls.min_age !== '') {
      chips.push({
        key: 'min_age',
        label: `Min age: ${controls.min_age}`,
      })
    }
    if (controls.max_age !== '') {
      chips.push({
        key: 'max_age',
        label: `Max age: ${controls.max_age}`,
      })
    }
    if (controls.extraction) {
      chips.push({
        key: 'extraction',
        label: `Extraction: ${controls.extraction}`,
      })
    }
    if (controls.vital_filter && controls.vital_value) {
      chips.push({
        key: 'vital_filter',
        label: `${controls.vital_filter}: ${controls.vital_value}`,
        clear: { vital_filter: '', vital_value: '' },
      })
    }
    return chips
  }, [controls])

  const activeFilterCount = activeFilters.length
  const filterPlan = useMemo(() => buildFilterPlan(controls), [controls])
  const hasQueryOrFilters = Boolean(controls.q.trim()) || activeFilterCount > 0
  const clearFilters = useCallback(() => {
    changeControls(
      Object.fromEntries(FILTER_KEYS.map((key) => [key, ''])),
    )
  }, [changeControls])
  const clearSearchAndFilters = useCallback(() => {
    changeControls({
      q: '',
      ...Object.fromEntries(FILTER_KEYS.map((key) => [key, ''])),
    })
  }, [changeControls])

  const selectedSortValue =
    controls.sort === 'vital' ? `vital:${controls.vital}` : controls.sort

  return (
    <div className="profiles-page">
      <div className="profiles-page-head">
        <div>
          <h2 className="font-display profiles-page-title">Profiles</h2>
          <p className="muted profiles-page-subtitle">
            All profile occurrences across every run, searchable and sortable
            server-side.
          </p>
        </div>
        <span className="runs-count-pill tabular-nums profiles-count-pill">
          Showing {profiles.length} of {total}
        </span>
      </div>

      <section className="m3-card profiles-toolbar" aria-label="Profile list controls">
        <div className="profiles-toolbar-row">
          <label className="profiles-search-field">
            <span className="sr-only">Search profiles</span>
            <Icon name="search" size={18} />
            <input
              type="search"
              placeholder="Search profile name or run ID"
              value={controls.q}
              onChange={(event) => changeControls({ q: event.target.value })}
              aria-label="Search profiles by name or run ID"
            />
            {controls.q && (
              <button
                type="button"
                className="m3-icon-btn search-clear-btn"
                onClick={() => changeControls({ q: '' })}
                aria-label="Clear search"
                title="Clear search"
              >
                <Icon name="close" size={16} />
              </button>
            )}
          </label>

          <label className="profiles-sort-field">
            <span>Sort</span>
            <select
              value={selectedSortValue}
              onChange={(event) => {
                const raw = event.target.value
                if (raw.startsWith('vital:')) {
                  const vital = raw.slice('vital:'.length)
                  changeControls({
                    sort: 'vital',
                    vital,
                    dir: defaultDirection('vital'),
                  })
                } else {
                  changeControls({
                    sort: raw,
                    vital: '',
                    dir: defaultDirection(raw),
                  })
                }
              }}
              aria-label="Sort profiles"
            >
              <optgroup label="Profile fields">
                <option value="recent">Newest first</option>
                <option value="run">Run</option>
                <option value="name">Name</option>
                <option value="status">Status</option>
                <option value="extraction">Extraction completeness</option>
                <option value="vitals_count">Vitals count</option>
              </optgroup>
              <optgroup label="Vitals">
                {VITAL_OPTIONS.map((vital) => (
                  <option key={vital.value} value={`vital:${vital.value}`}>
                    {vital.label}
                  </option>
                ))}
              </optgroup>
            </select>
          </label>

          <button
            type="button"
            className="m3-btn m3-btn-tonal sort-direction-btn"
            onClick={() =>
              changeControls({
                dir: controls.dir === 'asc' ? 'desc' : 'asc',
              })
            }
            aria-label={`Sort direction: ${
              controls.dir === 'asc' ? 'ascending' : 'descending'
            }. Switch to ${controls.dir === 'asc' ? 'descending' : 'ascending'}`}
            title={`Direction: ${
              controls.dir === 'asc' ? 'Ascending' : 'Descending'
            }`}
          >
            <Icon
              name={controls.dir === 'asc' ? 'arrow_upward' : 'arrow_downward'}
              size={16}
            />
            {controls.dir === 'asc' ? 'Ascending' : 'Descending'}
          </button>

          <button
            type="button"
            className={`m3-btn m3-btn-tonal filter-toggle-btn${
              filtersOpen ? ' is-open' : ''
            }`}
            onClick={() => setFiltersOpen((open) => !open)}
            aria-expanded={filtersOpen}
            aria-controls="profiles-filters"
          >
            <Icon name="tune" size={16} />
            Filters
            {activeFilterCount > 0 && (
              <span className="filter-count-badge tabular-nums">
                {activeFilterCount}
              </span>
            )}
          </button>
        </div>

        {activeFilterCount > 0 && (
          <div className="profiles-active-filters" aria-label="Active filters">
            {activeFilters.map((filter) => (
              <span className="filter-chip" key={filter.key}>
                <span>{filter.label}</span>
                <button
                  type="button"
                  className="filter-chip-remove"
                  onClick={() =>
                    changeControls(
                      filter.clear || { [filter.key]: '' },
                    )
                  }
                  aria-label={`Remove filter ${filter.label}`}
                  title={`Remove ${filter.label}`}
                >
                  <Icon name="close" size={13} />
                </button>
              </span>
            ))}
            <button
              type="button"
              className="m3-btn m3-btn-text"
              onClick={clearFilters}
            >
              Clear all
            </button>
          </div>
        )}
      </section>

      {filtersOpen && (
        <FilterPanel
          controls={controls}
          options={options}
          onChange={changeControls}
          onClearFilters={clearFilters}
          activeFilterCount={activeFilterCount}
        />
      )}

      {refreshError && (
        <div className="error-banner" role="alert">
          <Icon name="alert_circle" size={18} />
          Refresh failed: {refreshError}
          <button
            type="button"
            className="m3-btn m3-btn-text"
            onClick={() => setRefreshKey((key) => key + 1)}
          >
            Retry
          </button>
        </div>
      )}

      {loading && profiles.length === 0 ? (
        <div className="m3-card state-card">
          <span className="state-icon">
            <Icon name="group" size={28} />
          </span>
          <h2 className="font-display state-title">Loading profiles…</h2>
        </div>
      ) : loadError && profiles.length === 0 ? (
        <div className="m3-card state-card state-error" role="alert">
          <span className="state-icon">
            <Icon name="alert_circle" size={28} />
          </span>
          <h2 className="font-display state-title">
            Unable to load profiles
          </h2>
          <p className="muted">{loadError}</p>
          <button
            type="button"
            className="m3-btn m3-btn-primary"
            onClick={() => setReloadKey((key) => key + 1)}
          >
            <Icon name="refresh" size={18} />
            Retry
          </button>
        </div>
      ) : profiles.length === 0 ? (
        <div className="m3-card state-card">
          <span className="state-icon">
            <Icon name={hasQueryOrFilters ? 'search' : 'group'} size={28} />
          </span>
          <h2 className="font-display state-title">
            {hasQueryOrFilters
              ? 'No profiles match your search or filters'
              : 'No profiles found yet'}
          </h2>
          <p className="muted">
            {hasQueryOrFilters
              ? 'Try a different search term or adjust the active filters.'
              : 'Profile records from run logs will appear here automatically.'}
          </p>
          {hasQueryOrFilters && (
            <button
              type="button"
              className="m3-btn m3-btn-tonal"
              onClick={clearSearchAndFilters}
            >
              Clear search and filters
            </button>
          )}
        </div>
      ) : (
        <>
          <section className="profiles-list" aria-label="Profiles">
            {profiles.map((profile) => (
              <ProfileListCard
                key={profileKey(profile)}
                profile={profile}
                redact={redact}
                filterPlan={filterPlan}
                onGoToRun={onGoToRun}
                onDetails={openDetails}
              />
            ))}
          </section>

          {loadMoreError && (
            <div className="error-banner" role="alert">
              <Icon name="alert_circle" size={18} />
              {loadMoreError}
            </div>
          )}

          <div className="profiles-load-more">
            {nextCursor ? (
              <button
                type="button"
                className="m3-btn m3-btn-tonal"
                onClick={handleLoadMore}
                disabled={loadingMore}
              >
                <Icon name="expand_more" size={18} />
                {loadingMore ? 'Loading more…' : 'Load more'}
              </button>
            ) : (
              <p className="muted profiles-end-note">
                All {total} matching{' '}
                {total === 1 ? 'profile is' : 'profiles are'} shown.
              </p>
            )}
          </div>
        </>
      )}

      {selectedProfile && (
        <ProfileSheet
          selectedProfile={selectedProfile}
          detail={activeDetail}
          loading={detailLoading}
          error={detailError}
          redact={redact}
          onClose={closeDetails}
          onRetry={() => setDetailReloadKey((key) => key + 1)}
          onGoToRun={onGoToRun}
        />
      )}
    </div>
  )
}
