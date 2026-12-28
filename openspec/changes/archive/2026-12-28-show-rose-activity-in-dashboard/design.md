# Design

## Context

See `proposal.md` - Why and the delta specs for observable behavior.

Current seams this design builds on:

- `hinge_auto/db.py` owns SQLite schema migrations (currently v1 with
  `artifact_meta`, `runs`, `profiles`, `model_cache`) and revision tracking.
- `hinge_auto/audit_log.py` writes `record: "profile"` and `record: "run"`
  dictionaries best-effort through `AuditLogWriter`; `ProfileAuditRecord` is
  mutable per-profile state written once at a terminal outcome.
- `Runner._run_standout_rose` (`hinge_auto/runner.py`) scans Standouts, asks
  the compatibility selector for the best qualified candidate, reopens it,
  ranks prompts, generates an opener, and sends the rose. It currently updates
  only `RunResult.roses_sent` and progress logs; nothing about the rose phase
  reaches the audit database.
- `hinge_auto/stats.py` reads database rows into run/profile dictionaries and
  computes totals, breakdowns, redaction, and delete cascades.
- `hinge_auto/web/models.py` defines the FastAPI contracts; `web/src/App.jsx`
  renders Overview, Runs table, and RunDetail, and `ProfileDetails.jsx` renders
  profile qualification/compatibility/prompts/ranking/selected prompt/opener.

## Goals / Non-Goals

**Goals:**

- Persist enough rose activity to explain every run's rose outcome and the
  selected standout profile/selection/opener without changing Discover profile
  counts or existing `summary_mismatch` semantics.
- Preserve backwards compatibility for existing database rows, legacy imported
  runs, and stat/run API consumers by defaulting missing rose fields.
- Keep rose writes best-effort and isolated from live device actions exactly
  like existing audit writes.
- Surface rose data in Overview, Runs table, and run detail with redaction
  behavior consistent with existing compatibility redaction.

**Non-Goals:**

- Do not persist every scanned Standout candidate or unselected standout
  profiles; only run-level counts and the selected standout's terminal record.
- Do not add rose records to the cross-run Profiles page or change Profile
  Browser filtering/sorting/counts in this change.
- Do not add standout profile-photo capture/thumbnails or new screenshot files.
- Do not change rose selection, qualification, ranking, opener generation,
  device actions, stop reasons, or run-summary notification payloads.
- Do not add a JSONL export/import path for rose records; legacy JSONL records
  have no rose data.

## Decisions

### Database schema v2: run-level summary columns plus a `roses` table

Add migration v2 to `hinge_auto/db.py`:

- Extend `runs` with nullable rose summary columns:
  `roses_sent INTEGER`, `rose_status TEXT`, `rose_remaining INTEGER`,
  `rose_candidates_scanned INTEGER`, `rose_candidates_eligible INTEGER`.
  Nullable columns let legacy rows stay untouched; normalization defaults them
  to `0`, `not_attempted`, `None`, `0`, `0`.
- Add a `roses` table keyed by `(run_id, sequence)` with
  `run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE`,
  `sequence INTEGER NOT NULL DEFAULT 1`, `profile_name`, `card_index`,
  `status`, `extraction_complete`, `extraction_scrolls`,
  `qualification_json`, `selection_json`, `ranking_json`,
  `selected_prompt_json`, `prompts_json`, `vitals_json`, and `opener`.
  No `photo` column and no cache interaction.

Rationale: a separate rose record preserves the `profiles` table's meaning
(Discover like/skip profiles) so existing totals, profile counts, Profiles
page, and `summary_mismatch` remain unchanged. Run-level summary columns keep
overview/run-list queries cheap and support runs where no standout was selected
(unavailable, no candidates, selection failed) without writing a profile-shaped
rose row. The `(run_id, sequence)` key leaves room for future multiple roses per
run but this change writes at most sequence `1`.

Alternative considered: inserting the standout into `profiles` with a new
status/action column. Rejected because it would distort profile counts, likes
sent, qualification/prompt breakdowns, and profile-browser semantics, and would
require changing many existing filters/tests.

### Rose audit records and runner integration

- Add `RoseAuditRecord` in `audit_log.py` (parallel to `ProfileAuditRecord`)
  with mutable setters for qualification, selection result, ranking,
  selected prompt, and opener, plus `build_rose_record(...)` and
  `to_dict(status)`. `to_dict` includes `record: "rose"`, `sequence`,
  `profile_name`, `card_index`, `status`, `extraction`, `vitals`, `prompts`,
  `qualification`, `selection` (`selected_id`, `order`, `evidence`, `reason`,
  `candidate_count`), `ranking`, `selected_prompt`, and `opener`.
- Extend `AuditLogWriter.write`/normalization/storage to handle
  `record: "rose"` with `stats._normalize_rose_record` and
  `storage.insert_rose`, preserving best-effort disable/warn-once behavior.
  Invalid/malformed rose JSON is normalized leniently like profile records;
  import/legacy paths never fabricate rose records.
- Extend `RunResult` and `build_run_record` with `rose_status`,
  `rose_remaining`, `rose_candidates_scanned`, and
  `rose_candidates_eligible` alongside existing `roses_sent` (defaults:
  `not_attempted`, `None`, `0`, `0`, `0`).
- In `Runner._run_standout_rose`:
  - initialize/set `result.rose_status` as the phase proceeds:
    `unavailable` when no positive remaining count is observed,
    `no_candidates` when scanning produces no eligible candidate,
    `selection_failed` when the selector raises or returns an invalid/unknown
    selection, `failed` when a stop occurs after selection before a confirmed
    send, and `sent` after confirmed send;
  - record observed `rose_remaining`, scanned count, and eligible count;
  - when the selected standout is re-opened for the send attempt, create one
    `RoseAuditRecord` populated from the extraction, qualification, selection
    result, ranking, selected prompt, and opener as each stage completes;
  - on confirmed send write it once with status `sent`; on any stop after the
    record is created pass it to `_stop` so the record is written once with the
    stop reason as status; no record exists for runs where no standout was
    selected.
  - Keep every audit write isolated: write failures must not change control
    flow, device actions, counts, stop reason, or exit code.

Rationale: this mirrors the existing per-profile terminal-outcome model and
keeps failure stops inspectable. Run-level status covers non-profile outcomes
without inventing empty profile rows.

### Scanner, stats, and API contract

- Storage helpers fetch run rose columns with `fetch_run_rows` and fetch rose
  records grouped by run; `StatsScanner._load_database` maps run rows to the
  existing run dictionary plus rose summary fields and an optional `rose`
  detail object for run detail (legacy/absent columns use normalized defaults;
  legacy no rose record -> `rose: null`).
- `stats._normalize_rose_record` normalizes the stored/JSON rose object. For an
  in-progress run, if the run row has no final rose summary yet, the scanner
  may expose the live rose record's sent outcome as the run's `roses_sent`/
  `rose_status` so the dashboard updates while a run is still going; final run
  fields take precedence once written.
- `/api/stats`:
  - `Totals` adds `roses_sent` (count of rose records with status `sent`) and
    `summary_roses_sent` (sum of run summary rose counts), mirroring existing
    profile-vs-summary patterns. Existing `likes_sent` and profile totals are
    unchanged.
  - `Breakdowns` adds `rose_statuses` counting every run's resolved
    `rose_status`, with missing/legacy status counted as `not_attempted`.
  - Redaction leaves these aggregate counts available.
- `RunCounts`/`RunSummary` add `roses_sent`, `rose_status`,
  `rose_remaining`, `rose_candidates_scanned`, and
  `rose_candidates_eligible`. `RunDetail` adds `rose: RoseRecord | None` with
  `profile_name`, `card_index`, `status`, `extraction`, `vitals`, `prompts`,
  `qualification`, `selection` (optional evidence/reason), `ranking`,
  `selected_prompt`, and `opener`. Run summaries never include rose profile
  names/openers, preserving the existing property that `/api/runs` needs no
  redaction for identity fields.
- `summary_mismatch` remains strictly the existing four profile/like counters;
  rose counts are compared separately in the UI summary metadata, not folded
  into profile mismatch.

### Redaction and deletion

- Add `redact_rose(rose)` in `stats.py`: mask `profile_name` to
  `"Rose profile"`, set `opener` to `None`, and remove
  `selection.evidence`/`selection.reason` while retaining `card_index`,
  `status`, `extraction`, `vitals`, `prompts`, `qualification`, `ranking`,
  `selected_prompt`, and `selection` metadata (`selected_id`, `order`,
  `candidate_count`). `redact_run` applies it to the run's `rose` object.
- In `RunDetail`/`RoseRecord` Pydantic models, serialize selection evidence and
  reason as omitted (not null) when redacted, matching the existing
  `Compatibility` model serializer; UI shows a "hidden (redacted)" note.
- `storage.delete_run_rows` already deletes `runs`; the new `roses` foreign key
  uses `ON DELETE CASCADE` with `foreign_keys=ON`, so `delete_run` removes rose
  rows transactionally with no extra filesystem work.

### Frontend presentation

- `web/src/App.jsx` Overview: add a `Roses Sent` KPI card (`totals.roses_sent`,
  hint compares `summary_roses_sent` when different, otherwise explains sent
  standout roses), and a `Rose outcomes` `BreakdownCard` from
  `breakdowns.rose_statuses` (only meaningful/empty text when no runs).
- Runs table: add a `Roses` numeric column using `run.roses_sent` (and show
  `—`/0 consistently with legacy defaults); no rose names in the table.
- RunDetail: add rose summary meta fields (status, remaining count when
  recorded, scanned/eligible counts), a `Rose`/`Standout rose` section before
  or alongside profiles. When `run.rose` exists, render a card with profile
  name, card index, status, extraction/vitals/qualification and a selection
  block showing reason/evidence/collapsible evidence (or redacted note),
  selected prompt, ranking, and opener; when absent show a clear empty state
  (for example "No standout rose record for this run"). Reuse
  `ProfileDetails` rendering or extract shared detail subcomponents so
  existing profile cards are unchanged; add an optional section/header as
  needed rather than duplicating profile rendering. In redacted mode mask the
  name and hide opener/selection prose with an explicit indicator.
- Run detail navigation (`web/src/navigation.js`) may add a rose section id if
  a dedicated section is added; keep existing ids stable.

### Legacy and compatibility

- Existing DB rows migrate in place with nullable rose columns and no rose
  rows; legacy JSONL importer continues importing only run/profile records and
  produces default rose fields. No importer failure for missing rose data.
- Old API clients ignoring new fields remain compatible; new fields default so
  test fixtures and imported runs need no manual changes.
- Existing profile/browser endpoints and stats calculations remain unchanged
  except additive fields.

## Risks / Trade-offs

- **Schema migration on dashboard startup** -> use ordered migration v2 in
  `ensure_schema`, preserve v1 behavior, test upgrading a v1 database with
  existing runs/profiles and asserting no data loss; keep migration additive
  (nullable columns + new table).
- **Double counting or mismatch confusion** -> keep rose totals separate from
  profile totals/mismatch and derive `roses_sent` from rose records while
  `summary_roses_sent` comes from run summaries, with tests for legacy,
  in-progress, sent, unavailable, and failed runs.
- **Sensitive prose in rose selection evidence/opener/name** -> apply the same
  redaction boundary as compatibility/profiles, test API omission and UI
  hiding, and keep rose names out of `/api/runs` summaries.
- **Runner failure paths leaving stale/unwritten rose record** -> create the
  mutable rose record only after selecting/opening the standout, write once on
  success or `_stop`, keep audit writes best-effort, and test sent plus failure
  stop statuses.
- **Frontend detail duplication** -> reuse `ProfileDetails`/extract shared
  subcomponents where practical and cover rendering with existing frontend
  test conventions; avoid regressing profile cards.
- **Deleting a run leaves orphan rose data** -> cascade via foreign key and
  verify deleted runs disappear from stats/runs/run detail and rose table rows
  are gone.

## Migration Plan

1. Add schema migration v2 and storage helpers; test fresh DB creation,
   v1->v2 upgrade with existing rows, defaults for legacy runs, and cascade
   delete.
2. Add rose audit record normalization/writer/storage and runner instrumentation
   for all rose phase outcomes; test runner paths (sent, unavailable, no
   candidates, selection failure, failure stop) and best-effort write failure.
3. Extend stats scanner/redaction and API models/endpoints; test totals,
   breakdowns, run summaries/detail, legacy defaults, redaction omission, and
   delete behavior.
4. Add frontend Overview KPI/breakdown, Runs column, run-detail rose section,
   redacted rendering, navigation/tests; build/run web tests.
5. Update README dashboard/audit/API documentation with rose fields and legacy
   behavior; run full Python and web test suites relevant to touched code.
6. Rollback: code can be reverted cleanly; migration v2 additive columns/table
   are ignored by older code, though `user_version` newer refusal prevents old
   code opening v2 without restoring a backup/downgrade.
