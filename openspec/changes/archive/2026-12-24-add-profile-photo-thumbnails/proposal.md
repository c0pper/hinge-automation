# Proposal

## Why

The stats dashboard currently represents each processed profile only as text
(name, vitals, prompts, opener), so reviewing a run requires mentally mapping
names and prompts back to the person. Saving one cheap representative photo
per profile lets the run detail show a thumbnail for quick visual recognition
without adding any model calls or runtime dependencies.

## What Changes

- During a live run's profile extraction, identify the first profile photo card
  from the Hinge UI dump label (`"<Name>'s photo"`) in top-down profile order,
  ignoring video cards. No face detection, person classifier, or model call is
  used; Hinge's card ordering picks the representative photo.
- Capture one screenshot while that card is visible, crop it to the full photo
  card bounds (including the Hinge like/heart overlay), downscale it to a small
  square PNG using only the Python standard library, and store it best-effort
  under `artifacts_dir/profile-photos/<run-id>/<sequence>.png`.
- Add an optional relative photo reference to each profile audit record when a
  thumbnail was saved. Dry-run and profile-inspection modes do not save
  thumbnails or write audit records. Photo capture or write failures never
  change device actions, counts, stop reasons, or terminal statuses.
- Serve saved thumbnails through a dashboard API route that resolves only
  recorded photo references inside `artifacts_dir`, expose the thumbnail in the
  run detail response when the file exists, and render it in each profile card
  with a graceful placeholder for older records or missing files.
- Hide the thumbnail and omit its reference in redacted responses/mode, and
  document that saved profile photos are gitignored personal data alongside
  stop screenshots and audit logs.

## Capabilities

### New Capabilities

- `profile-photo-thumbnails`: Top-card photo selection, stdlib thumbnail
  capture/crop/storage, audit-record photo reference, dashboard API serving,
  profile-card display, redaction behavior, and best-effort failure handling.

### Modified Capabilities

- `discover-outreach`: Profile audit records may include an optional
  thumbnail reference, with dry-run/inspection still writing no audit log or
  persisted photo; thumbnail saving is best effort and never affects run
  outcomes.

## Impact

- New stdlib-only image helper (for example `hinge_auto/profile_photo.py`),
  `hinge_auto/runner.py`, `hinge_auto/audit_log.py`, `hinge_auto/stats.py`,
  `hinge_auto/web/app.py`, `hinge_auto/web/models.py`, and the dashboard
  frontend (`web/src/App.jsx`, `web/src/styles.css`).
- Adds gitignored `artifacts/profile-photos/` output containing personal
  profile images; no new Python or Node dependencies and no changes to the
  read-only artifacts mount.
- Requires tests for crop/PNG encoding, top-card selection, audit record
  compatibility, missing/unsafe photo references, redaction, and UI rendering.
