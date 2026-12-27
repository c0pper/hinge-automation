// Keep vital label normalization in sync with hinge_auto/vital_labels.py.
const VITAL_DISPLAY = {
  age: 'Age',
  gender: 'Gender',
  job: 'Job',
  work: 'Work',
  school: 'School',
  education: 'Education',
  religion: 'Religion',
  politics: 'Politics',
  ethnicity: 'Ethnicity',
  height: 'Height',
  relationship: 'Relationship type',
  'relationship type': 'Relationship type',
  'relationship status': 'Relationship type',
  children: 'Children',
  'family plans': 'Family plans',
  pets: 'Pets',
  drinking: 'Drinking',
  smoking: 'Smoking',
  drugs: 'Drugs',
  languages: 'Languages',
  'languages spoken': 'Languages Spoken',
  'sexual orientation': 'Sexual orientation',
  sexuality: 'Sexuality',
  'looking for': 'Looking for',
  'dating intentions': 'Dating intentions',
  hometown: 'Hometown',
  'lives in': 'Lives in',
  location: 'Location',
  from: 'From',
  'star sign': 'Star sign',
  zodiac: 'Star sign',
  'zodiac sign': 'Zodiac Sign',
  vices: 'Vices',
  marijuana: 'Marijuana',
}

const VITAL_CANONICAL_ALIASES = {
  'Sexual orientation': 'Sexuality',
  'Star sign': 'Zodiac Sign',
  Languages: 'Languages Spoken',
  'Lives in': 'Location',
  From: 'Hometown',
  Work: 'Job',
}

const HEADLINE_VITAL_LABELS = new Set([
  'Age',
  'Gender',
  'Location',
  'Job',
  'Height',
  'Relationship type',
])

const HEADLINE_VITAL_LIMIT = 4

function collapse(value) {
  return String(value ?? '').trim().split(/\s+/).join(' ')
}

function normalized(value) {
  return collapse(value).toLowerCase()
}

export function canonicalVitalLabel(label) {
  if (label == null) return ''
  const key = normalized(label)
  if (!key) return ''
  const display = VITAL_DISPLAY[key]
  if (!display) return ''
  return VITAL_CANONICAL_ALIASES[display] || display
}

export function buildFilterPlan(controls = {}) {
  const entries = []
  const seen = new Set()
  const add = (entry) => {
    if (seen.has(entry.key)) return
    seen.add(entry.key)
    entries.push(entry)
  }

  const runId = collapse(controls.run_id)
  if (runId) add({ key: 'run_id', kind: 'run', value: runId })

  const status = collapse(controls.status)
  if (status) add({ key: 'status', kind: 'status', value: status })

  const verdict = collapse(controls.verdict)
  if (verdict) add({ key: 'verdict', kind: 'verdict', value: verdict })

  const compatibilityVerdict = collapse(controls.compatibility_verdict)
  if (compatibilityVerdict) {
    add({
      key: 'compatibility_verdict',
      kind: 'compatibility_verdict',
      value: compatibilityVerdict,
    })
  }

  const compatibilitySource = collapse(controls.compatibility_source)
  if (compatibilitySource) {
    add({
      key: 'compatibility_source',
      kind: 'compatibility_source',
      value: compatibilitySource,
    })
  }

  const gender = collapse(controls.gender)
  if (gender) {
    add({
      key: 'vital:Gender',
      kind: 'vital',
      vital: 'Gender',
      field: 'gender',
      value: gender,
    })
  }

  const minAge = collapse(controls.min_age)
  const maxAge = collapse(controls.max_age)
  if (minAge || maxAge) {
    add({
      key: 'vital:Age',
      kind: 'vital',
      vital: 'Age',
      field: 'age',
      minValue: minAge,
      maxValue: maxAge,
    })
  }

  const extraction = normalized(controls.extraction)
  if (extraction) {
    add({ key: 'extraction', kind: 'extraction', value: extraction })
  }

  const vitalFilter = canonicalVitalLabel(controls.vital_filter)
  const vitalValue = collapse(controls.vital_value)
  if (vitalFilter && vitalValue) {
    add({
      key: `vital:${vitalFilter}`,
      kind: 'vital',
      vital: vitalFilter,
      field: 'vital_filter',
      value: vitalValue,
    })
  }

  return {
    active: entries.length > 0,
    entries,
    vitalTargets: entries
      .filter((entry) => entry.kind === 'vital')
      .map((entry) => entry.vital),
  }
}

function vitalRows(vitals) {
  if (!Array.isArray(vitals)) return []
  return vitals.map((vital, index) => {
    const rawLabel =
      vital && vital.label != null ? String(vital.label) : ''
    return {
      rawLabel,
      value: vital ? vital.value : '',
      canonical: canonicalVitalLabel(rawLabel),
      index,
    }
  })
}

function vitalDescriptor(row, label) {
  const canonicalKey = row.canonical ? `vital:${row.canonical}` : null
  return {
    key: canonicalKey || `vital:raw:${row.index}`,
    identity: canonicalKey || `vital:raw:${row.index}`,
    kind: 'vital',
    label,
    value: row.value,
    matched: false,
  }
}

export function selectCardVitals(vitals, plan) {
  const rows = vitalRows(vitals)
  const vitalTargets = plan?.vitalTargets || []
  const required = []
  const usedKeys = new Set()

  for (const target of vitalTargets) {
    const key = `vital:${target}`
    if (usedKeys.has(key)) continue
    const row =
      rows.find(
        (candidate) =>
          candidate.canonical === target && collapse(candidate.value),
      ) || rows.find((candidate) => candidate.canonical === target)
    if (!row) continue
    usedKeys.add(key)
    required.push(vitalDescriptor(row, target))
  }

  let budget = Math.max(0, HEADLINE_VITAL_LIMIT - required.length)
  const selected = [...required]
  let fillerCount = 0

  for (const row of rows) {
    if (budget <= 0) break
    if (!row.canonical || !HEADLINE_VITAL_LABELS.has(row.canonical)) continue
    const key = `vital:${row.canonical}`
    if (usedKeys.has(key)) continue
    usedKeys.add(key)
    selected.push(vitalDescriptor(row, row.canonical))
    fillerCount += 1
    budget -= 1
  }

  if (required.length > 0 && fillerCount === 0) {
    for (const row of rows) {
      if (budget <= 0) break
      const key = row.canonical ? `vital:${row.canonical}` : `vital:raw:${row.index}`
      if (usedKeys.has(key)) continue
      usedKeys.add(key)
      selected.push(vitalDescriptor(row, row.rawLabel))
      fillerCount += 1
      budget -= 1
    }
  }

  if (required.length === 0 && fillerCount === 0) {
    return rows
      .slice(0, 3)
      .map((row) => vitalDescriptor(row, row.rawLabel))
  }

  return selected
}

export function partitionProfilePills(profile, plan) {
  const safePlan = plan || buildFilterPlan({})
  const entries = safePlan.entries || []

  const statusValue =
    profile?.status != null && String(profile.status).trim()
      ? String(profile.status)
      : 'unknown'
  const statusDescriptor = {
    key: 'status',
    kind: 'status',
    value: statusValue,
    matched: false,
  }
  const title = [statusDescriptor]

  const rawVerdict = profile?.qualification_verdict
  const verdictEntry = entries.find((entry) => entry.kind === 'verdict')
  const effectiveVerdict = rawVerdict || 'not_reached'
  if (rawVerdict || verdictEntry) {
    title.push({
      key: 'verdict',
      kind: 'verdict',
      value: effectiveVerdict,
      matched: false,
    })
  }

  const rawCompatibilityVerdict =
    profile?.compatibility_verdict != null &&
    String(profile.compatibility_verdict).trim()
      ? String(profile.compatibility_verdict)
      : null
  const rawCompatibilitySource =
    profile?.compatibility_source != null &&
    String(profile.compatibility_source).trim()
      ? String(profile.compatibility_source)
      : null
  const compatibilityVerdictEntry = entries.find(
    (entry) => entry.kind === 'compatibility_verdict',
  )
  const compatibilitySourceEntry = entries.find(
    (entry) => entry.kind === 'compatibility_source',
  )
  const compatibilityVerdictDescriptor = {
    key: 'compatibility_verdict',
    kind: 'compatibility_verdict',
    value: rawCompatibilityVerdict || 'not_reached',
    matched: false,
  }
  const compatibilitySourceDescriptor = {
    key: 'compatibility_source',
    kind: 'compatibility_source',
    value: rawCompatibilitySource || 'not_reached',
    matched: false,
  }
  if (rawCompatibilityVerdict || compatibilityVerdictEntry) {
    title.push(compatibilityVerdictDescriptor)
  }

  const runDescriptor = {
    key: 'run_id',
    kind: 'run',
    value: profile?.run_id ?? '',
    run_start_time: profile?.run_start_time ?? null,
    matched: false,
  }

  const extractionData =
    profile?.extraction && typeof profile.extraction === 'object'
      ? profile.extraction
      : {}
  const extractionDescriptor = {
    key: 'extraction',
    kind: 'extraction',
    complete: Boolean(extractionData.complete),
    scrolls: extractionData.scrolls ?? 0,
    matched: false,
  }
  const meta = [runDescriptor, extractionDescriptor]
  if (rawCompatibilitySource || compatibilitySourceEntry) {
    meta.push(compatibilitySourceDescriptor)
  }

  const vitalDescriptors = selectCardVitals(profile?.vitals, safePlan)
  const matched = []
  const matchedKeys = new Set()

  for (const entry of entries) {
    let descriptor = null
    if (entry.kind === 'run') {
      if (collapse(runDescriptor.value) === collapse(entry.value)) {
        descriptor = runDescriptor
      }
    } else if (entry.kind === 'status') {
      if (normalized(statusDescriptor.value) === normalized(entry.value)) {
        descriptor = statusDescriptor
      }
    } else if (entry.kind === 'verdict') {
      const verdictDescriptor = title.find((item) => item.kind === 'verdict')
      if (
        verdictDescriptor &&
        normalized(verdictDescriptor.value) === normalized(entry.value)
      ) {
        descriptor = verdictDescriptor
      }
    } else if (entry.kind === 'compatibility_verdict') {
      if (
        normalized(compatibilityVerdictDescriptor.value) ===
        normalized(entry.value)
      ) {
        descriptor = compatibilityVerdictDescriptor
      }
    } else if (entry.kind === 'compatibility_source') {
      if (
        normalized(compatibilitySourceDescriptor.value) ===
        normalized(entry.value)
      ) {
        descriptor = compatibilitySourceDescriptor
      }
    } else if (entry.kind === 'extraction') {
      const value = extractionDescriptor.complete ? 'complete' : 'incomplete'
      if (normalized(value) === normalized(entry.value)) {
        descriptor = extractionDescriptor
      }
    } else if (entry.kind === 'vital') {
      descriptor =
        vitalDescriptors.find((item) => item.identity === entry.key) || null
    }

    if (descriptor && !matchedKeys.has(descriptor.key)) {
      descriptor.matched = true
      matchedKeys.add(descriptor.key)
      matched.push(descriptor)
    }
  }

  const remaining = (items) =>
    items.filter((item) => !matchedKeys.has(item.key))

  return {
    matched,
    groups: {
      title: remaining(title),
      meta: remaining(meta),
      vitals: remaining(vitalDescriptors),
    },
  }
}
