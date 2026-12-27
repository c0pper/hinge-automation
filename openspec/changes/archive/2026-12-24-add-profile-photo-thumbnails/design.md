# Design

## Context

See `proposal.md` for motivation and
`specs/profile-photo-thumbnails/spec.md` plus the
`specs/discover-outreach/spec.md` delta for required behavior.

Current state that shapes the design:

- Hinge photo cards appear in UI dumps as labelled nodes such as
  `"Mariana's photo"` with square screen bounds (for example
  `[60,507][1020,1467]`). Photo-prompt images use the same label; videos use
  `"<Name>'s video"`.
- `hinge_auto/profile.py` already has `PHOTO_CARD_PATTERN` and ordered-token
  helpers, and `extract_full_profile()` already scrolls to a confirmed top and
  captures snapshots with `ui.Node` bounds.
- Live runs write profile/run records through `audit_log.AuditLogWriter` under
  `config.artifacts_dir`; dry-run and inspection share extraction but write no
  audit log or durable files. The core CLI has no third-party dependencies and
  the VM runner invokes plain `python3`.
- The dashboard FastAPI app mounts `artifacts_dir` read-only and serves run
  detail records through `stats.StatsScanner` plus
  `web/models.ProfileRecord`. The React frontend renders `ProfileCard` in
  `web/src/App.jsx`, already receives a `redact` prop, and is rebuilt into
  `web/dist` for the container.

## Goals / Non-Goals

**Goals:**

- Select and save one top-down `<Name>'s photo` card per processed live-run
  profile without any model call or new dependency.
- Keep thumbnail capture strictly best-effort and isolated from run decisions,
  counts, stop reasons, and audit logging.
- Serve thumbnails safely from `artifacts_dir` and display them on run detail
  with clean compatibility for older logs and missing files.
- Preserve redaction semantics and keep artifacts gitignored/personal.

**Non-Goals:**

- Face/person detection, cropping around the face, or avoiding the heart
  overlay (full-card crop including the heart was chosen).
- Background capture, thumbnail retention/cleanup policy, or backfilling
  thumbnails for existing audit logs.
- Changing `config.json` keys, model prompts, dry-run/inspection behavior, or
  adding new runtime dependencies.
- Authenticated access control for the local dashboard; redaction remains the
  existing presentation-level privacy mode, not a security boundary.

## Decisions

### New stdlib-only `hinge_auto/profile_photo.py`

Own photo-card detection, PNG crop/downscale, and storage in one module:

- `find_top_photo_card(nodes) -> PhotoCard | None`: scan parsed nodes for
  labels matching `profile_mod.PHOTO_CARD_PATTERN`, ignore video labels, sort
  by top/left position (matching extraction order), and return the first card
  with positive width/height bounds and its name/bounds. Reuse existing
  profile card patterns rather than adding a second label grammar.
- `build_thumbnail_png(image_bytes, bounds, *, size=256) -> bytes`: decode the
  PNG produced by `adb screencap -p` using only `zlib`/`struct` (accept 8-bit
  non-interlaced RGB or RGBA, PNG filter types 0-4), clamp bounds to the image,
  downscale to fit within a 256×256 square (box/area averaging; transparent
  padding if a card is non-square), and encode a new PNG with filter-0 rows.
  Unsupported/corrupt PNG data or invalid bounds raise a small local error that
  callers treat as a best-effort miss.
- `save_thumbnail(artifacts_dir, run_id, sequence, png_bytes, *, warn=None) ->
  str | None`: validate `run_id` as a single safe path segment, write atomically
  to `<artifacts_dir>/profile-photos/<run_id>/<sequence>.png` via temp file +
  `os.replace`, and return the POSIX relative path
  `profile-photos/<run_id>/<sequence>.png`. Catch all filesystem errors, warn at
  most once, and return `None`.

Capturing from the existing screenshot file avoids changing the `AdbDriver`
interface or test fakes. Pure-Python PNG decode is slower than Pillow
(roughly a few seconds for a full phone screenshot) but runs at most once per
profile in live runs and requires no package on the VM. An optional faster path
can be added later without changing the stored format or contract.

### Capture during live extraction only

Add an opt-in flag to `extract_full_profile(..., capture_profile_photo=False)`
and an `ExtractionResult.profile_photo_png: bytes | None` field (or equivalent
small result object):

- Only `Runner._run()` passes `capture_profile_photo=True`; dry-run and
  inspection keep the default and do no thumbnail work.
- Once the top is confirmed, examine snapshots in profile order. The first
  snapshot containing a matching photo card triggers one screenshot to a
  temporary file (using the existing driver `screenshot(path)` method, with the
  temp directory removed in `finally`). Take the screenshot only once per
  profile; never issue extra taps or scrolls solely for thumbnails.
- Read the screenshot bytes and crop/encode immediately, or keep the PNG bytes
  on the extraction result so the runner can encode/write after extraction.
  Prefer decoding/encoding inside extraction right after capture and returning
  only the small thumbnail PNG bytes, so the large full screenshot and temp
  directory are short-lived.
- Video cards and unlabelled nodes are ignored. If no photo card is found, or
  screenshot/crop fails, extraction proceeds unchanged with no photo bytes.

The screenshot includes the full card rectangle, so the Hinge heart overlay is
retained as chosen.

### Audit record carries only a relative photo reference

Extend `audit_log.ProfileAuditRecord` with `photo: str | None = None` and
include `"photo": self.photo` in `to_dict()` only when set, omitting the key
when no thumbnail was saved so older/failed records stay compact and
compatible. `build_profile_record()` accepts `photo: str | None = None`.

In `Runner`, derive the run id from the audit log filename
(`Path(self.audit_writer.target_path).stem`, e.g.
`run-20261224-120000-000000`). After extraction returns thumbnail bytes and the
profile sequence number is known, call `profile_photo.save_thumbnail(...)`
inside a guarded helper; on success pass the relative path into every
`build_profile_record` call for that profile (including early terminal stops
reached after extraction), on failure pass `None`. The helper never raises
into the run loop.

No temporary screenshot paths, absolute paths, or image bytes enter the audit
log.

### Dashboard resolution and serving

- `_normalize_profile()` in `stats.py` preserves an optional string `photo`
  field from the record (empty/invalid types become `None`).
- Add a helper resolving a relative `photo` path against the configured
  artifacts root: reject absolute paths, `..` traversal, and anything whose
  resolved path (including symlinks) is not inside the artifacts root; require
  an existing regular file. The same helper backs both API enrichment and the
  image route.
- Add `photo_url: str | None` to `web/models.ProfileRecord`. In the run detail
  endpoint, for each profile resolve `photo`; when valid set `photo_url` to
  `/api/runs/<run-id>/profiles/<sequence>/photo`, otherwise clear the photo
  reference. Do not expose raw filesystem paths. Existing Pydantic/profile
  responses stay additive: older logs simply get `photo_url: null`.
- Add `GET /api/runs/{run_id}/profiles/{sequence}/photo`: re-scan the run,
  locate the profile by sequence, resolve its recorded photo safely, and return
  `FileResponse` with `image/png`; return `404` for unknown run/profile, missing
  file, or unsafe reference. The route must not accept arbitrary paths from the
  client.
- `redact_run()` clears `photo` and `photo_url` for every profile; the redacted
  API response therefore carries no thumbnail reference, and the React
  `ProfileCard` also checks `redact` and renders no `<img>` tag so the browser
  does not request a thumbnail in redacted mode.

### Frontend presentation

In `ProfileCard`, render a fixed-size square thumbnail container (about 56–64
px, rounded corners) before the sequence pill/name when `photo_url` is present
and `redact` is false. Use `loading="lazy"`, empty alternative text (profile
name is adjacent), `object-fit: cover`, and an `onError` fallback that hides the
broken image and shows the neutral placeholder. When no URL exists or
redaction is active, render the same neutral placeholder (or no image) with
fixed dimensions so profile layout does not shift between older and newer
records. Rebuild `web/dist` after frontend changes.

### Testing strategy

- Unit-test `profile_photo` selection order (photos vs videos vs photo prompts,
  absent bounds), PNG crop/downscale with small synthetic PNG fixtures
  (including RGBA/RGB/filter types), and atomic safe storage/traversal rejection.
- Extend runner/extraction tests with temp `artifacts_dir` directories: valid
  thumbnail bytes produce `photo` in profile records; missing photo card or
  invalid screenshot bytes omit `photo` and leave run outcomes unchanged;
  dry-run/inspection write no `profile-photos` files. Verify existing photo
  prompt temp capture/cleanup unchanged.
- Extend stats/web tests for photo normalization, `photo_url` presence when
  file exists, omission when missing/unsafe, `GET .../photo` bytes and 404s,
  redaction clearing photo references, and old logs without `photo`.
- Update README privacy/artifact documentation and mention the new
  `artifacts/profile-photos/` directory.

## Risks / Trade-offs

- Top card may be a meme, landscape, or group shot → accepted trade-off of
  using Hinge ordering; no face detection or model call is added.
- Heart overlay remains in the thumbnail → accepted after preview comparison.
- Pure-Python PNG decode costs seconds per profile → only once per live profile
  right after top capture; temp screenshot cleaned promptly; failures skip the
  thumbnail instead of delaying/breaking the run.
- Unexpected screenshot PNG format (palette, interlaced, 16-bit) → decoder
  rejects it and the profile is logged without a photo; `adb screencap -p`
  output is standard 8-bit non-interlaced RGB/RGBA in practice.
- Saved thumbnails increase personal data at rest and disk usage under
  gitignored `artifacts/profile-photos/` → documented with existing stop
  screenshots/audit logs; no retention policy added in this change.
- Path traversal or symlink escape from a crafted audit record → strict resolve
  check inside the artifacts root before serving; unsafe references treated as
  missing.
- Tests could write thumbnails into the repository `artifacts/` → new tests
  explicitly use temporary artifacts directories.
