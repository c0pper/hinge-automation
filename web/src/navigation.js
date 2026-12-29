export const SECTION_IDS = Object.freeze({
  kpis: 'overview-kpis',
  breakdowns: 'overview-breakdowns',
  extraction: 'overview-extraction',
  runComparison: 'overview-run-comparison',
  vitals: 'overview-vitals',
  vitalsAgeHeightGender: 'vitals-age-height-gender',
  vitalsIdentityIntent: 'vitals-identity-intent',
  vitalsLifestyle: 'vitals-lifestyle',
  vitalsBackgroundFun: 'vitals-background-fun',
  vitalsFunnel: 'vitals-funnel',
  vitalsRunsComparisons: 'vitals-runs-comparisons',
  vitalsCoverageQuality: 'vitals-coverage-quality',
  runs: 'overview-runs',
  runHeader: 'run-header',
  runSummary: 'run-summary',
  runRose: 'run-rose',
  runProfiles: 'run-profiles',
})

export const VITALS_GROUP_NAV_ITEMS = Object.freeze([
  { id: SECTION_IDS.vitalsAgeHeightGender, label: 'Age, height & gender' },
  { id: SECTION_IDS.vitalsIdentityIntent, label: 'Identity & intent' },
  { id: SECTION_IDS.vitalsLifestyle, label: 'Lifestyle' },
  { id: SECTION_IDS.vitalsBackgroundFun, label: 'Background & fun' },
  { id: SECTION_IDS.vitalsFunnel, label: 'Funnel by vital' },
  { id: SECTION_IDS.vitalsRunsComparisons, label: 'Runs & comparisons' },
  { id: SECTION_IDS.vitalsCoverageQuality, label: 'Coverage & data quality' },
])

export const RUN_DETAIL_NAV_ITEMS = Object.freeze([
  { id: SECTION_IDS.runHeader, label: 'Run header & meta' },
  { id: SECTION_IDS.runSummary, label: 'Summary comparison' },
  { id: SECTION_IDS.runRose, label: 'Standout rose' },
  { id: SECTION_IDS.runProfiles, label: 'Profiles' },
])

export function vitalsHasGroups(vitals) {
  return Boolean(
    vitals?.available && Number(vitals?.profile_count || 0) > 0,
  )
}

export function buildOverviewNavItems(vitals) {
  return [
    { id: SECTION_IDS.kpis, label: 'KPIs' },
    { id: SECTION_IDS.breakdowns, label: 'Metric Breakdowns' },
    { id: SECTION_IDS.extraction, label: 'Extraction' },
    { id: SECTION_IDS.runComparison, label: 'Run comparison' },
    {
      id: SECTION_IDS.vitals,
      label: 'Profile Vitals',
      children: vitalsHasGroups(vitals) ? VITALS_GROUP_NAV_ITEMS : [],
    },
    { id: SECTION_IDS.runs, label: 'Runs' },
  ]
}

export function buildVitalProfilesUrl({
  vital,
  value,
  scope = 'seen',
  redact = false,
} = {}) {
  const params = new URLSearchParams()
  if (redact) params.set('redact', '1')
  if (vital && value != null && String(value) !== '') {
    params.set('vital_filter', vital)
    params.set('vital_value', String(value))
  }
  if (scope === 'qualified') params.set('verdict', 'in_campania')
  if (scope === 'sent') params.set('status', 'sent')
  const search = params.toString()
  return `/profiles${search ? `?${search}` : ''}`
}

export function navIds(items) {
  return items.flatMap((item) => [
    item.id,
    ...navIds(item.children || []),
  ])
}

export function isNavId(items, id) {
  return Boolean(id) && navIds(items).includes(id)
}
