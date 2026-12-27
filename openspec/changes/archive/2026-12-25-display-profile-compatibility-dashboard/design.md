# Design

## Context

See `proposal.md` and `specs/run-stats-dashboard/spec.md` /
`specs/profiles-browser/spec.md`.

Live-run audit records now include a nullable `compatibility` object. The
dashboard currently normalizes audit records through `stats._normalize_profile`
(which omits `compatibility`), exposes profiles through `ProfileRecord` and the
`ProfileBrowser` index, aggregates Overview cards in `StatsScanner.get_stats`,
and renders them in `web/src/App.jsx`, `ProfileDetails.jsx`, `Profiles.jsx`,
`profileFilters.js`, and `Vitals.jsx`. `stats.redact_profile` masks names and
openers and is shared by run-detail and profile-detail redaction.

## Goals / Non-Goals

**Goals:**
- Carry compatibility data unchanged from audit logs to every relevant API and
  UI surface, while keeping legacy logs valid.
- Show compatibility verdicts/sources/reasons/evidence where operators make
  decisions: run detail, profile details, Profiles list/filters, Overview.
- Enforce the agreed redaction rule: keep verdict/source, hide evidence/reason.

**Non-Goals:**
- Changing compatibility gate behavior, prompts, config, or audit field shape.
- Adding compatibility correlations to the Vitals charts (co-occurrence/funnel
  by vital) or new sort orders unless already covered by filters.
- Backfilling or rewriting old audit logs.

## Decisions

### Stats normalization and redaction
Add `_normalize_compatibility(raw)` next to `_normalize_qualification`: return
`None` for non-dict/missing values; otherwise return
`{"source": ..., "verdict": ..., "evidence": ..., "reason": ...}` using the
existing `_as_str`/`_as_str_list` helpers. Add `"compatibility": normalized` to
`_normalize_profile` (always present, null when absent). This makes run detail,
profile browser rows, and tests consume one normalized shape.

Update `redact_profile` to copy the compatibility dict and remove `evidence`
and `reason` keys while preserving `source` and `verdict`; leave `None` as
`None`. Because run detail (with `redact=True`), profile detail, and profile
list/detail redaction reuse this function, all redacted APIs inherit the rule.
Aggregate compatibility counts in `/api/stats` contain no prose and remain
unchanged under redaction.

### Web response models and aggregate stats
In `web/models.py`:
- Add `Compatibility` with `source: str`, `verdict: str`,
  `evidence: list[str] | None = None`, `reason: str | None = None` (optional
  so redacted payloads may omit prose keys).
- Add `ProfileRecord.compatibility: Compatibility | None = None`.
- Add `ProfileSummary.compatibility_verdict: str | None = None` and
  `compatibility_source: str | None = None` (null when unreached/absent,
  mirroring `qualification_verdict`).
- Extend `ProfileFilterOptions` with `compatibility_verdicts` and
  `compatibility_sources` lists, and `Breakdowns` with
  `compatibility_verdicts`/`compatibility_sources` count mappings (defaults
  preserve compatibility with existing fixtures).

In `stats.get_stats`, iterate all normalized profile records and count
compatibility verdicts/sources, mapping missing/null or empty values to
`not_reached`; return them in `breakdowns`. No totals schema change is needed:
the Overview KPI derives `allowed = compatible + unclear` and
`reached = compatible + incompatible + unclear`, using the existing
compatibility breakdown counts.

### Profile browser summaries, filters, and options
Add compatibility helpers on `ProfileRow` (raw verdict/source or the existing
`not_reached` sentinel) and include compatibility verdicts/sources in
`_build_rows` filter options; `_options` initial/default maps include the new
keys. `list_profiles` and `_filter_rows` accept optional
`compatibility_verdict` and `compatibility_source` strings: values match
case-insensitively; `not_reached` matches null/missing compatibility; existing
filters keep AND semantics. Include both filter values in `_fingerprint` so
cursors cannot mix query shapes. Include compatibility fields in each summary
dict (raw values or null) and extend `web/app.py` `/api/profiles` query
parameters; pass them through to browser.list_profiles. Unknown/invalid filter
values simply match nothing, consistent with existing status/verdict filters.

### Frontend display
- `ProfileDetails.jsx`: add a Compatibility section after Qualification. For a
  reached object show source/verdict badge, reason text (when not redacted),
  and a collapsible evidence list (when non-empty and not redacted). When
  redacted, render source/verdict plus a muted "Evidence and reason hidden
  (redacted)" note. When compatibility is null/absent, render "Compatibility
  not reached."
- `App.jsx` run-detail `ProfileCard`: add a compatibility pill alongside the
  qualification pill, using verdict/source and a muted not-reached pill when
  absent. Extend `statusTone`/pill styling mappings for compatibility values
  in `ui.jsx` as needed.
- `App.jsx` Overview: add `BreakdownCard`s for `compatibility_verdicts` and
  `compatibility_sources`, and a KPI card "Compatibility Allowed" computed from
  `breakdowns.compatibility_verdicts` with not-reached excluded from the
  denominator and `—` when no reached profiles. Guard missing breakdown fields
  for older/mocked stats.
- `Profiles.jsx` / `profileFilters.js`: add controls for compatibility verdict
  and source in the existing controls state, `FILTER_KEYS`, URL serialization,
  FilterPanel selects, and filter chips. Build compatibility descriptors in
  `partitionProfilePills` (verdict and source, using `not_reached` when absent)
  so cards show compatibility pills and active filters promote/highlight the
  matching pills rather than duplicating them. Extend `ProfilePill` rendering
  for compatibility kinds (styled like status/verdict pills).
- Shared `ProfileDetails` is already rendered by the Profiles details sheet
  with the `redact` flag, so its compatibility section works there without a
  separate implementation.

### Backwards compatibility and payload size
Missing compatibility normalizes to `None`; filters/options count it as
`not_reached`, Overview breakdowns count it under `not_reached`, and UI shows
not reached. Summary/list endpoints only add two small strings; prose remains
in detail responses. Redacted detail responses omit prose keys and optional
model fields accept that.

### Testing approach
- `tests/test_stats.py`: normalization of full/partial/missing compatibility,
  breakdown counts across mixed/legacy profiles, redaction stripping prose.
- `tests/test_profile_browser.py`: summary fields/options, both compatibility
  filters combined with existing filters, `not_reached` matching, cursor/
  fingerprint invalidation, redacted detail fields.
- `tests/test_web.py`: run detail compatibility model/data, `/api/profiles`
  compatibility query params/response fields, `/api/stats` breakdowns,
  redacted responses.
- Frontend: extend `web/src/profileFilters.test.js` for compatibility filter
  plan/matched pills; run existing frontend tests and `npm run build` for
  compile validation; update README dashboard docs.

## Risks / Trade-offs

- **Compatibility prose can contain personal data** → collapsible evidence in
  UI, redaction removes evidence/reason while retaining verdict/source, tested
  at API and UI layers.
- **Legacy records lack compatibility** → normalize to null, count as
  `not_reached`, render not-reached states, and avoid treating missing as
  incompatible.
- **Filters/cursors can become inconsistent if fingerprint omits new params** →
  include both compatibility filters in `_fingerprint`, keep existing cursor
  schema behavior, and test pagination/filter validation.
- **Pill matching can duplicate compatibility pills** → follow existing
  partition/matched-pill mechanism and remove matched descriptors from normal
  groups; test in `profileFilters.test.js`.
- **Overview KPI could mislead on sparse data** → exclude `not_reached` from
  the denominator, show `—` when no reached profiles, and keep raw counts in
  breakdown cards.

## Migration Plan

- Additive backend fields and frontend rendering; no audit-log or data
  migration. Existing logs with no compatibility remain valid (null/
  `not_reached`). Rebuild the React bundle after frontend changes.
- Rollback is a code revert; older clients ignore extra fields and old logs
  remain readable.
