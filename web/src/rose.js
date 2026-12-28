export function normalizeRoseSummary(run = {}) {
  const rawSent = Number(run?.roses_sent)
  const rawRemaining = run?.rose_remaining
  return {
    rosesSent: Number.isFinite(rawSent) ? rawSent : 0,
    roseStatus: run?.rose_status || 'not_attempted',
    roseRemaining:
      rawRemaining == null || Number.isNaN(Number(rawRemaining))
        ? null
        : Number(rawRemaining),
    scanned: Number(run?.rose_candidates_scanned || 0),
    eligible: Number(run?.rose_candidates_eligible || 0),
  }
}

export function roseKpiHint(totals = {}) {
  const roses = Number(totals?.roses_sent || 0)
  const summary = Number(totals?.summary_roses_sent || 0)
  if (summary !== roses) return `Run summaries: ${summary}`
  return 'Sent from Standouts'
}

export function roseStatusTone(status) {
  switch (status) {
    case 'sent':
      return 'success'
    case 'failed':
    case 'selection_failed':
      return 'warning'
    default:
      return 'muted'
  }
}

export function roseEmptyMessage(run = {}) {
  const { roseStatus } = normalizeRoseSummary(run)
  switch (roseStatus) {
    case 'unavailable':
      return 'No rose was sent: no rose was available in Standouts.'
    case 'no_candidates':
      return 'No rose was sent: no qualified Standout candidate was available.'
    case 'selection_failed':
      return 'No rose was sent: compatibility selection did not complete.'
    case 'failed':
      return 'No standout rose record was saved before the run stopped.'
    default:
      return 'No standout rose record for this run.'
  }
}

export function roseSelectionHidden(rose, redact) {
  const selection = rose?.selection
  if (!selection) return false
  const hasProse =
    Boolean(selection.reason) ||
    (Array.isArray(selection.evidence) && selection.evidence.length > 0)
  return Boolean(redact) || !hasProse
}
