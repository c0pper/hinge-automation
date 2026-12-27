# Proposal

## Why

The compatibility gate now records `source`, `verdict`, `evidence`, and
`reason` in live-run audit logs, but the dashboard drops the field during
normalization and has no place to show it. Operators cannot see why a profile
was skipped or allowed, compare compatibility outcomes across runs, or filter
profiles by compatibility on the Profiles page.

## What Changes

- Normalize and expose the audit `compatibility` object in run detail profile
  records, profile-browser summaries/detail responses, and web response models,
  preserving legacy behavior when logs lack the field.
- Add Overview breakdowns for compatibility verdicts (`compatible`,
  `incompatible`, `unclear`, `not_reached`) and sources (`model`, `hard_rule`,
  `not_reached`), plus a compatibility allow/pass-rate KPI derived from profile
  records.
- Display compatibility on run-detail profile cards and in the profile details
  sheet: source/verdict badge, reason, and collapsible evidence. Compatibility-
  skipped profiles remain `skipped` with the compatibility reason explaining
  the outcome.
- Add compatibility verdict/source pills and filters to the Profiles page and
  `/api/profiles`, including derived filter options, URL parameter
  persistence, active filter chips, matched-pill highlighting, and cursor/
  revision-safe filtering.
- Redaction: active redaction SHALL keep compatibility `verdict` and `source`
  visible while omitting `evidence` and `reason` from responses and UI.
- Update dashboard/profile-browser specs, README dashboard docs, and
  backend/frontend tests. No runner/audit-log format or gate behavior changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `run-stats-dashboard`: expose compatibility in run profile records and
  breakdown/KPI aggregates, including legacy not-reached counting and
  redaction of compatibility evidence/reason.
- `profiles-browser`: include compatibility summary fields, filters, options,
  detail display, and redaction-aware compatibility content.

## Impact

- `hinge_auto/stats.py`: compatibility normalization, breakdowns, KPI/rate
  aggregates, redaction of compatibility evidence/reason.
- `hinge_auto/web/models.py`: compatibility model and profile/list/breakdown
  fields.
- `hinge_auto/profile_browser.py`: summary fields, filter options/filtering,
  query fingerprint/cursors, and redacted detail behavior.
- `hinge_auto/web/app.py`: compatibility query parameters for `/api/profiles`.
- `web/src/App.jsx`, `web/src/ProfileDetails.jsx`, `web/src/Profiles.jsx`,
  `web/src/profileFilters.js`, and related CSS/tests: compatibility cards,
  pills, filters, details section, and breakdowns.
- `README.md` and dashboard specs/tests. Existing audit logs without
  compatibility remain valid and render as not reached/null.
